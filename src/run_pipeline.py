"""
Orchestrates the full ingest -> QA checks -> report pipeline, failing with non-zero exit if the violation rate exceeds the threshold.
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ingest          # noqa: E402
import qa_checks       # noqa: E402
import report           # noqa: E402

ALERT_THRESHOLD = 0.35  # fail the run if more than 35% of rows have a violation


def main():
    print("== step 1/3: ingest ==")
    ingest.main()

    print("\n== step 2/3: run QA checks ==")
    conn = sqlite3.connect(ingest.DB_PATH)
    run_id, results = qa_checks.run_all_checks(conn)
    total_rows = conn.execute("SELECT total_rows FROM qa_check_runs WHERE run_id = ?", (run_id,)).fetchone()[0]
    total_violations = conn.execute("SELECT total_violations FROM qa_check_runs WHERE run_id = ?", (run_id,)).fetchone()[0]
    conn.close()

    print("\n== step 3/3: generate report ==")
    report.main()

    rate = total_violations / total_rows if total_rows else 0
    if rate > ALERT_THRESHOLD:
        print(f"\nALERT: violation rate {rate:.1%} exceeds threshold {ALERT_THRESHOLD:.0%}")
        sys.exit(1)

    print(f"\npipeline complete. violation rate {rate:.1%} within threshold.")


if __name__ == "__main__":
    main()
