# Requirements Checklist: FixQueue

## Presentation Tier (Client Side)
- [x] HTML pages built with Flask/Jinja templates, using a shared base layout: `templates/base.html`, which every page extends
- [x] Custom CSS styling with a consistent color scheme and typography: `static/css/style.css` (navy/amber theme, no framework)
- [x] JavaScript used in a meaningful way: `static/js/app.js` (client-side validation that blocks bad submissions, live safety banner, character counter, loading state, auto-filtering)
- [x] Usable on both a computer and a phone screen: responsive layouts at 860px and 640px breakpoints, plus a mobile menu

## Application Tier (Server Side)
- [x] Flask app with at least three routes, one accepting POST: `/`, `/request` (GET/POST), `/dashboard`, `/ticket/<id>` (GET/POST), `/alerts`, `/alerts/<id>/prep` (POST), `/export.csv`
- [x] Business logic in Python: `services/triage.py` (safety overrides, vendor load balancing, SLA deadlines, overdue detection, cost exposure)
- [x] Input validation and error handling: `validate_request()` / `validate_status_update()`, friendly 400/404/413/500 pages, API failures fall back gracefully

## Data Tier
- [x] Data saved and loaded between sessions with **SQLite**: `database.py`, `schema.sql` (create, read and update)

## Configuration and Security
- [x] All secrets loaded from environment variables: `config.py`
- [x] `.env` used locally, listed in `.gitignore`, never committed
- [x] `.env.example` with placeholder values
- [x] No calls to external services from JavaScript: all go through Flask (enforced by a CSP header)

## Integration
- [x] AI API (gpt-5.4-nano) for a clear business purpose: classifying maintenance requests
- [x] Third-party non-AI API: Open-Meteo weather forecast for freeze alerts
- [x] File export: CSV download of all tickets

## GitHub Repository and Documentation
- [x] New repository created for this project
- [x] Repository is public / instructor added as collaborator
- [x] README.md explains what the app does, how to install and run it, and the environment variables

## Bonus
- [x] Database (+5): SQLite with create (`create_ticket`), read (`list_tickets`, `get_ticket`) and update (`update_ticket_status`)
- [x] Third-party API other than AI (+5): Open-Meteo weather API
