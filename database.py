"""
database.py — DATA TIER.

Every SQL statement in the app lives in this file, so routes never touch SQL
directly. All queries use "?" placeholders (parameterized queries), which means
user input is never pasted into SQL text — that blocks SQL injection.

CRUD coverage (for the +5 database bonus):
  Create -> create_ticket(), add_event(), seed data
  Read   -> list_tickets(), get_ticket(), dashboard_stats(), list_properties()
  Update -> update_ticket_status()
"""
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app, g

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
TIME_FMT = "%Y-%m-%d %H:%M:%S"


def now_str() -> str:
    return datetime.now().strftime(TIME_FMT)


# ---------------------------------------------------------------------------
# Connection handling: one connection per request, closed automatically.
# ---------------------------------------------------------------------------
def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE_PATH"])
        g.db.row_factory = sqlite3.Row          # rows behave like dicts: row["unit"]
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    """Create tables if needed and load demo data on first run."""
    db = get_db()
    db.executescript(SCHEMA_PATH.read_text())
    if db.execute("SELECT COUNT(*) FROM properties").fetchone()[0] == 0:
        _seed(db)
    db.commit()


def _seed(db: sqlite3.Connection) -> None:
    properties = [
        # name, address, lat, lon, total_units, exposed_pipe_units
        ("Southside Lofts", "1420 10th Ave S, Birmingham, AL", 33.4983, -86.7967, 48, 6),
        ("Homewood Commons", "2810 18th St S, Homewood, AL", 33.4718, -86.8008, 32, 14),
        ("Riverchase Flats", "1900 Riverchase Dr, Hoover, AL", 33.3790, -86.8040, 60, 9),
    ]
    db.executemany(
        "INSERT INTO properties (name, address, latitude, longitude, total_units, exposed_pipe_units)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        properties,
    )

    vendors = [
        ("Magic City Plumbing", "plumbing", "(205) 555-0141", "dispatch@magiccityplumbing.test", 1),
        ("Vulcan Rooter & Drain", "plumbing", "(205) 555-0177", "jobs@vulcanrooter.test", 2),
        ("Red Mountain Electric", "electrical", "(205) 555-0122", "service@redmtnelectric.test", 1),
        ("Comfort Air HVAC", "hvac", "(205) 555-0190", "calls@comfortair.test", 1),
        ("Southern Heat & Air", "hvac", "(205) 555-0155", "office@southernheat.test", 2),
        ("Appliance Pros AL", "appliance", "(205) 555-0133", "repairs@appliancepros.test", 1),
        ("Lock & Key Birmingham", "locks_doors", "(205) 555-0109", "help@lockkeybham.test", 1),
        ("Bugs Out Pest Control", "pest", "(205) 555-0161", "service@bugsout.test", 1),
        ("CPM In-House Maintenance", "general", "(205) 555-0100", "maintenance@cpm.test", 1),
    ]
    db.executemany(
        "INSERT INTO vendors (name, trade, phone, email, rank) VALUES (?, ?, ?, ?, ?)", vendors
    )

    # A few historical tickets so the dashboard isn't empty on first launch.
    base = datetime.now()
    samples = [
        (1, "3B", "Jordan Ellis", "jordan@example.com", "205-555-0101",
         "Kitchen sink drains really slowly and smells a little.", "plumbing", "routine",
         "Slow kitchen drain with odor", 90, 250, 1, "Assigned", -30),
        (2, "11", "Priya Shah", "priya@example.com", "205-555-0102",
         "AC is blowing warm air, thermostat set to 70 but it's 81 inside.", "hvac", "urgent",
         "AC blowing warm air, unit at 81°F", 150, 600, 4, "In Progress", -20),
        (3, "204", "Marcus Lee", "marcus@example.com", "205-555-0103",
         "Water leaking from the ceiling in the bathroom, dripping fast.", "plumbing", "emergency",
         "Active ceiling leak in bathroom", 300, 1500, 1, "Completed", -50),
        (1, "5A", "Tess Morgan", "tess@example.com", "205-555-0104",
         "Front door deadbolt is really hard to turn.", "locks_doors", "routine",
         "Stiff front door deadbolt", 75, 200, 7, "New", -2),
    ]
    for (pid, unit, name, email, phone, desc, trade, urgency, summary, lo, hi,
         vendor_id, status, hours_ago) in samples:
        created = base + timedelta(hours=hours_ago)
        sla = {"emergency": 4, "urgent": 24, "routine": 72}[urgency]
        completed = (created + timedelta(hours=3)).strftime(TIME_FMT) if status == "Completed" else None
        cur = db.execute(
            """INSERT INTO tickets (property_id, unit, tenant_name, tenant_email, tenant_phone,
                   description, permission_to_enter, trade, urgency, summary, est_cost_low,
                   est_cost_high, tenant_tip, triage_source, vendor_id, status, actual_cost,
                   created_at, due_at, completed_at)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, NULL, 'ai', ?, ?, ?, ?, ?, ?)""",
            (pid, unit, name, email, phone, desc, trade, urgency, summary, lo, hi, vendor_id,
             status, 840.0 if status == "Completed" else None,
             created.strftime(TIME_FMT), (created + timedelta(hours=sla)).strftime(TIME_FMT),
             completed),
        )
        db.execute(
            "INSERT INTO ticket_events (ticket_id, created_at, event) VALUES (?, ?, ?)",
            (cur.lastrowid, created.strftime(TIME_FMT), "Ticket created (demo data)"),
        )


# ---------------------------------------------------------------------------
# Properties & vendors
# ---------------------------------------------------------------------------
def list_properties():
    return get_db().execute("SELECT * FROM properties ORDER BY name").fetchall()


def get_property(property_id: int):
    return get_db().execute("SELECT * FROM properties WHERE id = ?", (property_id,)).fetchone()


def vendors_for_trade(trade: str):
    """Active vendors for a trade with their current open-ticket workload."""
    return get_db().execute(
        """SELECT v.*,
                  (SELECT COUNT(*) FROM tickets t
                    WHERE t.vendor_id = v.id AND t.status != 'Completed') AS open_jobs
             FROM vendors v
            WHERE v.trade = ? AND v.active = 1
            ORDER BY v.rank""",
        (trade,),
    ).fetchall()


# ---------------------------------------------------------------------------
# Tickets
# ---------------------------------------------------------------------------
def create_ticket(data: dict) -> int:
    db = get_db()
    cur = db.execute(
        """INSERT INTO tickets (property_id, unit, tenant_name, tenant_email, tenant_phone,
               description, permission_to_enter, trade, urgency, summary, est_cost_low,
               est_cost_high, tenant_tip, triage_source, safety_override, vendor_id, status,
               created_at, due_at)
           VALUES (:property_id, :unit, :tenant_name, :tenant_email, :tenant_phone,
               :description, :permission_to_enter, :trade, :urgency, :summary, :est_cost_low,
               :est_cost_high, :tenant_tip, :triage_source, :safety_override, :vendor_id,
               :status, :created_at, :due_at)""",
        data,
    )
    ticket_id = cur.lastrowid
    add_event(ticket_id, f"Ticket created — triaged as {data['urgency'].upper()} "
                         f"{data['trade']} by {data['triage_source'].upper()}", commit=False)
    db.commit()
    return ticket_id


def get_ticket(ticket_id: int):
    return get_db().execute(
        """SELECT t.*, p.name AS property_name, p.address AS property_address,
                  v.name AS vendor_name, v.phone AS vendor_phone, v.email AS vendor_email
             FROM tickets t
             JOIN properties p ON p.id = t.property_id
        LEFT JOIN vendors v ON v.id = t.vendor_id
            WHERE t.id = ?""",
        (ticket_id,),
    ).fetchone()


def list_tickets(status=None, urgency=None, property_id=None):
    """Read tickets with optional filters. Filters are added as parameters, never string-pasted."""
    sql = """SELECT t.*, p.name AS property_name, v.name AS vendor_name
               FROM tickets t
               JOIN properties p ON p.id = t.property_id
          LEFT JOIN vendors v ON v.id = t.vendor_id
              WHERE 1 = 1"""
    params = []
    if status == "open":
        sql += " AND t.status != 'Completed'"
    elif status:
        sql += " AND t.status = ?"
        params.append(status)
    if urgency:
        sql += " AND t.urgency = ?"
        params.append(urgency)
    if property_id:
        sql += " AND t.property_id = ?"
        params.append(property_id)
    sql += """ ORDER BY CASE t.status WHEN 'Completed' THEN 1 ELSE 0 END,
                        CASE t.urgency WHEN 'emergency' THEN 0 WHEN 'urgent' THEN 1 ELSE 2 END,
                        t.due_at"""
    return get_db().execute(sql, params).fetchall()


def update_ticket_status(ticket_id: int, status: str, note: str, actual_cost):
    db = get_db()
    completed_at = now_str() if status == "Completed" else None
    db.execute(
        """UPDATE tickets
              SET status = ?,
                  actual_cost = COALESCE(?, actual_cost),
                  completed_at = ?
            WHERE id = ?""",
        (status, actual_cost, completed_at, ticket_id),
    )
    event = f"Status changed to {status}"
    if actual_cost is not None:
        event += f" · actual cost ${actual_cost:,.2f}"
    if note:
        event += f" — {note}"
    add_event(ticket_id, event, commit=False)
    db.commit()


def add_event(ticket_id: int, event: str, commit: bool = True) -> None:
    db = get_db()
    db.execute(
        "INSERT INTO ticket_events (ticket_id, created_at, event) VALUES (?, ?, ?)",
        (ticket_id, now_str(), event),
    )
    if commit:
        db.commit()


def ticket_events(ticket_id: int):
    return get_db().execute(
        "SELECT * FROM ticket_events WHERE ticket_id = ? ORDER BY created_at DESC, id DESC",
        (ticket_id,),
    ).fetchall()


def dashboard_stats():
    db = get_db()
    now = now_str()
    row = db.execute(
        """SELECT
             SUM(CASE WHEN status != 'Completed' THEN 1 ELSE 0 END)                         AS open_count,
             SUM(CASE WHEN status != 'Completed' AND urgency = 'emergency' THEN 1 ELSE 0 END) AS emergencies,
             SUM(CASE WHEN status != 'Completed' AND due_at < ? THEN 1 ELSE 0 END)          AS overdue,
             SUM(CASE WHEN status != 'Completed' THEN est_cost_high ELSE 0 END)             AS exposure
           FROM tickets""",
        (now,),
    ).fetchone()
    return {
        "open_count": row["open_count"] or 0,
        "emergencies": row["emergencies"] or 0,
        "overdue": row["overdue"] or 0,
        "exposure": row["exposure"] or 0,
    }
