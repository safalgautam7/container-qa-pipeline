"""
Generates a synthetic container-shipment dataset with labeled anomalies for testing the QA pipeline.
"""
import argparse
import csv
import random
import uuid
from datetime import datetime, timedelta
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
LOOKUP_DIR = Path(__file__).resolve().parent.parent / "data" / "lookup"

CARRIERS = ["MAEU", "MSCU", "COSU", "ONEY", "HLCU", "EGLV"]
PORTS = [
    ("USLAX", "Los Angeles", "US"),
    ("USNYC", "New York", "US"),
    ("NLRTM", "Rotterdam", "NL"),
    ("SGSIN", "Singapore", "SG"),
    ("CNSHA", "Shanghai", "CN"),
    ("DEHAM", "Hamburg", "DE"),
    ("INNSA", "Nhava Sheva", "IN"),
    ("AEJEA", "Jebel Ali", "AE"),
    ("KRPUS", "Busan", "KR"),
    ("MYPKG", "Port Klang", "MY"),
]
VESSEL_PREFIXES = ["MSC", "Ever", "CMA CGM", "OOCL", "Cosco", "Maersk"]
STATUSES = ["in_transit", "delivered", "delayed", "at_port"]


def write_lookup_tables():
    LOOKUP_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOOKUP_DIR / "ports.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["port_code", "port_name", "country"])
        w.writerows(PORTS)

    with open(LOOKUP_DIR / "carriers.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["carrier_code", "carrier_name"])
        names = {
            "MAEU": "Maersk",
            "MSCU": "MSC",
            "COSU": "COSCO Shipping",
            "ONEY": "Ocean Network Express",
            "HLCU": "Hapag-Lloyd",
            "EGLV": "Evergreen",
        }
        for code, name in names.items():
            w.writerow([code, name])


def random_container_id():
    letters = "".join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ", k=4))
    digits = "".join(random.choices("0123456789", k=7))
    return f"{letters}{digits}"


def make_clean_row(shipment_id, batch_id, valid_port_codes):
    origin, dest = random.sample(valid_port_codes, 2)
    departure = datetime(2026, 1, 1) + timedelta(days=random.randint(0, 200))
    transit_days = random.randint(8, 35)
    eta = departure + timedelta(days=transit_days)
    delivered = random.random() < 0.75
    actual_arrival = eta + timedelta(days=random.randint(-2, 3)) if delivered else None
    return {
        "shipment_id": shipment_id,
        "container_id": random_container_id(),
        "carrier": random.choice(CARRIERS),
        "vessel_name": f"{random.choice(VESSEL_PREFIXES)} {random.choice(['Voyager','Horizon','Pioneer','Endeavor','Discovery','Atlas'])}",
        "origin_port": origin,
        "destination_port": dest,
        "departure_date": departure.strftime("%Y-%m-%d"),
        "eta": eta.strftime("%Y-%m-%d"),
        "actual_arrival": actual_arrival.strftime("%Y-%m-%d") if actual_arrival else "",
        "status": "delivered" if delivered else random.choice(["in_transit", "delayed", "at_port"]),
        "source_batch": batch_id,
        "ingested_at": datetime.now().isoformat(timespec="seconds"),
    }


def inject_anomaly(row, anomaly_type, valid_port_codes):
    """Mutates a clean row into a specific labeled anomaly and returns the row with a description."""
    if anomaly_type == "null_critical_field":
        field = random.choice(["carrier", "destination_port", "departure_date"])
        row[field] = ""
        return row, f"blanked required field '{field}'"

    if anomaly_type == "bad_port_code":
        field = random.choice(["origin_port", "destination_port"])
        row[field] = "ZZUNK"  # not in ports lookup
        return row, f"'{field}' set to unresolvable port code ZZUNK"

    if anomaly_type == "time_travel":
        # actual_arrival before departure_date
        dep = datetime.strptime(row["departure_date"], "%Y-%m-%d")
        row["actual_arrival"] = (dep - timedelta(days=random.randint(1, 10))).strftime("%Y-%m-%d")
        row["status"] = "delivered"
        return row, "actual_arrival precedes departure_date"

    if anomaly_type == "transit_outlier":
        dep = datetime.strptime(row["departure_date"], "%Y-%m-%d")
        row["actual_arrival"] = (dep + timedelta(days=random.randint(120, 300))).strftime("%Y-%m-%d")
        row["status"] = "delivered"
        return row, "transit time exceeds 120 days (likely bad timestamp)"

    if anomaly_type == "malformed_date":
        # simulate a source sending US-style date string instead of ISO
        try:
            d = datetime.strptime(row["departure_date"], "%Y-%m-%d")
            row["departure_date"] = d.strftime("%m/%d/%Y")
        except ValueError:
            pass
        return row, "departure_date sent in MM/DD/YYYY instead of ISO format"

    return row, "unknown"


def generate(batches: int, rows_per_batch: int, anomaly_rate: float = 0.08, seed: int = 42):
    random.seed(seed)
    write_lookup_tables()
    valid_port_codes = [p[0] for p in PORTS]
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    anomaly_log_path = RAW_DIR / "injected_anomalies_log.csv"
    anomaly_log_rows = []

    fieldnames = [
        "shipment_id", "container_id", "carrier", "vessel_name",
        "origin_port", "destination_port", "departure_date", "eta",
        "actual_arrival", "status", "source_batch", "ingested_at",
    ]

    shipment_counter = 1
    all_shipment_ids_this_run = []

    for batch_num in range(1, batches + 1):
        batch_id = f"batch_{batch_num:03d}"
        batch_rows = []
        extra_schema_drift = batch_num == batches  # last batch simulates a new source field

        for _ in range(rows_per_batch):
            sid = f"SHP{shipment_counter:07d}"
            shipment_counter += 1
            row = make_clean_row(sid, batch_id, valid_port_codes)

            if random.random() < anomaly_rate:
                anomaly_type = random.choice(
                    ["null_critical_field", "bad_port_code", "time_travel",
                     "transit_outlier", "malformed_date"]
                )
                row, description = inject_anomaly(row, anomaly_type, valid_port_codes)
                anomaly_log_rows.append({
                    "shipment_id": sid, "batch": batch_id,
                    "anomaly_type": anomaly_type, "description": description,
                })

            batch_rows.append(row)
            all_shipment_ids_this_run.append(sid)

        # inject a handful of duplicate shipment_ids within this batch
        n_dupes = max(1, int(rows_per_batch * 0.02))
        for _ in range(n_dupes):
            src = random.choice(batch_rows).copy()
            batch_rows.append(src)
            anomaly_log_rows.append({
                "shipment_id": src["shipment_id"], "batch": batch_id,
                "anomaly_type": "duplicate_row", "description": "duplicate shipment_id within batch",
            })

        out_fieldnames = list(fieldnames)
        if extra_schema_drift:
            out_fieldnames = fieldnames + ["temp_sensor_c"]
            for r in batch_rows:
                r["temp_sensor_c"] = round(random.uniform(-5, 25), 1)

        out_path = RAW_DIR / f"{batch_id}.csv"
        with open(out_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=out_fieldnames)
            w.writeheader()
            w.writerows(batch_rows)
        print(f"wrote {len(batch_rows)} rows -> {out_path.name} "
              f"(schema_drift={'yes' if extra_schema_drift else 'no'})")

    with open(anomaly_log_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["shipment_id", "batch", "anomaly_type", "description"])
        w.writeheader()
        w.writerows(anomaly_log_rows)
    print(f"\nInjected {len(anomaly_log_rows)} labeled anomalies -> {anomaly_log_path.name}")
    print("(this file is ground truth used only for validating the QA checks; "
          "the pipeline itself never reads it)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--batches", type=int, default=6)
    parser.add_argument("--rows-per-batch", type=int, default=500)
    parser.add_argument("--anomaly-rate", type=float, default=0.08)
    args = parser.parse_args()
    generate(args.batches, args.rows_per_batch, args.anomaly_rate)
