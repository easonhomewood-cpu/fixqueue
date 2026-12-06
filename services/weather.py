"""
services/weather.py — INTEGRATION #2 (third-party, non-AI): Open-Meteo forecast API.

What we SEND:   GET https://api.open-meteo.com/v1/forecast with the property's
                latitude/longitude, asking for 7 days of daily min/max temps in °F.
What COMES BACK: JSON with parallel arrays: daily.time[], daily.temperature_2m_min[], ...

Business logic: any day at or below the freeze threshold (32°F by default) is a
freeze risk. Properties with units that have exposed pipes get a "freeze alert"
so the manager can warn tenants (drip faucets, open cabinets) BEFORE pipes burst.

Error handling: timeouts, HTTP errors and malformed JSON all return
{"ok": False, "error": "..."} so the page shows a friendly message instead of crashing.
Results are cached for 30 minutes so we don't hammer the API.
"""
import logging
import time
from datetime import datetime

import requests

log = logging.getLogger(__name__)

_CACHE: dict = {}
CACHE_SECONDS = 30 * 60


def get_freeze_forecast(lat: float, lon: float, api_url: str, threshold_f: float = 32.0) -> dict:
    key = (round(lat, 3), round(lon, 3), threshold_f)
    cached = _CACHE.get(key)
    if cached and time.time() - cached[0] < CACHE_SECONDS:
        return cached[1]

    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_min,temperature_2m_max",
        "temperature_unit": "fahrenheit",
        "timezone": "America/Chicago",
        "forecast_days": 7,
    }
    try:
        resp = requests.get(api_url, params=params, timeout=8)
        resp.raise_for_status()
        daily = resp.json()["daily"]
        days = []
        for date_str, tmin, tmax in zip(daily["time"], daily["temperature_2m_min"],
                                        daily["temperature_2m_max"]):
            if tmin is None or tmax is None:
                continue
            days.append({
                "date": date_str,
                "label": datetime.strptime(date_str, "%Y-%m-%d").strftime("%a %b %d"),
                "min": round(tmin),
                "max": round(tmax),
                "freeze": tmin <= threshold_f,
            })
        if not days:
            raise ValueError("Forecast contained no usable days")
        result = {
            "ok": True,
            "days": days,
            "freeze_days": [d for d in days if d["freeze"]],
            "coldest": min(d["min"] for d in days),
        }
    except requests.Timeout:
        log.error("Weather API timed out")
        result = {"ok": False, "error": "The weather service took too long to respond. Try again in a minute."}
    except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
        log.error("Weather API error: %s", exc)
        result = {"ok": False, "error": "Weather data is unavailable right now. Try again later."}

    if result["ok"]:
        _CACHE[key] = (time.time(), result)
    return result


def tenant_freeze_notice(property_name: str, first_freeze_label: str, low_f: int) -> str:
    """Ready-to-send tenant message (business logic, no AI needed)."""
    return (
        f"Freeze warning for {property_name}: temperatures are forecast to drop to {low_f}°F "
        f"starting {first_freeze_label}. To protect your pipes, please (1) let indoor faucets "
        f"drip overnight, (2) open the cabinet doors under sinks, (3) keep your thermostat at "
        f"55°F or higher, and (4) report any loss of water pressure right away through the "
        f"FixQueue maintenance portal."
    )
