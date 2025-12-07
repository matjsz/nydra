# {{ cookiecutter.project_name }} (Metaflow + MLflow + FastAPI)

Enterprise-grade starter for ML APIs and pipelines:
- FastAPI service with API-key auth (Argon2id), RBAC, Prometheus metrics, structured logs, and security headers.
- Traffic strategies: champion-only, canary/A-B (`PCT_CANARY`), and shadow (send to challenger without impacting responses).
- MLflow-backed hot-reload model manager (pyfunc by default; supports sklearn, PyTorch, TensorFlow, Transformers, Ultralytics via `MODEL_FLAVOR` and optional deps).
- Metaflow training flow that logs to MLflow and registers models with aliasing.
- Docker Compose dev stack (MLflow + MinIO + API + Postgres for auth, Redis, Prometheus, Grafana).
- Cookiecutter-ready with Jinja placeholders for project metadata and env defaults.
 - Governance: header scrubbing, security headers, optional inference contracts; Redis-backed rate limiting toggle.

## Quickstart
- Run stack: `docker compose --profile dev up --build -d` (MLflow + MinIO + API + Postgres auth + Redis + Prometheus + Grafana).  
- Train: `uv run python -m src.flows.train run --model_name ${MODEL_NAME:-{{ cookiecutter.model_name }}}` (logs + registers model and sets aliases).  
- Create a key: `curl -H "X-App-Key: $APP_KEY" -X POST http://localhost:8000/auth/key -d '{"name":"dev","role":"admin"}'`.  
- Call: `curl -H "X-API-Key: <key>" -X POST http://localhost:8000/predict -d '{"input": 0.5}' -H "Content-Type: application/json"`.

## Config (env)
- `MODEL_NAME`, `API_TITLE`, `MLFLOW_TRACKING_URI`, `MLFLOW_ARTIFACT_ROOT`, `MODEL_FLAVOR` (mlflow_pyfunc|mlflow_sklearn|mlflow_pytorch|mlflow_tensorflow|mlflow_transformers|mlflow_ultralytics)
- `TRAFFIC_STRATEGY` (champion_only|canary|shadow), `PCT_CANARY`
- `AUTH_DB_URL` (Postgres default), `APP_KEY` (for issuing API keys)
- Optional: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `MLFLOW_S3_ENDPOINT_URL` for artifacts
- Rate limiting: `RATE_LIMIT_BACKEND` (local|redis), `REDIS_URL`
- Contracts: `ENABLE_INFERENCE_CONTRACTS` (true|false), `ALLOWED_ORIGINS`

## Auth and keys
- Argon2id hashed keys with short prefix lookup (no full scans).  
- Issue keys: `POST /auth/key` using `X-App-Key` (APP_KEY secret) or an admin API key; choose roles per key.  
- Optional per-key rate limit (local or Redis backend).
- Security headers middleware enabled; configure CORS via `ALLOWED_ORIGINS`.

## Traffic strategies
- Champion-only: always serve champion.  
- Canary/A-B: `PCT_CANARY` chance to serve challenger; falls back to champion if challenger missing.  
- Shadow: respond with champion, execute challenger in parallel for telemetry.

## Framework support
- Default `mlflow_pyfunc` handles most logged models.  
- Optional extras in `pyproject.toml` for PyTorch, TensorFlow, Transformers, Ultralytics; set `MODEL_FLAVOR` accordingly.  
- Install extras as needed, e.g. `uv sync --extra torch` or `uv sync --extra transformers`.
- Prediction schema supports probabilities or labels (`proba` may be null).
- Pandera inference contract enabled by default (column `f0`); extend schemas as you add features.
- Schema versioning: set `INFERENCE_SCHEMA_VERSION` (default v1) to evolve inference schemas.
- Training flow logs `schema_version` (env `TRAINING_SCHEMA_VERSION`); inference checks for mismatch via `EXPECTED_TRAINING_SCHEMA_VERSION`.
- API key lifecycle: list keys, rotate, deactivate; optional validity window (`valid_from`, `expires_at`).

## Training flow (`src/flows/train.py`)
- Synthetic demo dataset, logistic regression, logs metrics, registers model.  
- Aliases: sets `champion` if none exists, otherwise seeds `challenger`.  
- Skip registry when needed: `uv run python -m src.flows.train run --register_model False`.
- Logs baseline stats (`baseline_stats.json`) for drift checks.
- Eval flow: `uv run python -m src.flows.eval run --model_name <name>` compares champion vs challenger and blocks promotion on regressions (Markdown/HTML report logged).
- Feature flow: `uv run python -m src.flows.features run --feature_version v1 --output_path ./data/features --push_redis False` generates feature parquet; set `--push_redis True` with Redis extra to load an online store demo.

## Drift & data contracts
- `src/flows/drift.py`: pulls champion baseline stats and checks mean/std/KS drift against current data (CSV or synthetic sample); logs metrics to MLflow.
- Pandera contract used in training and inference; toggle with `ENABLE_INFERENCE_CONTRACTS`.

## Model lifecycle
- Polls MLflow Model Registry aliases `champion` and `challenger` and hot-reloads.
- Promotion helper at `python -m src.flows.utils.promote <run_id> --to champion|challenger`.
- Guarded promotion script: `uv run python scripts/promotion_guarded.py <run_id> --to champion|challenger --min_auc_delta 0.0` runs eval first and optionally asks for approval.
- Shadow/canary modes create the data you need for A/B analysis and dashboards via Prometheus counters.
- See `docs/flows.md` for additional Metaflow pipeline ideas (evaluation, drift, batch inference, promotion orchestration).
- Eval flow: `uv run python -m src.flows.eval run --model_name <name>` compares champion vs challenger and blocks promotion on regressions.
- Feature flow: `uv run python -m src.flows.features run --feature_version v1 --output_path ./data/features --push_redis False` generates feature parquet; set `--push_redis True` with Redis extra to load an online store demo.

## Observability
- `/metrics` for Prometheus: request count/latency, inference counters by alias + endpoint, shadow executions, inference error counts.  
- JSON access logs with trace IDs; extendable for OTEL/structured shipping.
- OTEL hooks: set `OTEL_EXPORTER_OTLP_ENDPOINT` (and headers) to export traces.
- Prometheus + Grafana services in compose; sample dashboard provisioned.
- Logs include OTEL trace/span IDs when tracing is enabled.
- Prometheus alert rules included (latency/5xx).
- Additional alerts: extend `prom-rules.yml` with drift/eval metrics when those are exposed by your jobs.

## Reusable pieces (`src/mlstack`)
- `ModelManager` with hot-reload + traffic strategies.  
- `api_key_middleware_factory`, `KeyStore`, `require_role` for FastAPI apps.
- `integrations` helpers for HuggingFace downloads, Ultralytics export, DuckDB/Snowflake/BigQuery stubs.

## CI
- `.github/workflows/ci.yml` runs `scripts/smoke.py` to ensure predict is gated before a champion and succeeds with a stub.  
- `.github/workflows/ci.yml` also runs `scripts/e2e.py` to train, drift-check, and hit `/predict`.  
- Postman collection included (`postman_collection.json`); HTTPie example in `docs/first_day.md`.
- Optional Vault integration: set `VAULT_ENABLED=true` with `VAULT_ADDR`/`VAULT_TOKEN`/`VAULT_KV_MOUNT`/`VAULT_KV_PATH` (install extra `[vault]`); secrets are fetched and injected as env if not already set.

## Production notes
- Use Postgres (set `AUTH_DB_URL`) and Redis-backed rate limiting in prod; enable TLS/ingress at the edge.  
- Lock down CORS in production.  
- Keep the APP_KEY secret; use it only for key issuance automation.  
- Use `MLFLOW_MODEL_REGISTRY_URI`/S3 with versioned buckets; pin base images and run `uv pip audit` in CI.  
- For dashboards, scrape `/metrics` into Prometheus/Grafana; add custom business KPIs as counters/gauges.  
- For OIDC/JWT alongside API keys, set `ENABLE_OIDC=true` and configure issuer/audience/JWKS/introspect URLs.
- See `docs/rotation.md` for secrets rotation guidance; use Alembic migrations for auth DB (`scripts/db_upgrade.py`).
- Set `ALLOWED_ORIGINS` explicitly in prod (no wildcard); adjust CSP via `CONTENT_SECURITY_POLICY` if needed.
- Use mTLS envs where applicable: `REDIS_USE_SSL`/certs, `DB_SSL_MODE`/`DB_SSL_ROOT_CERT`; for MLflow backend, set `MLFLOW_BACKEND_URI` to Postgres with TLS and a managed DB (avoid SQLite in prod).
- Eval/promotion: provide a real holdout dataset via `--dataset_path` and thresholds `--min_auc_delta/--min_acc_delta`; guarded promotion script requires dataset and optional Slack webhook (`SLACK_WEBHOOK_URL`).
- MLflow backend: default is Postgres in docker-compose (mlflow-db service); set `MLFLOW_BACKEND_URI` to a managed Postgres with TLS in prod.
