"""
Unit tests for the QA checks, run against a small in-memory SQLite database seeded with hand-crafted rows.
"""
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from qa_checks import run_all_checks  # noqa: E402

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "src" / "schema.sql"


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    with open(SCHEMA_PATH) as f:
        c.executescript(f.read())
    c.execute("INSERT INTO ports VALUES ('USLAX', 'Los Angeles', 'US')")
    c.execute("INSERT INTO ports VALUES ('NLRTM', 'Rotterdam', 'NL')")
    c.execute("INSERT INTO carriers VALUES ('MAEU', 'Maersk')")
    yield c
    c.close()


def insert_row(conn, **kwargs):
    defaults = dict(
        shipment_id="SHP0000001", container_id="ABCD1234567", carrier="MAEU",
        vessel_name="Maersk Voyager", origin_port="USLAX", destination_port="NLRTM",
        departure_date="2026-01-01", eta="2026-01-20", actual_arrival="2026-01-21",
        status="delivered", source_batch="test", ingested_at="2026-01-01T00:00:00",
        extra_columns=None,
    )
    defaults.update(kwargs)
    conn.execute(
        """INSERT INTO shipments_raw
           (shipment_id, container_id, carrier, vessel_name, origin_port, destination_port,
            departure_date, eta, actual_arrival, status, source_batch, ingested_at, extra_columns)
           VALUES (:shipment_id, :container_id, :carrier, :vessel_name, :origin_port,
                   :destination_port, :departure_date, :eta, :actual_arrival, :status,
                   :source_batch, :ingested_at, :extra_columns)""",
        defaults,
    )
    conn.commit()


def violation_shipment_ids(conn, check_name):
    rows = conn.execute(
        "SELECT shipment_id FROM qa_violations WHERE check_name = ?", (check_name,)
    ).fetchall()
    return {r[0] for r in rows}


def test_clean_row_produces_no_violations(conn):
    insert_row(conn, shipment_id="SHP_CLEAN")
    run_all_checks(conn)
    assert conn.execute("SELECT COUNT(*) FROM qa_violations").fetchone()[0] == 0


def test_null_critical_field_caught(conn):
    insert_row(conn, shipment_id="SHP_NULL", carrier="")
    run_all_checks(conn)
    assert "SHP_NULL" in violation_shipment_ids(conn, "null_critical_field")


def test_duplicate_shipment_id_caught(conn):
    insert_row(conn, shipment_id="SHP_DUPE")
    insert_row(conn, shipment_id="SHP_DUPE")
    run_all_checks(conn)
    assert "SHP_DUPE" in violation_shipment_ids(conn, "duplicate_shipment_id")


def test_unresolvable_port_code_caught(conn):
    insert_row(conn, shipment_id="SHP_BADPORT", destination_port="ZZUNK")
    run_all_checks(conn)
    assert "SHP_BADPORT" in violation_shipment_ids(conn, "unresolvable_port_code")


def test_arrival_before_departure_caught(conn):
    insert_row(conn, shipment_id="SHP_TIMETRAVEL",
               departure_date="2026-02-01", actual_arrival="2026-01-01")
    run_all_checks(conn)
    assert "SHP_TIMETRAVEL" in violation_shipment_ids(conn, "arrival_before_departure")


def test_transit_time_outlier_caught(conn):
    insert_row(conn, shipment_id="SHP_SLOW",
               departure_date="2026-01-01", actual_arrival="2026-06-01")
    run_all_checks(conn)
    assert "SHP_SLOW" in violation_shipment_ids(conn, "transit_time_outlier")


def test_malformed_date_caught(conn):
    insert_row(conn, shipment_id="SHP_BADDATE", departure_date="01/15/2026")
    run_all_checks(conn)
    assert "SHP_BADDATE" in violation_shipment_ids(conn, "malformed_date_format")


def test_schema_drift_caught(conn):
    insert_row(conn, shipment_id="SHP_DRIFT", extra_columns='{"temp_sensor_c": 4.2}')
    run_all_checks(conn)
    assert "SHP_DRIFT" in violation_shipment_ids(conn, "schema_drift_extra_columns")


def test_run_is_logged_in_qa_check_runs(conn):
    insert_row(conn, shipment_id="SHP_ANY")
    run_id, _ = run_all_checks(conn)
    row = conn.execute(
        "SELECT total_rows, total_violations FROM qa_check_runs WHERE run_id = ?", (run_id,)
    ).fetchone()
    assert row[0] == 1
