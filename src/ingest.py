"""
Loads lookup tables and raw shipment CSV batches into a SQLite database.
"""
import csv
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "shipments.db"
RAW_DIR = ROOT / "data" / "raw"
LOOKUP_DIR = ROOT / "data" / "lookup"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

KNOWN_COLUMNS = {
    "shipment_id", "container_id", "carrier", "vessel_name", "origin_port",
    "destination_port", "departure_date", "eta", "actual_arrival", "status",
    "source_batch", "ingested_at",
}


def init_db(conn: sqlite3.Connection):
    with open(SCHEMA_PATH) as f:
        conn.executescript(f.read())
    conn.commit()


def load_lookup_tables(conn: sqlite3.Connection):
    with open(LOOKUP_DIR / "ports.csv") as f:
        rows = list(csv.DictReader(f))
        conn.executemany(
            "INSERT INTO ports (port_code, port_name, country) VALUES (?, ?, ?)",
            [(r["port_code"], r["port_name"], r["country"]) for r in rows],
        )
    with open(LOOKUP_DIR / "carriers.csv") as f:
        rows = list(csv.DictReader(f))
        conn.executemany(
            "INSERT INTO carriers (carrier_code, carrier_name) VALUES (?, ?)",
            [(r["carrier_code"], r["carrier_name"]) for r in rows],
        )
    conn.commit()
    print(f"loaded {len(rows)} carriers and ports lookup tables")


def load_shipment_batches(conn: sqlite3.Connection):
    batch_files = sorted(RAW_DIR.glob("batch_*.csv"))
    total_rows = 0
    for path in batch_files:
        with open(path) as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames
            drift_cols = [c for c in fieldnames if c not in KNOWN_COLUMNS]
            if drift_cols:
                print(f"  [schema drift] {path.name} has unexpected column(s): {drift_cols}")

            rows_to_insert = []
            for r in reader:
                extra = {c: r[c] for c in drift_cols} if drift_cols else None
                rows_to_insert.append((
                    r.get("shipment_id"), r.get("container_id"), r.get("carrier"),
                    r.get("vessel_name"), r.get("origin_port"), r.get("destination_port"),
                    r.get("departure_date"), r.get("eta"), r.get("actual_arrival"),
                    r.get("status"), r.get("source_batch"), r.get("ingested_at"),
                    json.dumps(extra) if extra else None,
                ))
            conn.executemany(
                """INSERT INTO shipments_raw
                   (shipment_id, container_id, carrier, vessel_name, origin_port,
                    destination_port, departure_date, eta, actual_arrival, status,
                    source_batch, ingested_at, extra_columns)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                rows_to_insert,
            )
            total_rows += len(rows_to_insert)
            print(f"  ingested {len(rows_to_insert)} rows from {path.name}")
    conn.commit()
    print(f"\ntotal ingested: {total_rows} rows across {len(batch_files)} batches")


def main():
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)
    load_lookup_tables(conn)
    load_shipment_batches(conn)
    conn.close()
    print(f"\ndatabase ready at {DB_PATH}")


if __name__ == "__main__":
    main()
