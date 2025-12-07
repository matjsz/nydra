## First day walkthrough

1) Install deps: `uv sync` (add extras as needed).  
2) Copy env: `cp .env.example .env`, set `MODEL_NAME`, `APP_KEY`, MLflow URI, and Redis (RATE_LIMIT_BACKEND) if used.  
3) (Optional) Enable Vault: set `VAULT_ENABLED=true`, `VAULT_ADDR`, `VAULT_TOKEN`/`VAULT_TOKEN_FILE`, `VAULT_KV_MOUNT`, `VAULT_KV_PATH`, and install extras with `uv sync --extra vault`.
3) Start stack: `docker compose --profile dev up --build -d` (MLflow, MinIO, API, Postgres, Redis, Prometheus, Grafana).  
4) Train: `uv run python -m src.flows.train run --model_name $MODEL_NAME`.  
5) Eval (optional): `uv run python -m src.flows.eval run --model_name $MODEL_NAME`.  
6) Drift check: `uv run python -m src.flows.drift run --model_name $MODEL_NAME`.  
7) Feature demo: `uv run python -m src.flows.features run --feature_version v1 --push_redis False`.  
8) Issue key: `curl -H "X-App-Key: $APP_KEY" -X POST http://localhost:8000/auth/key -d '{"name":"dev","role":"admin"}'`.  
9) Call API: `http POST http://localhost:8000/predict "X-API-Key:<key>" input:=0.5` (HTTPie) or use Postman collection.  
10) Observability: Prometheus at :9090, Grafana at :3000 (import provisioned dashboard).  
11) Promotion: use `uv run python scripts/promotion_guarded.py <run_id> --to champion --dataset_path /path/to/holdout.csv --min_auc_delta 0.0 --min_acc_delta 0.0` for guarded promotion with eval (requires holdout CSV).
12) Alerts: Prometheus loads `prom-rules.yml` (latency/5xx). Tune thresholds for your SLOs.
12) Migrations: for auth DB, run `uv run python scripts/db_upgrade.py` or set `RUN_MIGRATIONS_ON_STARTUP=true` (dev only).

Promotion: use `python -m src.flows.utils.promote <run_id> --to champion|challenger` after eval passes.  
Security: use Redis limiter in prod, enable OIDC (`ENABLE_OIDC=true`), and rotate `APP_KEY` regularly.  
Tracing: set `OTEL_EXPORTER_OTLP_ENDPOINT` to export traces; headers can be set via `OTEL_EXPORTER_OTLP_HEADERS`.
