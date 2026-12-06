-- FixQueue database schema (SQLite)
-- Run automatically by database.init_db() the first time the app starts.

CREATE TABLE IF NOT EXISTS properties (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT    NOT NULL,
    address             TEXT    NOT NULL,
    latitude            REAL    NOT NULL,
    longitude           REAL    NOT NULL,
    total_units         INTEGER NOT NULL,
    exposed_pipe_units  INTEGER NOT NULL DEFAULT 0   -- units with exterior / crawlspace plumbing
);

CREATE TABLE IF NOT EXISTS vendors (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    trade       TEXT    NOT NULL,      -- plumbing, electrical, hvac, appliance, ...
    phone       TEXT    NOT NULL,
    email       TEXT    NOT NULL,
    rank        INTEGER NOT NULL DEFAULT 1,   -- 1 = preferred vendor
    active      INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS tickets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    property_id         INTEGER NOT NULL REFERENCES properties(id),
    unit                TEXT    NOT NULL,
    tenant_name         TEXT    NOT NULL,
    tenant_email        TEXT    NOT NULL,
    tenant_phone        TEXT    NOT NULL,
    description         TEXT    NOT NULL,
    permission_to_enter INTEGER NOT NULL DEFAULT 0,

    -- triage results
    trade               TEXT    NOT NULL,
    urgency             TEXT    NOT NULL,      -- emergency | urgent | routine
    summary             TEXT    NOT NULL,
    est_cost_low        INTEGER NOT NULL,
    est_cost_high       INTEGER NOT NULL,
    tenant_tip          TEXT,
    triage_source       TEXT    NOT NULL,      -- 'ai' or 'rules'
    safety_override     INTEGER NOT NULL DEFAULT 0,

    -- workflow
    vendor_id           INTEGER REFERENCES vendors(id),
    status              TEXT    NOT NULL DEFAULT 'New',
    actual_cost         REAL,
    created_at          TEXT    NOT NULL,
    due_at              TEXT    NOT NULL,
    completed_at        TEXT
);

-- Audit trail: every status change / note is a row here.
CREATE TABLE IF NOT EXISTS ticket_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id   INTEGER NOT NULL REFERENCES tickets(id),
    created_at  TEXT    NOT NULL,
    event       TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tickets_status  ON tickets(status);
CREATE INDEX IF NOT EXISTS idx_tickets_urgency ON tickets(urgency);
