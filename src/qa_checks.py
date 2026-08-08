"""
Runs SQL data-quality checks against shipments_raw and logs violations for tracking over time.
"""
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "shipments.db"

# Each check: (name, severity, sql) -- sql must return columns (shipment_id, row_id, detail)
CHECKS = [
    (
        "null_critical_field",
        "high",
        """
        SELECT shipment_id, row_id,
               'missing required field: ' ||
               CASE WHEN carrier IS NULL OR carrier = '' THEN 'carrier '
                    ELSE '' END ||
               CASE WHEN destination_port IS NULL OR destination_port = '' THEN 'destination_port '
                    ELSE '' END ||
               CASE WHEN departure_date IS NULL OR departure_date = '' THEN 'departure_date '
                    ELSE '' END AS detail
        FROM shipments_raw
        WHERE carrier IS NULL OR carrier = ''
           OR destination_port IS NULL OR destination_port = ''
           OR departure_date IS NULL OR departure_date = ''
        """,
    ),
    (
        "duplicate_shipment_id",
        "high",
        """
        SELECT shipment_id, MIN(row_id) AS row_id,
               'shipment_id appears ' || COUNT(*) || ' times' AS detail
        FROM shipments_raw
        WHERE shipment_id IS NOT NULL AND shipment_id != ''
        GROUP BY shipment_id
        HAVING COUNT(*) > 1
        """,
    ),
    (
        "unresolvable_port_code",
        "medium",
        """
        SELECT s.shipment_id, s.row_id,
               'origin_port or destination_port not found in ports lookup: ' ||
               COALESCE(s.origin_port, '') || ' -> ' || COALESCE(s.destination_port, '') AS detail
        FROM shipments_raw s
        LEFT JOIN ports po ON s.origin_port = po.port_code
        LEFT JOIN ports pd ON s.destination_port = pd.port_code
        WHERE (s.origin_port IS NOT NULL AND s.origin_port != '' AND po.port_code IS NULL)
           OR (s.destination_port IS NOT NULL AND s.destination_port != '' AND pd.port_code IS NULL)
        """,
    ),
    (
        "unresolvable_carrier",
        "medium",
        """
        SELECT s.shipment_id, s.row_id,
               'carrier code not found in carriers lookup: ' || s.carrier AS detail
        FROM shipments_raw s
        LEFT JOIN carriers c ON s.carrier = c.carrier_code
        WHERE s.carrier IS NOT NULL AND s.carrier != '' AND c.carrier_code IS NULL
        """,
    ),
    (
        "arrival_before_departure",
        "high",
        """
        SELECT shipment_id, row_id,
               'actual_arrival (' || actual_arrival || ') is before departure_date (' || departure_date || ')' AS detail
        FROM shipments_raw
        WHERE actual_arrival IS NOT NULL AND actual_arrival != ''
          AND departure_date IS NOT NULL AND departure_date != ''
          AND date(actual_arrival) < date(departure_date)
        """,
    ),
    (
        "transit_time_outlier",
        "medium",
        """
        SELECT shipment_id, row_id,
               'transit time is ' || CAST(julianday(actual_arrival) - julianday(departure_date) AS INTEGER) || ' days (>90)' AS detail
        FROM shipments_raw
        WHERE actual_arrival IS NOT NULL AND actual_arrival != ''
          AND departure_date IS NOT NULL AND departure_date != ''
          AND (julianday(actual_arrival) - julianday(departure_date)) > 90
        """,
    ),
    (
        "malformed_date_format",
        "medium",
        """
        SELECT shipment_id, row_id,
               'departure_date does not match expected YYYY-MM-DD format: ' || departure_date AS detail
        FROM shipments_raw
        WHERE departure_date IS NOT NULL AND departure_date != ''
          AND date(departure_date) IS NULL
        """,
    ),
    (
        "schema_drift_extra_columns",
        "low",
        """
        SELECT shipment_id, row_id,
               'row carries unexpected columns not in known schema: ' || extra_columns AS detail
        FROM shipments_raw
        WHERE extra_columns IS NOT NULL
        """,
    ),
]


def run_all_checks(conn: sqlite3.Connection, batch_label: str = "full_dataset"):
    cur = conn.cursor()
    run_at = datetime.now().isoformat(timespec="seconds")

    total_rows = cur.execute("SELECT COUNT(*) FROM shipments_raw").fetchone()[0]

    cur.execute(
        "INSERT INTO qa_check_runs (run_at, batch_processed, total_rows, total_violations) VALUES (?, ?, ?, 0)",
        (run_at, batch_label, total_rows),
    )
    run_id = cur.lastrowid

    results = {}
    total_violations = 0
    for name, severity, sql in CHECKS:
        rows = cur.execute(sql).fetchall()
        results[name] = rows
        for shipment_id, row_id, detail in rows:
            cur.execute(
                """INSERT INTO qa_violations (run_id, check_name, shipment_id, row_id, detail, severity)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (run_id, name, shipment_id, row_id, detail, severity),
            )
        total_violations += len(rows)
        print(f"  [{severity:>6}] {name:<28} -> {len(rows)} violation(s)")

    cur.execute(
        "UPDATE qa_check_runs SET total_violations = ? WHERE run_id = ?",
        (total_violations, run_id),
    )
    conn.commit()
    print(f"\nrun_id={run_id} | total_rows={total_rows} | total_violations={total_violations} "
          f"({total_violations/total_rows:.1%} of rows flagged by at least one check)")
    return run_id, results


if __name__ == "__main__":
    conn = sqlite3.connect(DB_PATH)
    run_all_checks(conn)
    conn.close()
