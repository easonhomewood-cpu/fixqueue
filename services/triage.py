"""
services/triage.py — APPLICATION TIER business logic (pure Python, no Flask, no SQL).

This is where the "decisions" happen:
  * validate_request()   -> server-side input validation
  * apply_safety_rules() -> hard-coded life-safety escalation (AI suggests, rules guarantee)
  * rules_classify()     -> keyword fallback when the AI is unavailable
  * pick_vendor()        -> preferred vendor with the lightest open workload
  * compute_due_at()     -> SLA deadline from urgency
  * sla_status()         -> on track / due soon / overdue
"""
import re
from datetime import datetime, timedelta

TRADES = ["plumbing", "electrical", "hvac", "appliance", "locks_doors", "pest", "general"]
URGENCIES = ["emergency", "urgent", "routine"]
STATUSES = ["New", "Assigned", "In Progress", "Waiting on Parts", "Completed"]

# Service-level agreement: how many hours we promise to respond within.
SLA_HOURS = {"emergency": 4, "urgent": 24, "routine": 72}

TRADE_LABELS = {
    "plumbing": "Plumbing", "electrical": "Electrical", "hvac": "HVAC",
    "appliance": "Appliance", "locks_doors": "Locks & Doors", "pest": "Pest Control",
    "general": "General",
}

# Ballpark cost ranges used by the rules fallback (USD).
DEFAULT_COSTS = {
    "plumbing": (120, 450), "electrical": (150, 500), "hvac": (150, 900),
    "appliance": (100, 400), "locks_doors": (75, 250), "pest": (100, 300),
    "general": (75, 300),
}

# Life-safety phrases. If any match, the ticket is forced to EMERGENCY no matter
# what the AI said. Never let a model be the only thing standing between a
# tenant and a gas leak.
SAFETY_PATTERNS = {
    r"\bgas (smell|leak)|smell(s|ing)? (of |like )?gas\b": ("plumbing", "Possible gas leak"),
    r"\bcarbon monoxide|\bco (alarm|detector)": ("hvac", "Carbon monoxide alarm"),
    r"\bsparks?\b|\bsparking\b|\bsmoke\b|\bburning smell|\bfire\b": ("electrical", "Sparks, smoke or burning"),
    r"\bflood(ing|ed)?\b|\bburst\b|\bwater (pouring|gushing|everywhere)": ("plumbing", "Active flooding / burst pipe"),
    r"(leak\w*|drip\w*|water)\b.{0,40}\bceiling|\bceiling\b.{0,40}(leak\w*|drip\w*|water)": ("plumbing", "Water coming through ceiling"),
    r"\bsewage\b|\bsewer back": ("plumbing", "Sewage backup"),
    r"\bno heat\b|\bheat (is )?(out|not working)|\bheater (is )?(broken|out)": ("hvac", "No heat"),
    r"\bcan'?t lock|\bwon'?t lock|\bbroken (front )?door|\bbreak[- ]?in": ("locks_doors", "Unit cannot be secured"),
}

# Keyword map for the rules-based fallback classifier.
TRADE_KEYWORDS = {
    "plumbing": ["leak", "drip", "toilet", "sink", "drain", "clog", "faucet", "pipe", "water heater",
                 "shower", "tub", "garbage disposal", "sewage", "flood"],
    "electrical": ["outlet", "breaker", "light", "switch", "power", "wiring", "spark", "electric"],
    "hvac": ["ac", "a/c", "air condition", "heat", "furnace", "thermostat", "hvac", "vent", "cold air",
             "warm air"],
    "appliance": ["fridge", "refrigerator", "dishwasher", "oven", "stove", "washer", "dryer",
                  "microwave", "freezer", "ice maker"],
    "locks_doors": ["lock", "key", "door", "deadbolt", "window", "latch"],
    "pest": ["roach", "mice", "mouse", "rat", "ant", "bug", "termite", "pest", "bed bug", "wasp"],
}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\D*(\d\D*){10,15}$")  # 10–15 digits, any formatting
UNIT_RE = re.compile(r"^[A-Za-z0-9\- ]{1,10}$")


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate_request(form, valid_property_ids):
    """Return (clean_data, errors). Never trust the browser — JS checks are a convenience only."""
    errors = {}
    clean = {}

    name = (form.get("tenant_name") or "").strip()
    if not 2 <= len(name) <= 80:
        errors["tenant_name"] = "Please enter your name (2–80 characters)."
    clean["tenant_name"] = name

    email = (form.get("tenant_email") or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 120:
        errors["tenant_email"] = "Please enter a valid email address."
    clean["tenant_email"] = email

    phone = (form.get("tenant_phone") or "").strip()
    if not PHONE_RE.match(phone):
        errors["tenant_phone"] = "Please enter a phone number with at least 10 digits."
    clean["tenant_phone"] = phone

    try:
        property_id = int(form.get("property_id", ""))
        if property_id not in valid_property_ids:
            raise ValueError
        clean["property_id"] = property_id
    except ValueError:
        errors["property_id"] = "Please choose your property."
        clean["property_id"] = None

    unit = (form.get("unit") or "").strip().upper()
    if not UNIT_RE.match(unit):
        errors["unit"] = "Unit should be letters/numbers only (max 10)."
    clean["unit"] = unit

    description = (form.get("description") or "").strip()
    if len(description) < 15:
        errors["description"] = "Please describe the problem in a bit more detail (15+ characters)."
    elif len(description) > 1000:
        errors["description"] = "Please keep the description under 1,000 characters."
    clean["description"] = description

    clean["permission_to_enter"] = 1 if form.get("permission_to_enter") == "yes" else 0
    return clean, errors


def validate_status_update(form):
    errors = []
    status = form.get("status", "")
    if status not in STATUSES:
        errors.append("Choose a valid status.")
    note = (form.get("note") or "").strip()
    if len(note) > 500:
        errors.append("Notes must be under 500 characters.")
    actual_cost = None
    raw_cost = (form.get("actual_cost") or "").strip().replace("$", "").replace(",", "")
    if raw_cost:
        try:
            actual_cost = round(float(raw_cost), 2)
            if not 0 <= actual_cost <= 100000:
                raise ValueError
        except ValueError:
            errors.append("Actual cost must be a number between 0 and 100,000.")
            actual_cost = None
    return {"status": status, "note": note, "actual_cost": actual_cost}, errors


# ---------------------------------------------------------------------------
# Classification helpers
# ---------------------------------------------------------------------------
def apply_safety_rules(description: str, triage: dict) -> dict:
    """Force EMERGENCY for life-safety keywords, regardless of the AI's answer."""
    text = description.lower()
    for pattern, (trade, reason) in SAFETY_PATTERNS.items():
        if re.search(pattern, text):
            if triage["urgency"] != "emergency":
                triage["safety_override"] = 1
            triage["urgency"] = "emergency"
            if triage["trade"] == "general":
                triage["trade"] = trade
            triage["safety_reason"] = reason
            break
    return triage


def rules_classify(description: str) -> dict:
    """Keyword-based fallback so the app keeps working if the AI API is down."""
    text = description.lower()
    scores = {trade: sum(1 for kw in kws if kw in text) for trade, kws in TRADE_KEYWORDS.items()}
    trade = max(scores, key=scores.get) if max(scores.values()) > 0 else "general"

    urgency = "routine"
    if any(w in text for w in ["not working", "broken", "won't", "doesn't work", "no hot water",
                               "no ac", "no a/c", "leak", "drip", "water on the floor"]):
        urgency = "urgent"

    low, high = DEFAULT_COSTS[trade]
    first_sentence = re.split(r"[.!?\n]", description.strip())[0][:80]
    return {
        "trade": trade,
        "urgency": urgency,
        "summary": first_sentence or "Maintenance request",
        "est_cost_low": low,
        "est_cost_high": high,
        "tenant_tip": None,
        "triage_source": "rules",
        "safety_override": 0,
    }


# ---------------------------------------------------------------------------
# Workflow decisions
# ---------------------------------------------------------------------------
def pick_vendor(vendors):
    """
    Choose a vendor: prefer rank 1, but if the preferred vendor already has
    3+ open jobs, spill over to the next-best vendor with less work.
    `vendors` are rows ordered by rank with an `open_jobs` column.
    """
    if not vendors:
        return None
    best = vendors[0]
    if best["open_jobs"] >= 3:
        lighter = min(vendors, key=lambda v: (v["open_jobs"], v["rank"]))
        best = lighter
    return best


def compute_due_at(created_at: datetime, urgency: str) -> datetime:
    return created_at + timedelta(hours=SLA_HOURS[urgency])


def sla_status(due_at_str: str, status: str, now: datetime | None = None) -> str:
    """Label used by the dashboard badges."""
    if status == "Completed":
        return "done"
    now = now or datetime.now()
    due = datetime.strptime(due_at_str, "%Y-%m-%d %H:%M:%S")
    if now > due:
        return "overdue"
    if due - now <= timedelta(hours=4):
        return "due-soon"
    return "on-track"


def hours_label(due_at_str: str, now: datetime | None = None) -> str:
    now = now or datetime.now()
    due = datetime.strptime(due_at_str, "%Y-%m-%d %H:%M:%S")
    delta_h = (due - now).total_seconds() / 3600
    if delta_h >= 0:
        return f"due in {delta_h:.0f}h" if delta_h >= 1 else "due in <1h"
    return f"{abs(delta_h):.0f}h overdue"