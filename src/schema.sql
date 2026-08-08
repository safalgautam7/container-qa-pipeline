-- schema.sql
-- Normalized SQLite schema for the shipment QA pipeline.
-- shipments_raw holds every ingested row (including anomalous ones) so QA
-- checks can query against it directly. Nothing is dropped at ingest time --
-- QA is a separate, auditable step, not a filter applied silently on load.

DROP TABLE IF EXISTS shipments_raw;
DROP TABLE IF EXISTS ports;
DROP TABLE IF EXISTS carriers;
DROP TABLE IF EXISTS qa_check_runs;
DROP TABLE IF EXISTS qa_violations;

CREATE TABLE ports (
    port_code   TEXT PRIMARY KEY,
    port_name   TEXT NOT NULL,
    country     TEXT NOT NULL
);

CREATE TABLE carriers (
    carrier_code TEXT PRIMARY KEY,
    carrier_name TEXT NOT NULL
);

-- Intentionally NOT enforcing FK constraints or NOT NULL here beyond the PK --
-- the whole point is that raw ingested data is messy. Constraints belong in
-- the QA layer, not silently rejecting rows the business team needs to see.
CREATE TABLE shipments_raw (
    row_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    shipment_id     TEXT,
    container_id    TEXT,
    carrier         TEXT,
    vessel_name     TEXT,
    origin_port     TEXT,
    destination_port TEXT,
    departure_date  TEXT,
    eta             TEXT,
    actual_arrival  TEXT,
    status          TEXT,
    source_batch    TEXT,
    ingested_at     TEXT,
    extra_columns   TEXT  -- JSON blob for any columns not in the known schema (schema drift capture)
);

-- One row per pipeline run, so anomaly rates can be tracked over time.
CREATE TABLE qa_check_runs (
    run_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at          TEXT NOT NULL,
    batch_processed TEXT NOT NULL,
    total_rows      INTEGER NOT NULL,
    total_violations INTEGER NOT NULL
);

-- Every individual flagged row, tagged with which check caught it.
CREATE TABLE qa_violations (
    violation_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          INTEGER NOT NULL REFERENCES qa_check_runs(run_id),
    check_name      TEXT NOT NULL,
    shipment_id     TEXT,
    row_id          INTEGER,
    detail          TEXT,
    severity        TEXT NOT NULL DEFAULT 'medium'
);

CREATE INDEX idx_shipments_shipment_id ON shipments_raw(shipment_id);
CREATE INDEX idx_shipments_batch ON shipments_raw(source_batch);
CREATE INDEX idx_violations_run ON qa_violations(run_id);
CREATE INDEX idx_violations_check ON qa_violations(check_name);
