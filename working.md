# How this pipeline works

A data-quality pipeline for container-shipment records. It generates a
synthetic dataset with deliberately injected bad rows, ingests it into
SQLite, flags anomalies with SQL checks, validates that the checks actually
catch the planted anomalies, and renders an HTML report.

## End-to-end flow

```
generate_data.py  --> data/raw/batch_NNN.csv + injected_anomalies_log.csv (ground truth)
data/lookup/*.csv --> reference tables: ports, carriers
        |
        v
 ingest.py        --> shipments.db
        |              shipments_raw holds EVERY row, clean or bad
        v
 qa_checks.py     --> 8 SQL checks -> qa_violations + qa_check_runs
        |
        v
 report.py        --> reports/qa_report_latest.html

run_pipeline.py   = ingest.py + qa_checks.py + report.py, sequentially
validate_checks.py = QA results vs. ground truth, reports recall per anomaly type
```

## The 4 pieces, and why they're separate

### 1. `src/generate_data.py` — synthetic data + known ground truth

Produces `data/raw/batch_001.csv` … `batch_NNN.csv` plus the reference
tables in `data/lookup/`. Most rows are clean; a random ~8% are mutated by
`inject_anomaly()` into one of five anomaly types (null critical field, bad
port code, time travel, transit outlier, malformed date), and a small set of
duplicate shipment IDs is appended to each batch.

Crucially, every planted anomaly is written to
`data/raw/injected_anomalies_log.csv` with its `shipment_id` and
`anomaly_type`. That file is the ground truth used only for validation —
the pipeline itself never reads it.

### 2. `src/ingest.py` — load everything, filter nothing

Deletes any existing `shipments.db`, creates the schema from
`src/schema.sql`, loads the lookup tables, then inserts every batch CSV row
into `shipments_raw`.

Key design choice: ingestion **never drops or repairs data**. Bad rows are
stored alongside good ones, and any columns outside the known schema are
stashed in a JSON blob in `extra_columns` (schema-drift capture). Deciding
what is "bad" is the QA layer's job, not ingestion's.

### 3. `src/qa_checks.py` — the SQL checks

Defines `CHECKS`, a list of `(name, severity, sql)` tuples. Each SQL
statement returns `(shipment_id, row_id, detail)` and each check lives in
`qa_checks.py:20`. The 8 checks:

| Check | Severity | Catches |
|---|---|---|
| `null_critical_field` | high | missing carrier / destination / departure date |
| `duplicate_shipment_id` | high | same shipment ID ingested more than once |
| `unresolvable_port_code` | medium | port code not in the `ports` reference table |
| `unresolvable_carrier` | medium | carrier code not in the `carriers` reference table |
| `arrival_before_departure` | high | actual arrival before departure |
| `transit_time_outlier` | medium | transit time > 90 days |
| `malformed_date_format` | medium | date not in `YYYY-MM-DD` format |
| `schema_drift_extra_columns` | low | `extra_columns` JSON is not null |

`run_all_checks()` opens a `qa_check_runs` row (so every run is recorded,
not just the latest), executes each check, inserts every hit into
`qa_violations`, and returns `(run_id, results)`. Anomaly rates are
therefore queryable over time.

### 4. `src/report.py` — human-readable output

`build_report()` pulls the latest run plus its violations and renders a
single-file HTML report: summary stats, violations by check, up to 25 sample
flagged rows per check, and run history. Written to
`reports/qa_report_latest.html` and a run-specific file.

### `src/run_pipeline.py` — the orchestrator

Runs the three steps in order: ingest → QA checks → report. After
reporting, it computes the violation rate and exits non-zero if it exceeds
`ALERT_THRESHOLD` (35%) — the shape of a monitoring job that fails CI when
data quality degrades.

### `src/validate_checks.py` — does QA actually work?

Since anomalies are planted with known ground truth, this script
cross-references each `qa_violations` row against
`injected_anomalies_log.csv`. `EXPECTED_CATCH` maps each planted anomaly
type to the check meant to catch it, and the script prints recall per type
(e.g. "time_travel caught 100.0%"). It warns if overall recall drops below
90%, so the checks are trusted on evidence, not vibes.

## Databases and tables

Everything lives in `shipments.db` (SQLite), built by `src/schema.sql`:

- `ports`, `carriers` — reference lookups
- `shipments_raw` — every ingested row; the QA checks read only from here
- `qa_check_runs` — one row per pipeline run (timing, batch, counts)
- `qa_violations` — one row per flagged shipment per check, tagged with
  `run_id`, severity, and a human-readable `detail`

## Tests and CI

`tests/test_qa_checks.py` seeds an in-memory DB with hand-crafted rows (not
the generator) and asserts each check fires on exactly its target anomaly and
that a clean row produces zero violations.

`.github/workflows/qa_pipeline.yml` runs tests → generate data → run the
pipeline → validate recall on every push/PR, on a daily schedule, and on
demand, then uploads the HTML report as an artifact.

## How to run it

```bash
python src/generate_data.py                 # regenerate synthetic batches
python src/run_pipeline.py                  # ingest + QA + report in one go
python src/validate_checks.py               # prove the checks catch what was planted
pytest tests/ -v                            # unit tests
open reports/qa_report_latest.html
```
