"""
quick_entry.py — "Just tell it": turn a sentence (typed or spoken, English or
Nepali) into a filled-in Quick Entry form.

Nothing is saved here. The result pre-fills one of the app's existing forms
(sale, purchase, expense, loss, wage, storage intake, withdrawal); the person
checks it and presses Save, and the normal save rules apply.

Two engines:
  * Claude (when an Anthropic sign-in is available): understands free-form
    mixed Nepali/English and picks names from the app's own lists.
  * Built-in rules (always available, offline, free): handles common phrasings.
If Claude is unavailable, the built-in engine is used and the result says so.
"""

import difflib
import json
import re
import time
from datetime import date, timedelta

import database as db

SACK_KG = 50
_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}

TYPES = {
    "sale":       {"modal": "modal-sale", "label": "Sale"},
    "purchase":   {"modal": "modal-purchase", "label": "Purchase"},
    "expense":    {"modal": "modal-expense", "label": "Expense"},
    "loss":       {"modal": "modal-loss", "label": "Loss"},
    "wage":       {"modal": "modal-wage", "label": "Wage payment"},
    "intake":     {"modal": "modal-intake", "label": "Storage intake"},
    "withdrawal": {"modal": "modal-withdrawal", "label": "Storage withdrawal"},
}
_TYPE_WORDS = [
    ("withdrawal", ["took out", "taken out", "take out", "withdrew", "withdraw", "withdrawal", "collected his",
                    "collected her", "took back", "निकाले", "निकाल्यो", "लगे", "लग्यो", "फिर्ता"]),
    ("intake",     ["stored", "store ", "brought in", "deposited", "kept", "intake", "put in storage",
                    "राखे", "राख्यो", "ल्याए", "ल्यायो", "भित्र्याए", "जम्मा गरे"]),
    ("sale",       ["sold", "sell", "sale", "बेचे", "बेच्यो", "बेचेको", "बिक्री"]),
    ("purchase",   ["bought", "buy", "purchased", "purchase", "किने", "किन्यो", "खरिद"]),
    ("loss",       ["rotten", "rotted", "rot ", "spoiled", "spoilt", "lost", "loss", "damaged", "wasted", "waste",
                    "thrown", "stolen", "missing", "कुहि", "सडे", "नोक्सान", "बिग्र"]),
    ("wage",       ["wage", "wages", "salary", "तलब", "ज्याला", "पारिश्रमिक"]),
    ("expense",    ["expense", "spent", "paid for", "cost", "bill for", "diesel", "fuel", "transport", "truck",
                    "repair", "packaging", "खर्च", "डिजेल", "ढुवानी", "मर्मत"]),
]
_EXPENSE_CATS = [
    ("Transport",   ["truck", "transport", "freight", "tractor", "jeep", "vehicle", "ढुवानी", "गाडी", "ट्रक"]),
    ("Packaging",   ["sack", "sacks", "bora", "crate", "crates", "packaging", "jute", "plastic", "बोरा", "क्रेट"]),
    ("Maintenance", ["repair", "servicing", "service", "maintenance", "mechanic", "compressor", "मर्मत"]),
    ("Utilities",   ["diesel", "fuel", "petrol", "generator", "water", "internet", "phone", "डिजेल", "पानी"]),
    ("Processing",  ["grading", "sorting", "cleaning", "labour", "labor", "ग्रेडिङ"]),
    ("Storage Rental", ["rent for", "rented", "godown"]),
]
_LOSS = [  # (words, stage, reason)
    (["unsold", "leftover", "end of season", "बाँकी रह"], "end_of_sale", "Unsold Remainder"),
    (["grading", "undersized", "small size", "sorting", "ग्रेडिङ"], "processing", "Grading Waste"),
    (["rejected", "reject", "green", "cut", "फिर्ता गरे"], "processing", "Rejected Produce"),
    (["stolen", "theft", "missing", "चोरी", "हरा"], "storage", "Theft / Unknown"),
    (["rot", "rotten", "spoil", "mould", "mold", "soft", "कुहि", "सडे"], "storage", "Spoilage / Rotting"),
]

# Rough Devanagari -> Latin, only for matching Nepali-written names to English records.
_TRANS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "w", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "ai",
    "ो": "o", "ौ": "au", "ं": "n", "ँ": "n", "ः": "", "्": "", "ृ": "ri", "़": "",
}
_VOWEL_SIGNS = set("ािीुूेैोौंँ्ृ")


_NE_SUFFIX = re.compile(r"(ले|लाई|को|का|की|बाट|सँग|दाइ|दाजु|जी)(?=\s|$|[,.।])")


def strip_ne_suffixes(text):
    return _NE_SUFFIX.sub("", text)


def translit(text):
    text = strip_ne_suffixes(text)
    out, chars = [], list(text)
    for i, ch in enumerate(chars):
        if ch not in _TRANS:
            out.append(ch)
            continue
        out.append(_TRANS[ch])
        # Consonants carry an inherent 'a' unless followed by a vowel sign or halant (word-final 'a' dropped)
        if "क" <= ch <= "ह":
            nxt = chars[i + 1] if i + 1 < len(chars) else " "
            if nxt not in _VOWEL_SIGNS and nxt.strip() and "ऀ" <= nxt <= "ॿ":
                out.append("a")
    return "".join(out)


# ── Lookups ──────────────────────────────────────────────────────────────────

def _lists():
    conn = db.get_db()
    q = lambda sql: [dict(r) for r in conn.execute(sql)]
    data = {
        "products": q("SELECT id, name, current_stock_kg, is_potato FROM products WHERE is_active = 1"),
        "customers": q("SELECT id, name FROM customers ORDER BY name"),
        "suppliers": q("SELECT id, name FROM suppliers ORDER BY name"),
        "employees": q("SELECT id, name, daily_wage_npr, pay_type FROM employees WHERE is_active = 1"),
        "storage": q("SELECT sr.id, sr.customer_id, c.name AS customer_name, p.name AS product_name, "
                     "sr.sacks_remaining, sr.product_id FROM storage_records sr JOIN customers c ON c.id = sr.customer_id "
                     "JOIN products p ON p.id = sr.product_id WHERE sr.status = 'active' AND sr.sacks_remaining > 0"),
    }
    conn.close()
    return data


def match_person(text, people):
    """Best match of a person/company name mentioned in text. Returns (item, score) or (None, 0)."""
    t = " " + re.sub(r"[^\w\s]", " ", translit(text).lower()) + " "
    words = t.split()
    best, best_score = None, 0.0
    for p in people:
        toks = [w for w in re.sub(r"[^\w\s]", " ", p["name"].lower()).split() if len(w) > 1]
        if not toks:
            continue
        hits = 0.0
        for tok in toks:
            if f" {tok} " in t:
                hits += 1
            else:
                close = difflib.get_close_matches(tok, words, n=1, cutoff=0.8)
                hits += 0.8 if close else 0
        score = hits / len(toks)
        # A single shared common first name is weak evidence
        if len(toks) > 1 and hits <= 1:
            score *= 0.6
        if score > best_score:
            best, best_score = p, score
    return (best, best_score) if best_score >= 0.5 else (None, 0.0)


def _name_after(text, words):
    """Name written after 'to', 'from', 'by' etc., for people not yet in the records.
    In Nepali the person comes first, marked with ले/बाट/लाई (राम थापाले ...)."""
    m = re.search(rf"\b(?:{'|'.join(words)})\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){{0,2}})", text)
    if m:
        return m.group(1)
    m = re.match(r"\s*((?:[\u0900-\u097F]+\s+){0,2}[\u0900-\u097F]+?)(?:ले|लाई|बाट)(?=\s)", text)
    if m and not re.search(r"[०-९]", m.group(1)):
        return " ".join(w.capitalize() for w in translit(m.group(1)).split())
    return None


def match_product(t, products, require_stock=False):
    from planner import series_of_product
    wants = []
    if any(w in t for w in ("potato", "aalu", "alu", "आलु")):
        wants.append("potato")
    if any(w in t for w in ("apple", "syau", "स्याउ")):
        wants.append("apple")
    variety = None
    for v, words in (("red", ["red", "rato", "रातो"]), ("white", ["white", "seto", "सेतो"]),
                     ("fuji", ["fuji", "फुजी", "फूजी"]), ("local", ["local", "mustang", "jholey", "jumla", "लोकल"])):
        if any(w in t for w in words):
            variety = v
    cands = [p for p in products if (not require_stock or (p["current_stock_kg"] or 0) > 0)]
    scored = []
    for p in cands:
        key = series_of_product(p["name"]) or ""
        kind, var = (key.split("_") + [""])[:2]
        s = 0
        if wants and kind in wants:
            s += 2
        if variety and var == variety:
            s += 2 if wants or variety in ("fuji",) else 1.5
        if p["name"].lower() in t:
            s += 3
        if s:
            scored.append((s, p))
    if not scored:
        return None, "Product not mentioned."
    scored.sort(key=lambda x: -x[0])
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None, f"Which product? It could be {scored[0][1]['name']} or {scored[1][1]['name']}."
    return scored[0][1], None


# ── Number words (speech recognition often writes "twenty", "दस हजार") ─────────

_EN_NUM = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
_EN_NUM.update({"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
                "eighty": 80, "ninety": 90})
_NE_NUM = {
    "एक": 1, "दुई": 2, "तीन": 3, "तिन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छ": 6, "सात": 7, "आठ": 8,
    "नौ": 9, "दस": 10, "दश": 10, "एघार": 11, "बाह्र": 12, "तेह्र": 13, "चौध": 14, "पन्ध्र": 15,
    "सोह्र": 16, "सत्र": 17, "अठार": 18, "उन्नाइस": 19, "बीस": 20, "बिस": 20, "पच्चीस": 25,
    "पच्चिस": 25, "तीस": 30, "तिस": 30, "पैँतीस": 35, "चालीस": 40, "चालिस": 40, "पैंतालीस": 45,
    "पचास": 50, "साठी": 60, "साठ": 60, "सत्तरी": 70, "असी": 80, "नब्बे": 90, "आधा": 0.5,
}
_SCALE = {"hundred": 100, "सय": 100, "thousand": 1000, "हजार": 1000, "lakh": 100000, "lakhs": 100000,
          "lac": 100000, "लाख": 100000, "crore": 10000000, "करोड": 10000000}


def _num_token(tok):
    if tok in _EN_NUM:
        return _EN_NUM[tok]
    if tok in _NE_NUM:
        return _NE_NUM[tok]
    if re.fullmatch(r"\d+(?:\.\d+)?", tok):
        return float(tok)
    return None


def _scale_token(tok):
    for w, n in _SCALE.items():               # allow Nepali endings: हजारको, लाखमा
        if tok == w or (re.search(r"[\u0900-\u097F]", w) and tok.startswith(w)):
            return n, tok[len(w):]
    return None, None


def words_to_digits(text):
    """'twenty sacks, paid ten thousand' -> '20 sacks, paid 10000'; 'दस हजार' -> '10000'; '2.5 lakh' -> '250000'."""
    parts = re.split(r"(\s+|[,.;!?।](?!\d))", text)
    out, run, total, cur, tail = [], False, 0.0, 0.0, ""
    after_scale = False

    def flush():
        nonlocal run, total, cur, tail
        if run:
            v = total + cur
            out.append(f"{v:g}" if v != int(v) else str(int(v)))
            if tail:
                out.append(tail)
            out.append(" ")
        run, total, cur, tail = False, 0.0, 0.0, ""

    for part in parts:
        if not part or part.isspace():
            continue
        tok = part.strip()
        n = _num_token(tok)
        sc, rest = _scale_token(tok)
        if n is not None and not (run and tail):
            if run and cur and n >= 1 and not after_scale and not (cur >= 20 and n < 10 and cur % 10 == 0):
                flush()                       # two separate numbers in a row
            cur += n
            run, after_scale = True, False
        elif sc and run:
            after_scale = True
            if sc == 100:
                cur = (cur or 1) * 100
            else:
                total += (cur or 1) * sc
                cur = 0.0
            tail = rest or ""
        elif tok == "and" and run:
            continue
        else:
            flush()
            out.append(part)
            out.append(" ")
    flush()
    return re.sub(r"\s+([,.;!?।])", r"\1", "".join(out)).strip()


# ── Built-in rules ───────────────────────────────────────────────────────────

def _numbers(t):
    return [(m.start(), float(m.group().replace(",", ""))) for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", t)]


def _quantity(t):
    """Returns (kg, sacks, how) from '20 sacks', '2 mt', '500 kg'."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(sacks?|bags?|bora|boras|बोरा|kg|kgs|kilo|kilos|केजी|किलो|mt|tons?|tonnes?|टन|quintals?|क्विन्टल)", t)
    if not m:
        return None, None, None
    n, unit = float(m.group(1).replace(",", "")), m.group(2)
    if unit.startswith(("sack", "bag", "bora")) or unit == "बोरा":
        return n * SACK_KG, n, f"{n:g} sacks × {SACK_KG} kg"
    if unit.startswith(("mt", "ton", "tonne")) or unit == "टन":
        return n * 1000, None, None
    if unit.startswith("quintal") or unit == "क्विन्टल":
        return n * 100, None, None
    return n, None, None


def _price(t):
    pats = [r"(?:at|@|rate|for)\s*(?:rs\.?|npr|रु\.?)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:/|per|a)?\s*(?:kg|kilo|केजी|किलो)?",
            r"(?:rs\.?|npr|रु\.?)\s*(\d[\d,]*(?:\.\d+)?)\s*(?:/|per)\s*(?:kg|kilo)",
            r"(\d[\d,]*(?:\.\d+)?)\s*(?:rs\.?|rupees?|रुपैयाँ|रु\.?)?\s*(?:/|per|प्रति)\s*(?:kg|kilo|केजी|किलो)",
            r"(?:किलोको|केजीको)\s*(\d[\d,]*(?:\.\d+)?)", r"(\d[\d,]*(?:\.\d+)?)\s*(?:रुपैयाँ\s*)?(?:किलो|केजी)को"]
    for p in pats:
        m = re.search(p, t)
        if m:
            v = float(m.group(1).replace(",", ""))
            if v < 2000:          # a per-kg price, not a total
                return v
    return None


def _amount(t, exclude=()):
    pats = [r"(?:paid|pay|gave|of|total|amount|for|rs\.?|npr|रु\.?|तिरे|तिर्यो|दिए)\s*(?:rs\.?|npr|रु\.?)?\s*(\d[\d,]*(?:\.\d+)?)(?![\d,.])(?!\s*(?:sacks?|bags?|kg|mt|days?|months?|बोरा|दिन|महिना|/|per))",
            r"(\d[\d,]*(?:\.\d+)?)\s*(?:rupees?|rs\.?|रुपैयाँ|रु\.?)?\s*(?:paid|तिरे|तिर्यो|दिए)"]
    for p in pats:
        for m in re.finditer(p, t):
            v = float(m.group(1).replace(",", ""))
            if v not in exclude:
                return v
    return None


def _bare_amount(t, minimum=100):
    """A plain number that isn't a count of days, months, sacks or kg."""
    for m in re.finditer(r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)(?![\d,.])(?!\s*(?:sacks?|bags?|kg|kgs|mt|tons?|days?|months?|बोरा|दिन|महिना|टन|केजी|किलो))", t):
        v = float(m.group(1).replace(",", ""))
        if v >= minimum:
            return v
    return None


def _date(t):
    today = date.today()
    if "yesterday" in t or "हिजो" in t:
        return (today - timedelta(days=1)).isoformat()
    m = re.search(r"(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*", t) or \
        re.search(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s*(\d{1,2})\b", t)
    if m:
        a, b = m.groups()
        day, mon = (int(a), _MONTHS[b]) if a.isdigit() else (int(b), _MONTHS[a])
        try:
            d = date(today.year, mon, day)
            return (d if d <= today else date(today.year - 1, mon, day)).isoformat()
        except ValueError:
            pass
    m = re.search(r"(\d+)\s*days?\s*ago", t)
    if m:
        return (today - timedelta(days=int(m.group(1)))).isoformat()
    return today.isoformat()


def _payment(t):
    if any(w in t for w in ("credit", "udharo", "udhaaro", "उधारो", "later", "पछि तिर्ने", "baki", "बाँकी")):
        return "credit"
    if any(w in t for w in ("bank", "cheque", "check", "esewa", "khalti", "fonepay", "qr", "transfer", "बैंक")):
        return "bank"
    return "cash"


def detect_type(t):
    scores = {}
    for typ, words in _TYPE_WORDS:
        s = sum(1 for w in words if w in t)
        if s:
            scores[typ] = s
    if not scores:
        return None
    # "paid <employee>" without other cues is a wage; handled by caller.
    return max(scores, key=lambda k: (scores[k], -[x for x, _ in _TYPE_WORDS].index(k)))


def parse_builtin(text, L=None):
    L = L or _lists()
    raw = text.strip()
    t = " " + words_to_digits(raw.translate(_DEV_DIGITS).lower()) + " "
    typ = detect_type(t)
    emp, emp_score = match_person(raw, L["employees"])
    if (typ in (None, "expense") and emp and re.search(r"\b(paid|pay|gave)\b|तिरे|दिए", t)) or (typ is None and emp):
        typ = "wage"
    if typ is None:
        return {"ok": False, "message": "I couldn't tell what kind of entry this is. Try starting with "
                "sold, bought, spent, lost, paid wage, stored or took out."}

    f, warn, shown = {}, [], []
    kg, sacks, how = _quantity(t)
    price = _price(t)
    nums = [n for _, n in _numbers(t)]

    if typ in ("sale", "purchase"):
        prod, w = match_product(t, L["products"], require_stock=(typ == "sale"))
        if prod:
            f["product_id"] = prod["id"]
            shown.append(("Product", prod["name"]))
        else:
            warn.append(w)
        if kg:
            f["quantity_kg"] = round(kg, 2)
            shown.append(("Quantity", f"{kg:,.0f} kg" + (f" ({how})" if how else "")))
        else:
            warn.append("Quantity not found.")
        if price is None and kg:
            total = _amount(t, exclude=(sacks, kg))
            if total and total > 2000:
                price = round(total / kg, 2)
                shown.append(("Total given", f"Rs. {total:,.0f}"))
        if price is not None:
            f["price_per_kg"] = price
            shown.append(("Price", f"Rs. {price:,.2f}/kg"))
        else:
            warn.append("Price per kg not found.")
        f["payment_method"] = _payment(t)
        shown.append(("Payment", f["payment_method"]))
        people = L["customers"] if typ == "sale" else L["suppliers"]
        person, _ = match_person(raw, people)
        key = "customer" if typ == "sale" else "supplier"
        if person:
            f[f"{key}_id"] = person["id"]
            shown.append((key.title(), person["name"]))
        else:
            new = _name_after(raw, ["to", "from", "by", "with"])
            if new:
                f[f"{key}_name"] = new
                shown.append((key.title(), f"{new} (new — will be added)"))
        if "half" in t and f["payment_method"] == "credit":
            warn.append("Part was paid now: after saving, record that payment on the Sales page.")

    elif typ == "expense":
        amt = _amount(t) or (max(nums) if nums else None)
        if amt:
            f["amount_npr"] = amt
            shown.append(("Amount", f"Rs. {amt:,.0f}"))
        else:
            warn.append("Amount not found.")
        cat = next((c for c, words in _EXPENSE_CATS if any(w in t for w in words)), "Other")
        f["category"] = cat
        shown.append(("Category", cat))
        desc = re.sub(r"\s+", " ", re.sub(r"(rs\.?|npr|रु\.?)?\s*\d[\d,]*(\.\d+)?", "", raw)).strip(" ,.")
        f["description"] = desc[:120]

    elif typ == "loss":
        prod, w = match_product(t, L["products"])
        if prod:
            f["product_id"] = prod["id"]
            shown.append(("Product", prod["name"]))
        else:
            warn.append(w)
        if kg:
            f["quantity_lost_kg"] = round(kg, 2)
            shown.append(("Lost", f"{kg:,.0f} kg" + (f" ({how})" if how else "")))
        else:
            warn.append("Quantity lost not found.")
        stage, reason = next(((s, r) for words, s, r in _LOSS if any(w in t for w in words)),
                             ("storage", "Spoilage / Rotting"))
        f["loss_stage"], f["loss_reason"] = stage, reason
        shown.append(("Reason", reason))
        room = re.search(r"(?:chamber|room|चेम्बर)\s*(\d+)", t)
        f["notes"] = f"Chamber {room.group(1)}" if room else ""

    elif typ == "wage":
        if emp:
            f["employee_id"] = emp["id"]
            shown.append(("Employee", emp["name"]))
        else:
            warn.append("Employee not found in the records.")
        m = re.search(r"(\d+(?:\.\d+)?)\s*(days?|दिन)", t)
        mm = re.search(r"(\d+(?:\.\d+)?)\s*(months?|महिना)", t) or (re.search(r"\b(a|one|1)\s+month|महिनाको|salary|तलब", t))
        amt = _amount(t, exclude=tuple(float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*(?:days?|months?|दिन|महिना)", t))) \
            or _bare_amount(t)
        if emp and emp.get("pay_type") == "monthly":
            months = float(mm.group(1)) if mm and mm.lastindex and mm.group(1).replace(".", "").isdigit() else 1.0
            f["days_worked"] = months
            shown.append(("Months", f"{months:g}"))
            f["total_amount_npr"] = amt or emp["daily_wage_npr"] * months
        else:
            days = float(m.group(1)) if m else None
            if days:
                f["days_worked"] = days
                shown.append(("Days", f"{days:g}"))
            f["total_amount_npr"] = amt or ((emp["daily_wage_npr"] * days) if emp and days else None)
            if not days:
                warn.append("Number of days not found.")
        if f.get("total_amount_npr"):
            shown.append(("Amount", f"Rs. {f['total_amount_npr']:,.0f}"))

    elif typ == "intake":
        prod, w = match_product(t, [p for p in L["products"]])
        if prod:
            f["product_id"] = prod["id"]
            shown.append(("Product", prod["name"]))
        else:
            warn.append(w)
        if sacks:
            f["sacks_in"] = int(sacks)
            f["weight_kg"] = sacks * SACK_KG
            shown.append(("Sacks", f"{sacks:g}"))
        else:
            warn.append("Number of sacks not found.")
        person, _ = match_person(raw, L["customers"])
        if person:
            f["customer_id"] = person["id"]
            shown.append(("Farmer", person["name"]))
        else:
            new = _name_after(raw, ["from", "by", "for"])
            if not new:
                m = re.match(r"\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s", raw)
                new = m.group(1) if m else None
            if new:
                f["customer_name"] = new
                shown.append(("Farmer", f"{new} (new — will be added)"))
            else:
                warn.append("Farmer not found.")
        upfront = _amount(t, exclude=(sacks or -1, (sacks or 0) * SACK_KG)) or _bare_amount(t)
        if upfront and re.search(r"paid|advance|upfront|तिरे|अग्रिम", t):
            f["upfront_paid_npr"] = upfront
            shown.append(("Paid upfront", f"Rs. {upfront:,.0f}"))

    elif typ == "withdrawal":
        person, _ = match_person(raw, [{"id": r["customer_id"], "name": r["customer_name"]} for r in L["storage"]])
        recs = [r for r in L["storage"] if person and r["customer_id"] == person["id"]]
        if len(recs) > 1:
            prod, _ = match_product(t, L["products"])
            if prod:
                recs = [r for r in recs if r["product_id"] == prod["id"]] or recs
        if len(recs) == 1:
            r = recs[0]
            f["storage_record_id"] = r["id"]
            shown.append(("Storage", f"{r['customer_name']} — {r['product_name']} ({r['sacks_remaining']} sacks left)"))
        elif recs:
            warn.append(f"{person['name']} has {len(recs)} active storage records; choose one.")
        else:
            warn.append("No active storage found for this farmer.")
        if sacks:
            f["sacks_withdrawn"] = int(sacks)
            shown.append(("Sacks out", f"{sacks:g}"))
            if len(recs) == 1 and sacks > recs[0]["sacks_remaining"]:
                warn.append(f"Only {recs[0]['sacks_remaining']} sacks are left in storage.")
        else:
            warn.append("Number of sacks not found.")
        paid = _amount(t, exclude=(sacks or -1,))
        if paid is not None and re.search(r"paid|pay|gave|तिरे|तिर्यो|दिए", t):
            f["amount_paid_npr"] = paid
            shown.append(("Rent paid now", f"Rs. {paid:,.0f}"))
        elif re.search(r"nothing|no rent|didn.t pay|unpaid|तिरेनन्|तिरेन", t):
            f["amount_paid_npr"] = 0
            shown.append(("Rent paid now", "Rs. 0"))

    date_field = {"wage": "payment_date", "intake": "date_in", "withdrawal": "withdrawal_date"}.get(typ, "date")
    f[date_field] = _date(t)
    if f[date_field] != date.today().isoformat():
        shown.append(("Date", f[date_field]))
    return {"ok": True, "type": typ, "fields": f, "shown": shown, "warnings": [w for w in warn if w]}


# ── Claude ───────────────────────────────────────────────────────────────────

MODEL = "claude-opus-5-5"
_claude_down_until = 0.0
_claude_down_note = None

_N_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}
_N_NUM = {"anyOf": [{"type": "number"}, {"type": "null"}]}
SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": list(TYPES) + ["unclear"]},
        "product": _N_STR, "person": _N_STR, "person_is_new": {"type": "boolean"},
        "storage_record_id": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "quantity": _N_NUM, "unit": {"anyOf": [{"type": "string", "enum": ["kg", "sacks", "mt"]}, {"type": "null"}]},
        "price_per_kg": _N_NUM, "amount_npr": _N_NUM, "days_or_months": _N_NUM,
        "payment_method": {"anyOf": [{"type": "string", "enum": ["cash", "bank", "credit"]}, {"type": "null"}]},
        "expense_category": {"anyOf": [{"type": "string", "enum": ["Transport", "Storage Rental", "Processing",
                                                                    "Packaging", "Utilities", "Maintenance", "Other"]},
                                       {"type": "null"}]},
        "loss_reason": {"anyOf": [{"type": "string", "enum": ["Spoilage / Rotting", "Theft / Unknown", "Grading Waste",
                                                               "Rejected Produce", "Unsold Remainder"]}, {"type": "null"}]},
        "date": _N_STR, "description": _N_STR,
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["type", "product", "person", "person_is_new", "storage_record_id", "quantity", "unit",
                 "price_per_kg", "amount_npr", "days_or_months", "payment_method", "expense_category",
                 "loss_reason", "date", "description", "warnings"],
    "additionalProperties": False,
}
_STAGE = {"Spoilage / Rotting": "storage", "Theft / Unknown": "storage", "Grading Waste": "processing",
          "Rejected Produce": "processing", "Unsold Remainder": "end_of_sale"}


def parse_claude(text, L):
    import anthropic
    lists = {
        "products": [p["name"] for p in L["products"]],
        "customers": [c["name"] for c in L["customers"]][:400],
        "suppliers": [s["name"] for s in L["suppliers"]][:200],
        "employees": [e["name"] for e in L["employees"]],
        "active_storage": [{"id": r["id"], "farmer": r["customer_name"], "product": r["product_name"],
                            "sacks_left": r["sacks_remaining"]} for r in L["storage"]][:400],
    }
    system = f"""You turn one sentence from staff at a Nepali cold-storage business (seed potatoes and apples) \
into a record for their bookkeeping app. The sentence may be English, Nepali, or a mix, possibly from voice \
dictation with spelling errors. Today is {date.today().isoformat()}.

Types: sale (we sold our produce), purchase (we bought produce), expense (any other cost), loss (produce \
rotted, was graded out, rejected, stolen or left unsold), wage (paid an employee), intake (a farmer brought \
sacks to store with us), withdrawal (a farmer took stored sacks out, maybe paying rent).

Rules:
- person, product: copy the exact spelling from the lists below when it is clearly the same one (Nepali \
spellings and nicknames like "Ram dai" count). If the person is not in the list, give their name in English \
spelling and set person_is_new true. For a withdrawal, set storage_record_id from active_storage.
- quantity with unit: sacks, kg or mt (1 quintal = 100 kg -> give kg). Prices are Rs. per kg.
- amount_npr: a total in rupees (expense amount, wage paid, rent paid now, or a sale/purchase total when no \
per-kg price is given).
- days_or_months: days worked for a daily employee, months for a monthly one.
- payment_method: credit if it was not paid now (उधारो, "baki"), bank for bank/eSewa/Khalti/cheque, else cash.
- date: ISO date; resolve words like yesterday/हिजो.
- Never guess numbers that were not said: use null and add a short warning instead.
- type "unclear" if the sentence is not one of these records.

Lists from the app:
{json.dumps(lists, ensure_ascii=False)}"""
    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=MODEL, max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        system=system,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": text}],
    )
    if resp.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"Claude stopped: {resp.stop_reason}")
    out = json.loads("".join(b.text for b in resp.content if b.type == "text"))
    return _from_claude(out, L)


def _from_claude(o, L):
    typ = o["type"]
    if typ == "unclear":
        return {"ok": False, "message": "I couldn't tell what kind of entry this is. "
                + " ".join(o.get("warnings") or [])}
    f, shown, warn = {}, [], list(o.get("warnings") or [])
    byname = lambda items, n: next((i for i in items if n and i["name"].lower() == n.lower()), None)
    prod = byname(L["products"], o["product"])
    qty = o["quantity"]
    kg = None
    if qty is not None:
        kg = qty * {"sacks": SACK_KG, "mt": 1000}.get(o["unit"] or "kg", 1)

    def person(items, key, label):
        p = byname(items, o["person"])
        if p:
            f[f"{key}_id"] = p["id"]
            shown.append((label, p["name"]))
        elif o["person"]:
            f[f"{key}_name"] = o["person"]
            shown.append((label, f"{o['person']} (new — will be added)"))

    if typ in ("sale", "purchase", "loss", "intake") and prod:
        f["product_id"] = prod["id"]
        shown.append(("Product", prod["name"]))
    elif typ in ("sale", "purchase", "loss", "intake"):
        warn.append("Product not recognised.")
    if typ in ("sale", "purchase"):
        person(L["customers"] if typ == "sale" else L["suppliers"], "customer" if typ == "sale" else "supplier",
               "Customer" if typ == "sale" else "Supplier")
        if kg:
            f["quantity_kg"] = kg
            shown.append(("Quantity", f"{kg:,.0f} kg" + (f" ({qty:g} sacks × {SACK_KG} kg)" if o["unit"] == "sacks" else "")))
        price = o["price_per_kg"] or (round(o["amount_npr"] / kg, 2) if o["amount_npr"] and kg else None)
        if price:
            f["price_per_kg"] = price
            shown.append(("Price", f"Rs. {price:,.2f}/kg"))
        f["payment_method"] = o["payment_method"] or "cash"
        shown.append(("Payment", f["payment_method"]))
    elif typ == "expense":
        if o["amount_npr"]:
            f["amount_npr"] = o["amount_npr"]
            shown.append(("Amount", f"Rs. {o['amount_npr']:,.0f}"))
        f["category"] = o["expense_category"] or "Other"
        f["description"] = o["description"] or ""
        shown.append(("Category", f["category"]))
    elif typ == "loss":
        if kg:
            f["quantity_lost_kg"] = kg
            shown.append(("Lost", f"{kg:,.0f} kg"))
        reason = o["loss_reason"] or "Spoilage / Rotting"
        f["loss_stage"], f["loss_reason"], f["notes"] = _STAGE[reason], reason, o["description"] or ""
        shown.append(("Reason", reason))
    elif typ == "wage":
        e = byname(L["employees"], o["person"])
        if e:
            f["employee_id"] = e["id"]
            shown.append(("Employee", e["name"]))
        n = o["days_or_months"] or (1 if e and e["pay_type"] == "monthly" else None)
        if n:
            f["days_worked"] = n
            shown.append(("Months" if e and e["pay_type"] == "monthly" else "Days", f"{n:g}"))
        total = o["amount_npr"] or (e["daily_wage_npr"] * n if e and n else None)
        if total:
            f["total_amount_npr"] = total
            shown.append(("Amount", f"Rs. {total:,.0f}"))
    elif typ == "intake":
        person(L["customers"], "customer", "Farmer")
        if qty:
            sacks = qty if o["unit"] in (None, "sacks") else round(kg / SACK_KG)
            f["sacks_in"], f["weight_kg"] = int(sacks), sacks * SACK_KG
            shown.append(("Sacks", f"{sacks:g}"))
        if o["amount_npr"]:
            f["upfront_paid_npr"] = o["amount_npr"]
            shown.append(("Paid upfront", f"Rs. {o['amount_npr']:,.0f}"))
    elif typ == "withdrawal":
        rec = next((r for r in L["storage"] if r["id"] == o["storage_record_id"]), None)
        if rec:
            f["storage_record_id"] = rec["id"]
            shown.append(("Storage", f"{rec['customer_name']} — {rec['product_name']} ({rec['sacks_remaining']} sacks left)"))
        else:
            warn.append("No matching active storage record; choose one.")
        if qty:
            sacks = qty if o["unit"] in (None, "sacks") else round(kg / SACK_KG)
            f["sacks_withdrawn"] = int(sacks)
            shown.append(("Sacks out", f"{sacks:g}"))
        if o["amount_npr"] is not None:
            f["amount_paid_npr"] = o["amount_npr"]
            shown.append(("Rent paid now", f"Rs. {o['amount_npr']:,.0f}"))
    date_field = {"wage": "payment_date", "intake": "date_in", "withdrawal": "withdrawal_date"}.get(typ, "date")
    try:
        f[date_field] = date.fromisoformat(o["date"]).isoformat() if o["date"] else date.today().isoformat()
    except ValueError:
        f[date_field] = date.today().isoformat()
    if f[date_field] != date.today().isoformat():
        shown.append(("Date", f[date_field]))
    return {"ok": True, "type": typ, "fields": f, "shown": shown, "warnings": warn}


# ── Entry point ──────────────────────────────────────────────────────────────

def parse(text):
    global _claude_down_until, _claude_down_note
    text = (text or "").strip()
    if not text:
        return {"ok": False, "message": "Say or type what happened first."}
    if len(text) > 500:
        return {"ok": False, "message": "Keep it to one entry (under 500 characters)."}
    L = _lists()
    note = _claude_down_note
    from db_path import is_public
    if is_public():
        note = "This public demo uses the built-in reader only (Claude runs on the owner's computer)."
    elif time.time() >= _claude_down_until:
        try:
            r = parse_claude(text, L)
            _claude_down_note = None
            r["engine"] = "claude"
            return _finish(r)
        except TypeError as e:            # SDK: no credentials configured
            if "authentication" not in str(e).lower():
                raise
            note = _claude_down_note = "Claude isn't signed in, so the built-in reader was used."
            _claude_down_until = time.time() + 600
        except Exception as e:            # network, auth, credits, refusal...
            note = _claude_down_note = f"Claude was unavailable ({type(e).__name__}), so the built-in reader was used."
            _claude_down_until = time.time() + 120
    r = parse_builtin(text, L)
    r["engine"] = "built-in"
    if note:
        r["engine_note"] = note
    return _finish(r)


def _finish(r):
    if r.get("ok"):
        r["modal"] = TYPES[r["type"]]["modal"]
        r["label"] = TYPES[r["type"]]["label"]
    return r


if __name__ == "__main__":
    import sys
    print(json.dumps(parse(" ".join(sys.argv[1:])), indent=1, ensure_ascii=False))
