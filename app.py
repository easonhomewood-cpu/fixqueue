"""
app.py — APPLICATION TIER entry point (Flask routes).

Routes are kept thin: they read input, call the business logic in services/,
call the data tier in database.py, and render a template. That separation is
the n-tier architecture:

    Browser (templates + CSS + JS)  ->  Flask routes (this file)  ->  services/ (logic + APIs)
                                                                 ->  database.py (SQLite)
"""
import csv
import io
import logging
import secrets
from datetime import datetime

from flask import (Flask, Response, abort, flash, redirect, render_template, request,
                   session, url_for)

import database as db
from config import Config, validate_config
from services import triage
from services.ai_classifier import classify_with_ai
from services.weather import get_freeze_forecast, tenant_freeze_notice

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)
    validate_config(config_class)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024   # reject oversized form posts
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    app.teardown_appcontext(db.close_db)
    with app.app_context():
        db.init_db()

    register_security(app)
    register_routes(app)
    register_template_helpers(app)
    register_error_handlers(app)
    return app


# ---------------------------------------------------------------------------
# Security: CSRF tokens + safe response headers
# ---------------------------------------------------------------------------
def register_security(app: Flask) -> None:
    def csrf_token() -> str:
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(16)
        return session["csrf_token"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf():
        # Every POST must echo back the random token we put in the form.
        # A malicious site can't read that token, so it can't forge submissions.
        if request.method == "POST":
            sent = request.form.get("csrf_token", "")
            if not sent or not secrets.compare_digest(sent, session.get("csrf_token", "")):
                abort(400, description="Your session expired. Please refresh the page and try again.")

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        # Browser may only load scripts/styles from our own server — no outside calls from JS.
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'"
        )
        return resp


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
def register_routes(app: Flask) -> None:

    @app.route("/")
    def home():
        return render_template("home.html", stats=db.dashboard_stats())

    # ---- Tenant: submit a request (GET shows form, POST processes it) ------
    @app.route("/request", methods=["GET", "POST"])
    def submit_request():
        properties = db.list_properties()
        if request.method == "GET":
            return render_template("request_form.html", properties=properties, form={}, errors={})

        # 1. Server-side validation (never trust the browser)
        clean, errors = triage.validate_request(request.form, {p["id"] for p in properties})
        if errors:
            flash("Please fix the highlighted fields.", "error")
            return render_template("request_form.html", properties=properties,
                                   form=request.form, errors=errors), 400

        # 2. Integration: AI classification (falls back to rules on any failure)
        result = classify_with_ai(
            clean["description"],
            api_key=app.config["OPENAI_API_KEY"],
            model=app.config["OPENAI_MODEL"],
            base_url=app.config["OPENAI_BASE_URL"],
            timeout=app.config["AI_TIMEOUT_SECONDS"],
        )

        # 3. Business rules: safety override, vendor assignment, SLA deadline
        result = triage.apply_safety_rules(clean["description"], result)
        vendor = triage.pick_vendor(db.vendors_for_trade(result["trade"]))
        created = datetime.now()
        due = triage.compute_due_at(created, result["urgency"])

        # 4. Data tier: save the ticket
        ticket_id = db.create_ticket({
            **clean,
            "trade": result["trade"],
            "urgency": result["urgency"],
            "summary": result["summary"],
            "est_cost_low": result["est_cost_low"],
            "est_cost_high": result["est_cost_high"],
            "tenant_tip": result.get("tenant_tip"),
            "triage_source": result["triage_source"],
            "safety_override": result.get("safety_override", 0),
            "vendor_id": vendor["id"] if vendor else None,
            "status": "Assigned" if vendor else "New",
            "created_at": created.strftime(db.TIME_FMT),
            "due_at": due.strftime(db.TIME_FMT),
        })
        if result.get("safety_override"):
            db.add_event(ticket_id, f"Safety rule escalated to EMERGENCY: {result['safety_reason']}")

        session["last_ticket"] = ticket_id   # only the submitter can view the confirmation
        return redirect(url_for("request_submitted", ticket_id=ticket_id))

    @app.route("/request/<int:ticket_id>/submitted")
    def request_submitted(ticket_id):
        if session.get("last_ticket") != ticket_id:
            abort(404)
        ticket = db.get_ticket(ticket_id) or abort(404)
        return render_template("request_submitted.html", t=ticket)

    # ---- Manager dashboard --------------------------------------------------
    @app.route("/dashboard")
    def dashboard():
        status = request.args.get("status", "open")
        urgency = request.args.get("urgency", "")
        property_id = request.args.get("property_id", type=int)
        if status not in triage.STATUSES + ["open", ""]:
            status = "open"
        if urgency not in triage.URGENCIES + [""]:
            urgency = ""
        tickets = db.list_tickets(status or None, urgency or None, property_id)
        return render_template(
            "dashboard.html", tickets=tickets, stats=db.dashboard_stats(),
            properties=db.list_properties(),
            filters={"status": status, "urgency": urgency, "property_id": property_id},
        )

    # ---- Ticket detail + status update (UPDATE in CRUD) ---------------------
    @app.route("/ticket/<int:ticket_id>", methods=["GET", "POST"])
    def ticket_detail(ticket_id):
        ticket = db.get_ticket(ticket_id) or abort(404)
        if request.method == "POST":
            data, errors = triage.validate_status_update(request.form)
            if errors:
                for e in errors:
                    flash(e, "error")
            else:
                db.update_ticket_status(ticket_id, data["status"], data["note"], data["actual_cost"])
                flash(f"Ticket MR-{1000 + ticket_id} updated to {data['status']}.", "success")
                return redirect(url_for("ticket_detail", ticket_id=ticket_id))
        return render_template("ticket.html", t=ticket, events=db.ticket_events(ticket_id),
                               statuses=triage.STATUSES)

    # ---- Freeze alerts (third-party weather API) ----------------------------
    @app.route("/alerts")
    def alerts():
        report = []
        for p in db.list_properties():
            fc = get_freeze_forecast(p["latitude"], p["longitude"],
                                     app.config["WEATHER_API_URL"], app.config["FREEZE_THRESHOLD_F"])
            notice = None
            if fc["ok"] and fc["freeze_days"]:
                first = fc["freeze_days"][0]
                notice = tenant_freeze_notice(p["name"], first["label"], fc["coldest"])
            report.append({"property": p, "forecast": fc, "notice": notice})
        return render_template("alerts.html", report=report,
                               threshold=app.config["FREEZE_THRESHOLD_F"])

    @app.route("/alerts/<int:property_id>/prep", methods=["POST"])
    def create_freeze_prep(property_id):
        """Turn a freeze alert into a preventive work order for the in-house team."""
        p = db.get_property(property_id) or abort(404)
        created = datetime.now()
        vendor = triage.pick_vendor(db.vendors_for_trade("general"))
        ticket_id = db.create_ticket({
            "property_id": p["id"], "unit": "ALL",
            "tenant_name": "Property Manager", "tenant_email": "manager@cpm.test",
            "tenant_phone": "205-555-0100",
            "description": f"Freeze prep: insulate exposed pipes and hose bibs in "
                           f"{p['exposed_pipe_units']} units with exterior plumbing.",
            "permission_to_enter": 1, "trade": "general", "urgency": "urgent",
            "summary": f"Freeze prep — {p['exposed_pipe_units']} exposed-pipe units",
            "est_cost_low": 25 * p["exposed_pipe_units"], "est_cost_high": 60 * p["exposed_pipe_units"],
            "tenant_tip": None, "triage_source": "rules", "safety_override": 0,
            "vendor_id": vendor["id"] if vendor else None,
            "status": "Assigned" if vendor else "New",
            "created_at": created.strftime(db.TIME_FMT),
            "due_at": triage.compute_due_at(created, "urgent").strftime(db.TIME_FMT),
        })
        flash(f"Preventive work order MR-{1000 + ticket_id} created for {p['name']}.", "success")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))

    # ---- File export integration --------------------------------------------
    @app.route("/export.csv")
    def export_csv():
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Ticket", "Property", "Unit", "Trade", "Urgency", "Status", "Summary",
                         "Vendor", "Est Low", "Est High", "Actual Cost", "Created", "Due", "Completed"])
        for t in db.list_tickets():
            writer.writerow([f"MR-{1000 + t['id']}", t["property_name"], t["unit"],
                             triage.TRADE_LABELS.get(t["trade"], t["trade"]), t["urgency"], t["status"],
                             t["summary"], t["vendor_name"] or "", t["est_cost_low"], t["est_cost_high"],
                             t["actual_cost"] or "", t["created_at"], t["due_at"], t["completed_at"] or ""])
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=fixqueue_tickets.csv"})


# ---------------------------------------------------------------------------
# Template helpers & error pages
# ---------------------------------------------------------------------------
def register_template_helpers(app: Flask) -> None:
    @app.template_filter("ticket_no")
    def ticket_no(ticket_id):
        return f"MR-{1000 + int(ticket_id)}"

    @app.template_filter("trade_label")
    def trade_label(trade):
        return triage.TRADE_LABELS.get(trade, trade.title())

    @app.template_filter("nice_time")
    def nice_time(value):
        if not value:
            return ""
        return datetime.strptime(value, db.TIME_FMT).strftime("%b %d, %I:%M %p")

    app.jinja_env.globals.update(sla_status=triage.sla_status, hours_label=triage.hours_label,
                                 urgencies=triage.URGENCIES, all_statuses=triage.STATUSES)


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(400)
    def bad_request(err):
        return render_template("error.html", code=400, title="Something didn't look right",
                               message=getattr(err, "description", "Bad request.")), 400

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("error.html", code=404, title="Page not found",
                               message="We couldn't find that page or ticket."), 404

    @app.errorhandler(413)
    def too_large(_err):
        return render_template("error.html", code=413, title="That was too much",
                               message="The form you sent was too large."), 413

    @app.errorhandler(500)
    def server_error(_err):
        return render_template("error.html", code=500, title="Something went wrong",
                               message="Our team has been notified. Please try again."), 500


# `flask run` finds create_app() automatically; `python app.py` works too.
if __name__ == "__main__":
    create_app().run(debug=False, port=5000)
