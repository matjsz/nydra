## Suggested Metaflow pipelines

- **Data quality & profiling**: ingest raw data, run great-expectations/pandera checks, emit profiles to MLflow artifacts and Prometheus counters, fail fast on drift.
- **Feature generation & export**: build feature sets, persist to S3/Parquet, optionally push to online stores (Redis/Feast), track schema/versions.
- **Training** (included): train, log metrics/artifacts, register in MLflow, attach aliases.
- **Evaluation/regression**: load champion vs challenger, score holdout/production slices, log comparison metrics and tables to MLflow; gate promotion on thresholds.
- **Canary/shadow analysis**: consume shadow traffic logs, compute deltas between champion/challenger predictions, publish KPIs and alert on regressions.
- **Drift/monitoring**: periodic batch scoring to compute covariate/label drift, push to Prometheus/Grafana and emit alerts.
- **Batch inference/backfill**: read from warehouses/object storage, score at scale, write results with lineage and metrics.
- **Promotion orchestration**: encapsulate `promote` helper with checks (evaluation pass, approvals) before alias changes.

Included flows:
- `train.py`: training + registration, logs baseline stats.
- `drift.py`: drift detection vs baseline.
- `eval.py`: champion vs challenger evaluation with regression block + Markdown/HTML report (requires holdout CSV via `dataset_path`).
- `features.py`: feature Parquet generation and optional Redis push.
