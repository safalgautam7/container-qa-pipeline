"""
Generates a single-file HTML report from the latest QA check run and its violations.
"""
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "shipments.db"
REPORTS_DIR = ROOT / "reports"

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Shipment Data QA Report</title>
<style>
  body {{ font-family: -apple-system, Helvetica, Arial, sans-serif; max-width: 900px; margin: 40px auto; color: #1a1a1a; }}
  h1 {{ font-size: 22px; }}
  h2 {{ font-size: 16px; margin-top: 32px; border-bottom: 1px solid #ddd; padding-bottom: 4px; }}
  .summary {{ display: flex; gap: 24px; margin: 16px 0 24px; }}
  .stat {{ background: #f5f5f7; padding: 12px 20px; border-radius: 8px; }}
  .stat .n {{ font-size: 24px; font-weight: 600; }}
  .stat .l {{ font-size: 12px; color: #666; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 6px 10px; border-bottom: 1px solid #eee; }}
  th {{ background: #fafafa; }}
  .sev-high {{ color: #b3261e; font-weight: 600; }}
  .sev-medium {{ color: #a35d00; }}
  .sev-low {{ color: #777; }}
  .muted {{ color: #888; font-size: 12px; }}
</style>
</head>
<body>
  <h1>Shipment Data QA Report</h1>
  <p class="muted">Generated {generated_at} &middot; run_id {run_id} &middot; batch: {batch_processed}</p>

  <div class="summary">
    <div class="stat"><div class="n">{total_rows}</div><div class="l">rows ingested</div></div>
    <div class="stat"><div class="n">{total_violations}</div><div class="l">violations found</div></div>
    <div class="stat"><div class="n">{violation_rate}</div><div class="l">of rows flagged</div></div>
  </div>

  <h2>Violations by check</h2>
  <table>
    <tr><th>Check</th><th>Severity</th><th>Count</th></tr>
    {by_check_rows}
  </table>

  <h2>Sample flagged rows (up to 25 per check)</h2>
  {sample_sections}

  <h2>Run history (anomaly rate over time)</h2>
  <table>
    <tr><th>Run</th><th>Ran at</th><th>Batch</th><th>Rows</th><th>Violations</th><th>Rate</th></tr>
    {history_rows}
  </table>
</body>
</html>
"""


def build_report(conn: sqlite3.Connection, run_id: int) -> str:
    cur = conn.cursor()
    run = cur.execute(
        "SELECT run_at, batch_processed, total_rows, total_violations FROM qa_check_runs WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    run_at, batch_processed, total_rows, total_violations = run
    violation_rate = f"{total_violations/total_rows:.1%}" if total_rows else "n/a"

    by_check = cur.execute(
        """SELECT check_name, severity, COUNT(*) FROM qa_violations
           WHERE run_id = ? GROUP BY check_name, severity ORDER BY COUNT(*) DESC""",
        (run_id,),
    ).fetchall()
    by_check_rows = "\n".join(
        f'<tr><td>{name}</td><td class="sev-{sev}">{sev}</td><td>{count}</td></tr>'
        for name, sev, count in by_check
    )

    sample_sections = []
    for name, sev, count in by_check:
        samples = cur.execute(
            """SELECT shipment_id, detail FROM qa_violations
               WHERE run_id = ? AND check_name = ? LIMIT 25""",
            (run_id, name),
        ).fetchall()
        rows_html = "\n".join(
            f"<tr><td>{sid}</td><td>{detail}</td></tr>" for sid, detail in samples
        )
        sample_sections.append(
            f'<h3 style="font-size:14px;margin-top:20px;">{name} '
            f'<span class="sev-{sev}">[{sev}]</span> ({count} total)</h3>'
            f'<table><tr><th>shipment_id</th><th>detail</th></tr>{rows_html}</table>'
        )

    history = cur.execute(
        """SELECT run_id, run_at, batch_processed, total_rows, total_violations
           FROM qa_check_runs ORDER BY run_id"""
    ).fetchall()
    history_rows = "\n".join(
        f"<tr><td>{rid}</td><td>{at}</td><td>{batch}</td><td>{rows}</td><td>{viol}</td>"
        f"<td>{viol/rows:.1%}</td></tr>"
        for rid, at, batch, rows, viol in history
    )

    return HTML_TEMPLATE.format(
        generated_at=datetime.now().isoformat(timespec="seconds"),
        run_id=run_id,
        batch_processed=batch_processed,
        total_rows=total_rows,
        total_violations=total_violations,
        violation_rate=violation_rate,
        by_check_rows=by_check_rows,
        sample_sections="\n".join(sample_sections),
        history_rows=history_rows,
    )


def main():
    REPORTS_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    latest_run_id = conn.execute("SELECT MAX(run_id) FROM qa_check_runs").fetchone()[0]
    html = build_report(conn, latest_run_id)
    conn.close()

    out_path = REPORTS_DIR / f"qa_report_run{latest_run_id}.html"
    out_path.write_text(html)
    latest_path = REPORTS_DIR / "qa_report_latest.html"
    latest_path.write_text(html)
    print(f"report written to {out_path}")
    print(f"latest report also at {latest_path}")


if __name__ == "__main__":
    main()
