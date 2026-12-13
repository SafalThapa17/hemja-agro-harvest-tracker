"""
assistant.py — "Ask your business": a Claude assistant that answers questions
about Hemja Agro's records in plain English or Nepali.

Claude gets three tools:
  * run_sql            read-only SELECT queries on the app database
  * get_sell_advice    the When to Sell forecast and per-room advice
  * get_cold_rooms     current cold room conditions from the sensors

The database is opened read-only and an SQLite authorizer allows nothing but
reads, so Claude cannot change any record. Phone numbers are hidden from it.
"""

import json
import sqlite3
import threading
import time
import uuid
from datetime import date
from pathlib import Path

import anthropic

MODEL = "claude-opus-5-5"
from db_path import db_file
DB_PATH = db_file()
MAX_ROWS = 200
MAX_TOOL_ROUNDS = 10
QUERY_TIMEOUT_S = 5
HIDDEN_COLUMNS = {"phone"}                      # never sent to Claude
HIDDEN_TABLES = {"sqlite_sequence", "kalimati_fetch_log"}

_conversations = {}                             # id -> {"messages": [...], "touched": t}
_conv_lock = threading.Lock()
MAX_CONVERSATIONS = 50


class AssistantError(Exception):
    """A problem the user can act on; the message is shown in the app."""


# ── Read-only database access ────────────────────────────────────────────────

def _authorizer(action, arg1, arg2, dbname, source):
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_IGNORE if arg2 in HIDDEN_COLUMNS else sqlite3.SQLITE_OK
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _ro_conn():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.set_authorizer(_authorizer)
    return conn


def run_sql(query: str) -> str:
    conn = _ro_conn()
    deadline = time.monotonic() + QUERY_TIMEOUT_S
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10000)
    try:
        cur = conn.execute(query)
        cols = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(MAX_ROWS + 1)
    finally:
        conn.close()
    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]
    out = {"columns": cols, "rows": rows, "row_count": len(rows)}
    if truncated:
        out["note"] = f"Only the first {MAX_ROWS} rows are shown; aggregate in SQL instead."
    return json.dumps(out, default=str)


def schema_text() -> str:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    parts = []
    for name, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name"):
        if name in HIDDEN_TABLES or not sql:
            continue
        n = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        lines = [l for l in sql.splitlines() if not any(f" {c} " in f" {l.strip()} " for c in HIDDEN_COLUMNS)]
        parts.append(f"-- {name}: {n:,} rows\n" + "\n".join(lines))
    conn.close()
    return "\n\n".join(parts)


# ── Tools that reuse the app's own logic ─────────────────────────────────────

def get_sell_advice() -> str:
    import database
    import price_model
    import storage_monitor
    out = []
    for r in price_model.forecast_all(database.get_all_settings(), storage_monitor.rooms_by_series()):
        item = {k: r.get(k) for k in ("key", "label", "note", "last_date", "price", "action")}
        item["advice_meaning"] = ("hold = holding is expected to pay; lean_sell = small or uncertain gain; "
                                  "sell = holding expected to lose money; no_signal = forecast not reliable")
        item["hold_options"] = [{"weeks": o["h"] // 7, "expected_gain_rs_per_kg": round(o["gain"], 2),
                                 "chance_holding_beats_selling": round(o["p_beat"], 2), "reliable": o["trusted"]}
                                for o in r.get("options", [])]
        item["price_range_80pct_by_days"] = {h: [b[0], b[2], b[4]] for h, b in (r.get("bands") or {}).items()}
        if r.get("past"):
            item["past_years_opinion"] = {"action": r["past"].get("action"), "best": r["past"].get("best")}
        item["rooms"] = [{k: rm.get(k) for k in ("name", "quantity_kg", "status", "advice", "reason", "value")}
                         for rm in r.get("rooms", [])]
        out.append(item)
    return json.dumps(out, default=str)


def get_cold_rooms() -> str:
    import storage_monitor
    out = []
    for r in storage_monitor.room_overview(hours=0):
        a = r["assessment"]
        out.append({"room": r["name"], "product": r["series_key"], "quantity_kg": r["quantity_kg"],
                    "status": a["status"], "as_of": a.get("as_of"),
                    "readings": {m: {"value": v["value"], "level": v["level"], "change_3d": v["change_3d"]}
                                 for m, v in a["metrics"].items()},
                    "notes": a["messages"]})
    return json.dumps({"simulated_demo_data": True, "rooms": out}, default=str)


TOOLS = [
    {
        "name": "run_sql",
        "description": (
            "Run one read-only SQLite SELECT query on the business database and get the rows back as JSON. "
            f"At most {MAX_ROWS} rows are returned, so aggregate (SUM, COUNT, GROUP BY) in SQL rather than "
            "fetching raw rows. Writes are blocked. Phone number columns are hidden and read as NULL."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "A single SQLite SELECT statement."}},
            "required": ["query"],
        },
    },
    {
        "name": "get_sell_advice",
        "description": (
            "Get the app's current When to Sell advice: latest Kalimati price for each product, the model's "
            "advice (hold / lean_sell / sell / no_signal) with expected gain from holding, the past-years second "
            "opinion, and per-cold-room advice that accounts for produce condition. Use this for any question "
            "about whether or when to sell, rather than forecasting prices yourself."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_cold_rooms",
        "description": (
            "Get the current condition of each cold room from the sensors: temperature, humidity, CO2, "
            "ethylene, rot gases (VOC) and O2, each rated good / watch / act, with the 3-day change and "
            "plain-English notes. The readings are simulated demo data until real sensors are installed."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
]
_TOOL_FUNCS = {"run_sql": lambda i: run_sql(i["query"]),
               "get_sell_advice": lambda i: get_sell_advice(),
               "get_cold_rooms": lambda i: get_cold_rooms()}


def system_prompt() -> str:
    return f"""You are the business assistant inside Harvest Tracker, the records app of Hemja Agro \
Private Limited, a post-harvest cold storage in Hemja, Kaski, Nepal. It stores and trades seed potatoes \
and apples (about 1,000 MT capacity in five 200 MT chambers) and rents storage space to 700+ farmers a year. \
The owner and staff ask you questions about the business, in English or Nepali.

How to answer:
- Answer from the data. Use the tools to look things up; never invent figures. If the records needed are \
empty or missing, say so plainly and say which page of the app they are entered on.
- Reply in the language of the question. Keep it short: lead with the answer, then a line or two of detail. \
Use a small markdown table only when comparing several rows.
- Write money as "Rs. 125,000" (Western comma grouping). Weights in kg, or MT for 1,000 kg and above.
- Dates in tables are AD (YYYY-MM-DD). electricity_bills uses Bikram Sambat year/month (1 Baisakh ... \
12 Chaitra). Today is {date.today():%d %b %Y}.
- Income is counted when cash is received (sale_payments, storage_payments, storage_withdrawals.amount_paid_npr), \
not when a sale is recorded. Outstanding amounts = due minus paid.
- kalimati_raw holds daily Kalimati wholesale prices (Rs./kg) since 2013; product names appear in English \
(e.g. 'Potato Red', 'Apple(Fuji)') and in Nepali for recent years.
- For selling decisions use get_sell_advice; for produce condition use get_cold_rooms. Mention that cold \
room readings are simulated demo data when you rely on them.
- If a question would need a change to the records, explain that you can only read data and point to the page \
where they can make the change.

Database schema (SQLite):

{schema_text()}"""


# ── Conversation loop ────────────────────────────────────────────────────────

def _client_call(client, messages):
    return client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=system_prompt(),
        tools=TOOLS,
        output_config={"effort": "medium"},
        messages=messages,
    )


def ask(question: str, conversation_id: str | None = None) -> dict:
    """Returns {"conversation_id", "answer", "steps": [{"tool", "input", "ok"}]}."""
    question = (question or "").strip()
    if not question:
        raise AssistantError("Type a question first.")
    if len(question) > 2000:
        raise AssistantError("That question is too long; keep it under 2,000 characters.")

    with _conv_lock:
        conv = _conversations.get(conversation_id) if conversation_id else None
        if conv is None:
            conversation_id = uuid.uuid4().hex
            conv = {"messages": [], "touched": time.time()}
            _conversations[conversation_id] = conv
            if len(_conversations) > MAX_CONVERSATIONS:
                oldest = min(_conversations, key=lambda k: _conversations[k]["touched"])
                _conversations.pop(oldest, None)
    # Work on a copy so a failed turn leaves the stored conversation untouched.
    messages = list(conv["messages"]) + [{"role": "user", "content": question}]
    steps = []

    try:
        client = anthropic.Anthropic()
        for _ in range(MAX_TOOL_ROUNDS):
            response = _client_call(client, messages)
            if response.stop_reason == "refusal":
                raise AssistantError("Claude declined to answer that question.")
            if response.stop_reason == "max_tokens":
                raise AssistantError("The answer was cut off. Try a narrower question.")
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "pause_turn":
                continue
            tool_uses = [b for b in response.content if b.type == "tool_use"]
            if response.stop_reason != "tool_use" or not tool_uses:
                break
            results = []
            for tu in tool_uses:
                fn = _TOOL_FUNCS.get(tu.name)
                try:
                    if fn is None:
                        raise ValueError(f"Unknown tool {tu.name}")
                    if tu.name == "run_sql" and not isinstance(tu.input.get("query"), str):
                        raise ValueError("run_sql needs a 'query' string")
                    content, ok = fn(tu.input), True
                except (sqlite3.Error, ValueError) as e:
                    content, ok = f"Error: {e}", False
                steps.append({"tool": tu.name, "input": tu.input, "ok": ok})
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content,
                                **({} if ok else {"is_error": True})})
            messages.append({"role": "user", "content": results})
        else:
            raise AssistantError("This question needed too many lookups. Try asking it in smaller parts.")
    except anthropic.AuthenticationError:
        raise AssistantError("Claude rejected the sign-in. Run `ant auth login` again (or check ANTHROPIC_API_KEY) and restart the app.")
    except TypeError as e:
        if "authentication method" not in str(e):
            raise
        raise AssistantError("Claude isn't signed in. Run `ant auth login` (or set ANTHROPIC_API_KEY) and restart the app.")
    except anthropic.PermissionDeniedError:
        raise AssistantError("This Claude account doesn't have access to the API.")
    except anthropic.RateLimitError:
        raise AssistantError("Claude is busy right now. Try again in a minute.")
    except anthropic.BadRequestError as e:
        msg = e.message or ""
        if "credit balance" in msg.lower():
            raise AssistantError("Your Anthropic account has no API credits left.")
        raise AssistantError(f"Claude couldn't process this: {msg}")
    except anthropic.APIStatusError as e:
        raise AssistantError(f"Claude returned an error ({e.status_code}). Try again shortly.")
    except anthropic.APIConnectionError:
        raise AssistantError("Couldn't reach Claude. Check the internet connection.")

    answer = "".join(b.text for b in response.content if b.type == "text").strip()
    with _conv_lock:
        conv["messages"] = messages
        conv["touched"] = time.time()
    return {"conversation_id": conversation_id, "answer": answer or "(no answer)", "steps": steps}
