```mermaid
flowchart LR
    subgraph Training/Flows
        A[Metaflow Train] -->|logs| ML[MLflow Registry]
        D[Eval Flow] --> ML
        F[Drift Flow] --> ML
        H[Feature Flow] -->|Parquet/Redis| FEAT[Feature Store]
    end

    subgraph Inference
        API[FastAPI Service] -->|load| ML
        API --> PROM[Prometheus]
        API --> OTEL[OTEL/Tracing]
    end

    subgraph Infra
        MINIO[MinIO/S3]
        PG[Auth Postgres]
        REDIS[Redis Rate Limit / Online Store]
        GRAF[Grafana]
        PROM --> GRAF
        ML --> MINIO
        API --> PG
        API --> REDIS
    end
```
