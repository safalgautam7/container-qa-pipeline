"""
Cross-checks QA violations against the ground-truth anomaly log to report recall per anomaly type.
"""
import csv
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "shipments.db"
GROUND_TRUTH_PATH = ROOT / "data" / "raw" / "injected_anomalies_log.csv"

# Map injected anomaly_type -> the check_name(s) expected to catch it
EXPECTED_CATCH = {
    "null_critical_field": {"null_critical_field"},
    "bad_port_code": {"unresolvable_port_code"},
    "time_travel": {"arrival_before_departure"},
    "transit_outlier": {"transit_time_outlier"},
    "malformed_date": {"malformed_date_format"},
    "duplicate_row": {"duplicate_shipment_id"},
}


def load_ground_truth():
    with open(GROUND_TRUTH_PATH) as f:
        return list(csv.DictReader(f))


def load_flagged_shipment_ids_by_check(conn):
    cur = conn.cursor()
    rows = cur.execute("SELECT check_name, shipment_id FROM qa_violations").fetchall()
    flagged = defaultdict(set)
    for check_name, shipment_id in rows:
        flagged[check_name].add(shipment_id)
    return flagged


def main():
    ground_truth = load_ground_truth()
    conn = sqlite3.connect(DB_PATH)
    flagged = load_flagged_shipment_ids_by_check(conn)
    conn.close()

    by_type = defaultdict(list)
    for row in ground_truth:
        by_type[row["anomaly_type"]].append(row["shipment_id"])

    print(f"{'anomaly_type':<22}{'injected':>10}{'caught':>10}{'recall':>10}")
    print("-" * 52)
    total_injected, total_caught = 0, 0
    for anomaly_type, shipment_ids in sorted(by_type.items()):
        expected_checks = EXPECTED_CATCH.get(anomaly_type, set())
        caught_ids = set()
        for check in expected_checks:
            caught_ids |= flagged.get(check, set())
        caught = sum(1 for sid in shipment_ids if sid in caught_ids)
        recall = caught / len(shipment_ids) if shipment_ids else 0.0
        print(f"{anomaly_type:<22}{len(shipment_ids):>10}{caught:>10}{recall:>10.1%}")
        total_injected += len(shipment_ids)
        total_caught += caught

    print("-" * 52)
    overall = total_caught / total_injected if total_injected else 0
    print(f"{'OVERALL':<22}{total_injected:>10}{total_caught:>10}{overall:>10.1%}")

    if overall < 0.90:
        print("\nWARNING: overall recall below 90% -- review check logic before trusting this pipeline.")
    else:
        print("\nRecall above 90% threshold -- checks are catching the anomaly types they target.")


if __name__ == "__main__":
    main()
