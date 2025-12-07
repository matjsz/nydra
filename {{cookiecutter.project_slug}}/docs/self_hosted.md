## Self-hosted deployment

You can run the stack without K8s using Docker Compose. This uses the same env variables as `.env.example`.

### Option A: Docker Compose (prod-ish baseline)
1) Set `.env` with managed services if available:
   - `AUTH_DB_URL=postgresql+psycopg2://user:pass@<your-pg-host>:5432/auth`
   - `MLFLOW_BACKEND_URI=postgresql+psycopg2://user:pass@<your-pg-host>:5432/mlflow`
   - `MLFLOW_ARTIFACT_ROOT` to S3/GCS bucket; set credentials/TLS if needed.
   - `REDIS_URL` to your Redis (TLS via `REDIS_USE_SSL`/certs).
2) If you want local services, keep the defaults and run: `docker compose --profile dev up --build -d`
   - Services: API, MLflow, MinIO, Postgres (auth + mlflow backend), Redis, Prometheus, Grafana.
3) Put Nginx/Traefik/HAProxy in front for TLS:
   - TLS termination
   - Path routing: `/` -> API:8000, `/metrics` protected, `/mlflow` -> mlflow:5000 (optional)
   - Add rate limits/WAF as needed.

### Reverse proxy (Nginx sketch)
```
server {
  listen 443 ssl;
  server_name api.yourdomain.com;
  ssl_certificate /etc/letsencrypt/live/api/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/api/privkey.pem;

  location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
  }
}
```

### Secrets
- Keep `APP_KEY`, DB creds, and cloud creds in a secrets manager (Vault/SSM/Secrets Manager) or root-owned env files with strict permissions.
- Vault option: set `VAULT_ENABLED=true`, `VAULT_ADDR`, `VAULT_TOKEN`/`VAULT_TOKEN_FILE`, `VAULT_KV_MOUNT`, `VAULT_KV_PATH`, and install extra `[vault]`. The app will fetch the KV payload and set env vars if not already set.
- Rotate APP_KEY/API keys regularly (see `docs/rotation.md`).

### Observability
- Prometheus: keep `prometheus.yml`/`prom-rules.yml`, point targets to your API host, and run as a container or service.
- Grafana: run container or managed Grafana; provision dashboard JSONs in `grafana/provisioning`.
- OTEL tracing: set `OTEL_EXPORTER_OTLP_ENDPOINT` to your collector (e.g., OTEL collector/Jaeger).

### Database migrations
- Run `uv run python scripts/db_upgrade.py` once against your auth DB.
- MLflow DB schema is managed by MLflow; ensure the backend DB is provisioned.

### Traefik (standalone reverse proxy shared by multiple models)
1) Create a shared network once: `docker network create traefik-public`
2) Run Traefik (example):
   ```
   services:
     traefik:
       image: traefik:v3.0
       command:
         - --providers.docker=true
         - --providers.docker.exposedbydefault=false
         - --entrypoints.websecure.address=:443
         - --certificatesresolvers.letsencrypt.acme.httpchallenge=true
         - --certificatesresolvers.letsencrypt.acme.httpchallenge.entrypoint=websecure
         - --certificatesresolvers.letsencrypt.acme.email=you@example.com
         - --certificatesresolvers.letsencrypt.acme.storage=/letsencrypt/acme.json
       ports:
         - "80:80"
         - "443:443"
       volumes:
         - /var/run/docker.sock:/var/run/docker.sock:ro
         - ./letsencrypt:/letsencrypt
       networks:
         - traefik-public
   networks:
     traefik-public:
       external: true
   ```
3) In each model stack (A, B, etc.), attach services to `traefik-public` and add labels:
   ```
   services:
     api:
       networks:
         - default
         - traefik-public
       labels:
         - traefik.enable=true
         - traefik.http.routers.modela.rule=Host(`modela.yourdomain.com`)
         - traefik.http.routers.modela.entrypoints=websecure
         - traefik.http.routers.modela.tls.certresolver=letsencrypt
         - traefik.http.services.modela.loadbalancer.server.port=8000
   networks:
     traefik-public:
       external: true
   ```
This keeps Traefik as a shared ingress while each model stack stays independent.

### Vault
- Built-in support can pull KV secrets on startup (`VAULT_ENABLED=true`, `VAULT_ADDR`, `VAULT_TOKEN`/`VAULT_TOKEN_FILE`, `VAULT_NAMESPACE`, `VAULT_KV_MOUNT`, `VAULT_KV_PATH`; install extra `[vault]`).
- For sidecar/init-container style secret fetch/renewal, see `serverless/vault-sidecar-example.md` for a pattern you can adapt to Compose or K8s.

## Self-hosted deployment via kubernetes

Kubernetes remains the best option, but isn't strictly necessary. The process is simple:
- Create a namespace for your project
- Build the app's Docker image and load it into your cluster's environment
- Apply deployment, service and pdb via kubectl (don't forget to change the image's name on the Kubernetes' yaml files)
- Your API should be up and running