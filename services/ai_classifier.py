"""
services/ai_classifier.py — INTEGRATION #1: OpenAI (gpt-5.4-nano).

What we SEND:   the tenant's description + the list of allowed trades/urgencies.
What COMES BACK: a JSON object {trade, urgency, summary, est_cost_low, est_cost_high, tenant_tip}.

Defensive design:
  * The call only happens on the server (Flask) — the API key never reaches the browser.
  * We ask for JSON and then VALIDATE every field; we never trust the model blindly.
  * Any failure (no key, timeout, bad JSON, bad values) falls back to the
    rules-based classifier, so the tenant still gets a ticket.
"""
import json
import logging

from openai import OpenAI

from services.triage import TRADES, URGENCIES, rules_classify

log = logging.getLogger(__name__)

SYSTEM_PROMPT = f"""You are a maintenance dispatcher for a residential property management company.
Classify the tenant's maintenance request. Respond with ONLY a JSON object with these keys:
  "trade": one of {TRADES}
  "urgency": one of {URGENCIES}
      emergency = risk to safety or major property damage right now (active leak, no heat in freezing weather, gas, sparks, unit can't be locked)
      urgent    = major inconvenience, fix within 24h (no AC in summer, fridge out, only toilet clogged)
      routine   = everything else
  "summary": a 3-10 word summary for the work order
  "est_cost_low": integer USD estimate (low end, labor + parts)
  "est_cost_high": integer USD estimate (high end)
  "tenant_tip": one short, safe sentence the tenant can do while waiting (or "" if none)
Never include anything other than the JSON object."""


def classify_with_ai(description: str, api_key: str | None, model: str,
                     base_url: str | None = None, timeout: float = 20) -> dict:
    """Return a triage dict. Uses AI when possible, otherwise the rules fallback."""
    if not api_key:
        log.warning("OPENAI_API_KEY not set — using rules-based triage.")
        return rules_classify(description)

    try:
        client = OpenAI(api_key=api_key, base_url=base_url or "https://api.openai.com/v1",
                        timeout=timeout, max_retries=1)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Tenant request:\n\"\"\"{description}\"\"\""},
            ],
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content or ""
        return _validate_ai_output(json.loads(raw), description)
    except Exception as exc:  # network error, auth error, timeout, bad JSON...
        log.error("AI triage failed (%s) — using rules-based triage.", exc)
        return rules_classify(description)


def _validate_ai_output(data: dict, description: str) -> dict:
    """Check every field the model returned; raise if anything is off."""
    trade = str(data.get("trade", "")).strip().lower()
    urgency = str(data.get("urgency", "")).strip().lower()
    if trade not in TRADES or urgency not in URGENCIES:
        raise ValueError(f"Model returned invalid trade/urgency: {trade!r}/{urgency!r}")

    low = int(float(data.get("est_cost_low", 0)))
    high = int(float(data.get("est_cost_high", 0)))
    if low < 0 or high < low or high > 50000:
        raise ValueError(f"Unreasonable cost range: {low}-{high}")

    summary = str(data.get("summary", "")).strip()[:100] or description[:80]
    tip = str(data.get("tenant_tip", "")).strip()[:200] or None

    return {
        "trade": trade,
        "urgency": urgency,
        "summary": summary,
        "est_cost_low": low,
        "est_cost_high": high,
        "tenant_tip": tip,
        "triage_source": "ai",
        "safety_override": 0,
    }