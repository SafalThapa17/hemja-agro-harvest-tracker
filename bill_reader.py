"""
bill_reader.py — Reads an NEA electricity bill (PDF or photo) with Claude and
returns the fields the Electricity page needs. The user always reviews the
result before it is saved.
"""

import base64
import json

import anthropic

MODEL = "claude-opus-5-5"
MAX_FILE_BYTES = 10 * 1024 * 1024

_MEDIA_TYPES = [
    (b"%PDF", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
]

SYSTEM_PROMPT = """You read electricity bills from the Nepal Electricity Authority (NEA) \
for a cold-storage business and extract the billing figures.

Rules:
- Nepali (Devanagari) digits must be converted to Western digits (e.g. २०८३ -> 2083).
- bs_year and bs_month are the Bikram Sambat month the bill is FOR (the billing/reading \
month), not the date it was printed. Months: 1 Baisakh, 2 Jestha, 3 Ashadh, 4 Shrawan, \
5 Bhadra, 6 Ashwin, 7 Kartik, 8 Mangsir, 9 Poush, 10 Magh, 11 Falgun, 12 Chaitra.
- units_kwh is the billed consumption as printed. If the meter has a multiplying \
factor, use the billed units after the multiplier and add a warning saying so.
- amount_npr is this month's bill amount. If previous dues/arrears, fines or rebates \
are shown separately, exclude arrears from amount_npr and add a warning describing \
what you excluded or included.
- due_date is the payment due date as printed; say whether it is a BS or AD date.
- Use null for anything not shown or not readable. Never guess a number. When a value \
is hard to read, still give your best reading but add a warning naming that field.
- If the document is not an electricity bill, set is_electricity_bill to false and \
leave the other fields null.
Keep warnings short and in plain English."""

_NULLABLE_INT = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
_NULLABLE_NUM = {"anyOf": [{"type": "number"}, {"type": "null"}]}

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "is_electricity_bill": {"type": "boolean"},
        "bs_year": _NULLABLE_INT,
        "bs_month": _NULLABLE_INT,
        "prev_reading": _NULLABLE_NUM,
        "curr_reading": _NULLABLE_NUM,
        "units_kwh": _NULLABLE_NUM,
        "amount_npr": _NULLABLE_NUM,
        "due_date": {
            "anyOf": [
                {
                    "type": "object",
                    "properties": {
                        "calendar": {"type": "string", "enum": ["BS", "AD"]},
                        "year": {"type": "integer"},
                        "month": {"type": "integer"},
                        "day": {"type": "integer"},
                    },
                    "required": ["calendar", "year", "month", "day"],
                    "additionalProperties": False,
                },
                {"type": "null"},
            ]
        },
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "is_electricity_bill", "bs_year", "bs_month", "prev_reading",
        "curr_reading", "units_kwh", "amount_npr", "due_date", "warnings",
    ],
    "additionalProperties": False,
}


class BillReadError(Exception):
    """A problem the user can act on; the message is shown in the app."""


def detect_media_type(data: bytes):
    for magic, media_type in _MEDIA_TYPES:
        if data.startswith(magic):
            return media_type
    return None


def read_bill(data: bytes) -> dict:
    if len(data) > MAX_FILE_BYTES:
        raise BillReadError("File is larger than 10 MB.")
    media_type = detect_media_type(data)
    if media_type is None:
        raise BillReadError("Upload a PDF, JPG or PNG of the bill.")

    b64 = base64.standard_b64encode(data).decode("ascii")
    block_type = "document" if media_type == "application/pdf" else "image"
    content = [
        {"type": block_type, "source": {"type": "base64", "media_type": media_type, "data": b64}},
        {"type": "text", "text": "Extract the billing figures from this NEA electricity bill."},
    ]

    try:
        client = anthropic.Anthropic()
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM_PROMPT,
            output_config={
                "effort": "medium",
                "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
            },
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.AuthenticationError:
        raise BillReadError("Claude rejected the sign-in. Run `ant auth login` again (or check ANTHROPIC_API_KEY) and restart the app.")
    except TypeError as e:
        # The SDK raises TypeError when it finds no credential at all.
        if "authentication method" not in str(e):
            raise
        raise BillReadError("Claude isn't signed in. Run `ant auth login` (or set ANTHROPIC_API_KEY) and restart the app.")
    except anthropic.PermissionDeniedError:
        raise BillReadError("This Claude account doesn't have access to the API.")
    except anthropic.RateLimitError:
        raise BillReadError("Claude is busy right now. Try again in a minute.")
    except anthropic.BadRequestError as e:
        msg = e.message or ""
        if "credit balance" in msg.lower():
            raise BillReadError("Your Anthropic account has no API credits left.")
        raise BillReadError(f"Claude couldn't process this file: {msg}")
    except anthropic.APIStatusError as e:
        raise BillReadError(f"Claude returned an error ({e.status_code}). Try again shortly.")
    except anthropic.APIConnectionError:
        raise BillReadError("Couldn't reach Claude. Check the internet connection.")
    except anthropic.AnthropicError as e:
        raise BillReadError(f"Claude isn't set up: {e}")

    if response.stop_reason == "refusal":
        raise BillReadError("Claude declined to read this file.")
    if response.stop_reason == "max_tokens":
        raise BillReadError("Claude's answer was cut off. Try again.")

    text = "".join(b.text for b in response.content if b.type == "text")
    result = json.loads(text)
    return _sanity_check(result)


def _sanity_check(r: dict) -> dict:
    warnings = list(r.get("warnings") or [])

    if r.get("bs_month") is not None and not 1 <= r["bs_month"] <= 12:
        warnings.append(f"Month {r['bs_month']} is not a valid BS month — please choose it.")
        r["bs_month"] = None

    prev, curr, units = r.get("prev_reading"), r.get("curr_reading"), r.get("units_kwh")
    if prev is not None and curr is not None and units is not None:
        diff = curr - prev
        if diff > 0 and abs(diff - units) > 0.5:
            warnings.append(
                f"Readings differ by {diff:,.1f} but the bill shows {units:,.1f} units "
                "(a meter multiplier can cause this). Check which is right."
            )

    r["warnings"] = warnings
    return r
