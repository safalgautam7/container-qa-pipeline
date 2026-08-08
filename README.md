# Shipment Data QA Pipeline

A small data-quality pipeline for container-shipment records: ingest → detect
anomalies with SQL → auto-generate a QA report → track anomaly rates over
time → fail CI if quality drops. Built to mirror the day-to-day of a
logistics data team: catching gaps and anomalies in ingested data, tracing
them to a cause, and turning that into reusable checks rather than one-off
fixes.

## Why synthetic data

Live carrier/AIS feeds require paid API access, so this project generates a
**synthetic-but-realistic** shipment dataset (`src/generate_data.py`) and
deliberately injects a known set of data-quality problems: duplicate IDs,
missing required fields, unresolvable port/carrier codes, impossible
timestamps (arrival before departure), transit-time outliers, malformed date
formats, and schema drift (one batch arrives with an unexpected extra
column, simulating a source changing its format without warning).

Because the anomalies are injected with a logged ground truth
(`data/raw/injected_anomalies_log.csv`), the QA checks can be **validated**,
not just trusted:

```


$ python src/validate_checks.py
anomaly_type            injected    caught    recall
----------------------------------------------------
bad_port_code                 58        58    100.0%
duplicate_row                 60        60    100.0%
malformed_date                40        40    100.0%
null_critical_field           51        51    100.0%
time_travel                   47        47    100.0%
transit_outlier               46        46    100.0%
----------------------------------------------------
OVERALL                      302       302    100.0%
```

## Architecture

```
generate_data.py  -->  data/raw/batch_NNN.csv  (+ ground-truth anomaly log)
data/lookup/*.csv -->  ports & carriers reference tables
        |
        v
   ingest.py       -->  shipments.db (SQLite)
        |               shipments_raw table holds EVERYTHING, including bad rows --
        |               ingestion never silently drops data
        v
  qa_checks.py      -->  8 SQL-based checks -> qa_violations, qa_check_runs
        |
        v
    report.py        -->  reports/qa_report_latest.html
```

`run_pipeline.py` runs all three steps in sequence and exits non-zero if the
violation rate crosses a threshold — the same shape as a real monitoring
job that pages someone when data quality degrades.

## The 8 QA checks (`src/qa_checks.py`)

| Check | Severity | What it catches |
|---|---|---|
| `null_critical_field` | high | missing carrier / destination / departure date |
| `duplicate_shipment_id` | high | same shipment ID ingested more than once |
| `unresolvable_port_code` | medium | origin/destination not in the ports reference table |
| `unresolvable_carrier` | medium | carrier code not in the carriers reference table |
| `arrival_before_departure` | high | impossible timestamp ordering |
| `transit_time_outlier` | medium | transit time > 90 days (likely a bad timestamp) |
| `malformed_date_format` | medium | date string doesn't match expected ISO format |
| `schema_drift_extra_columns` | low | a batch carries columns outside the known schema |

Every check is written as SQL first — readable and reusable outside Python —
with a thin Python layer to run them, log results, and aggregate reporting.

## Quickstart

```bash
uv init 
uv sync 
uv add -r requirements.txt
source .ven/bin/activate

python src/generate_data.py --batches 6 --rows-per-batch 500   # synthetic data
python src/run_pipeline.py                                      # ingest + QA + report
python src/validate_checks.py                                   # sanity-check recall
pytest tests/ -v                                                 # unit tests

open reports/qa_report_latest.html
```

## CI automation

`.github/workflows/qa_pipeline.yml` runs the full pipeline (tests → generate
→ ingest → QA → validate) on every push, on a daily schedule, and on-demand,
and uploads the HTML report as a build artifact - a minimal version of what
a scheduled production QA job would look like.

## Design decisions worth calling out

- **Ingestion never filters.** `shipments_raw` stores every row, including
  malformed ones, with unexpected columns captured as JSON rather than
  dropped. QA is a separate, auditable layer on top of raw data - deciding
  what's "bad" isn't ingestion's job.
- **Every run is logged**, not just the latest one (`qa_check_runs`), so
  anomaly rate over time is queryable - e.g. "did the malformed-date rate
  spike after batch 4? which source changed?"
- **Checks are validated against known ground truth**, not just eyeballed.

## Possible extensions

- Swap `generate_data.py` for a real feed (e.g. a public AIS API) once
  credentials are available — the ingest/QA/report layers don't change.
- Add a Streamlit dashboard on top of `qa_check_runs` / `qa_violations` for
  trend visualization instead of static HTML.
- Add anomaly-rate alerting via Slack/email webhook in the CI job.

## Stack

Python (stdlib: `sqlite3`, `csv`, `json`), SQL (SQLite dialect), `pytest`,
GitHub Actions.
