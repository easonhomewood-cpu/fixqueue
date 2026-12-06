# FixQueue: Maintenance Request Triage

**FixQueue** is a Flask web app for residential property managers. Tenants submit maintenance
requests in plain English. FixQueue uses AI to classify each one by **trade**, **urgency** and
**estimated cost**. It then forces **life-safety issues** (gas, sparks, flooding, no heat) to
emergency status, **assigns a vendor** based on preference and workload, and sets a
**response deadline (SLA)**. Managers work from a prioritized dashboard. A live weather
integration warns them about **freezing nights** at each property before pipes burst.

![Architecture](docs/architecture.png)

## Features

| Feature | Where |
|---|---|
| Tenant request form with client-side (JS) and server-side validation | `/request` |
| AI triage (gpt-5.4-nano) with validated JSON output and a rules-based fallback | `services/ai_classifier.py` |
| Safety override rules: life-safety keywords always become EMERGENCY | `services/triage.py` |
| Vendor auto-assignment (preferred vendor, overflow when overloaded) | `services/triage.py` |
| SLA deadlines: emergency 4h · urgent 24h · routine 72h | `services/triage.py` |
| Manager dashboard with filters, overdue flags and cost exposure | `/dashboard` |
| Ticket detail, status updates, actual cost and audit log | `/ticket/<id>` |
| Freeze alerts from the Open-Meteo weather API, plus a ready-to-send tenant notice | `/alerts` |
| One-click preventive "freeze prep" work order | `POST /alerts/<id>/prep` |
| CSV export of all tickets | `/export.csv` |

## Tech stack

- **Presentation:** Jinja templates (`templates/`, shared `base.html`), custom CSS (`static/css/style.css`), vanilla JS (`static/js/app.js`)
- **Application:** Python 3.10+, Flask
- **Data:** SQLite (`database.py`, `schema.sql`)
- **Integrations:** OpenAI API (gpt-5.4-nano), Open-Meteo forecast API (third-party, non-AI), CSV export

## Install and run

```bash
git clone https://github.com/<your-username>/fixqueue.git
cd fixqueue

python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate

pip install -r requirements.txt

cp .env.example .env      # Windows: copy .env.example .env
# then edit .env and fill in SECRET_KEY and OPENAI_API_KEY

flask run                 # or: python app.py
```

Open http://127.0.0.1:5000. The SQLite database (`fixqueue.db`) is created and loaded with
demo properties, vendors and tickets the first time the app runs. Delete the file to reset it.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `SECRET_KEY` | Yes | Signs Flask session cookies (CSRF tokens, flash messages). Generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `OPENAI_API_KEY` | Recommended | Class AI key. If it's missing, the app falls back to rules-based triage. |
| `OPENAI_MODEL` | No | Defaults to `gpt-5.4-nano` |
| `OPENAI_BASE_URL` | No | Only if the class key uses a custom endpoint |
| `WEATHER_API_URL` | No | Defaults to `https://api.open-meteo.com/v1/forecast` (no key needed) |
| `FREEZE_THRESHOLD_F` | No | Freeze alert temperature, default `32` |
| `DATABASE_PATH` | No | SQLite file path, default `fixqueue.db` |

`.env` is listed in `.gitignore` and is never committed. `.env.example` shows the variable names with placeholder values.

## Security

- All secrets are loaded from environment variables (`config.py`). The app refuses to start without `SECRET_KEY`.
- All outside API calls happen on the server. A Content-Security-Policy header (`connect-src 'self'`) stops the browser from calling any outside service.
- Server-side validation of every field. The JS validation is a convenience, not the protection.
- Parameterized SQL everywhere (`?` placeholders), which prevents SQL injection.
- CSRF token on every POST form, and session cookies are HttpOnly with SameSite=Lax.
- Jinja auto-escapes all output (XSS protection), and the AI output is validated against allowed values.
- The AI never has the final say on safety: keyword rules force EMERGENCY for gas, sparks, flooding and similar.
- Friendly error pages for 400/404/413/500. A failing API falls back gracefully instead of crashing.
- Request size is capped at 64 KB.

## Project structure

```
fixqueue/
├── app.py                 # Flask routes (application tier)
├── config.py              # loads env vars
├── database.py            # all SQL (data tier)
├── schema.sql             # table definitions
├── services/
│   ├── triage.py          # validation + business rules
│   ├── ai_classifier.py   # OpenAI integration + fallback
│   └── weather.py         # Open-Meteo integration
├── templates/             # Jinja pages (base.html layout)
├── static/css/style.css
├── static/js/app.js
├── docs/architecture.png  # n-tier diagram
├── .env.example
└── requirements.txt
```
