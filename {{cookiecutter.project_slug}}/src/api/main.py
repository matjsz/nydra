import os
from datetime import datetime
from typing import List

import numpy as np
import pandas as pd
import secrets
from dotenv import load_dotenv
from fastapi import Body, Header, Request, Depends
from fastapi import FastAPI, Response, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from src.api.utils.logging import log_request
from src.api.middlewares.latency import latency_middleware
from src.api.middlewares.latency import (
    MODEL_INFERENCES,
    MODEL_SHADOW_INFERENCES,
    MODEL_INFERENCE_ERRORS,
)
from src.mlstack import api_key_middleware_factory, ModelManager, KeyStore, require_role
from src.api.schemas import ModelInput, ModelBatchInput, ModelPrediction
from src.api.security.database import Base, engine
from src.api.middlewares.security_headers import SecurityHeadersMiddleware
from src.api.utils.contracts import validate_inference_df
from src.api.utils.otel import setup_tracing, instrument_fastapi
from src.api.utils.secrets import load_vault_env
from src.api.security.oidc import require_oidc
from src.api.utils.migrations import run_migrations_if_enabled
from src.api.services.key_manager import key_manager, KEY_MANAGER_ENABLED

from fastapi.openapi.utils import get_openapi
from fastapi.security import APIKeyHeader

# ENV / CONFIG
load_dotenv()
load_vault_env()

MODEL_NAME = os.getenv("MODEL_NAME", "my_model")
APP_KEY = os.getenv("APP_KEY")
TRAFFIC_STRATEGY = os.getenv("TRAFFIC_STRATEGY", "canary")
PCT_CANARY = float(os.getenv("PCT_CANARY", "0.05"))
MODEL_FLAVOR = os.getenv("MODEL_FLAVOR", "mlflow_pyfunc")
OTEL_SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "ml-api")

app = FastAPI(title=os.getenv("API_TITLE", "ML API"))

# OTEL tracing (no-op if endpoint not set)
setup_tracing(OTEL_SERVICE_NAME)
instrument_fastapi(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "*").split(","),
    allow_headers=["*"],
    allow_methods=["*"],
)
app.add_middleware(SecurityHeadersMiddleware)

key_store = KeyStore()

app.middleware("http")(log_request)
app.middleware("http")(latency_middleware)
app.middleware("http")(api_key_middleware_factory(key_store))

api_key_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=os.getenv("API_TITLE", "ML API"),
        version=os.getenv("API_VERSION", "1.0.0"),
        description=os.getenv("API_DESCRIPTION", "Official API for inference"),
        routes=app.routes,
    )

    openapi_schema["components"]["securitySchemes"] = {
        "APIKeyHeader": {"type": "apiKey", "name": "X-API-Key", "in": "header"}
    }

    openapi_schema["security"] = [{"APIKeyHeader": []}]

    app.openapi_schema = openapi_schema
    return openapi_schema


app.openapi = custom_openapi

# MODEL MANAGER (auto reload)
model_manager = ModelManager(
    model_name=MODEL_NAME,
    poll_interval=10,
    flavor=MODEL_FLAVOR,
    traffic_strategy=TRAFFIC_STRATEGY,
    pct_canary=PCT_CANARY,
)


@app.on_event("startup")
def init_db():
    if os.getenv("RUN_MIGRATIONS_ON_STARTUP", "false").lower() == "true":
        run_migrations_if_enabled()
    else:
        Base.metadata.create_all(bind=engine)
    if KEY_MANAGER_ENABLED:
        key_manager.start()


@app.on_event("shutdown")
def shutdown_services():
    if KEY_MANAGER_ENABLED:
        key_manager.stop()


@app.post("/auth/key")
def generate_api_key(
    request: Request,
    app_key: str | None = Header(None, alias="X-App-Key"),
    name: str = Body(...),
    owner_email: str | None = Body(None),
    role: str = Body("consumer"),
    rate_limit_per_sec: int | None = Body(None),
    valid_from: str | None = Body(None),
    expires_at: str | None = Body(None),
):
    # authorization: either APP_KEY header or admin API key
    role_in_ctx = getattr(request.state, "api_role", None)
    if not (APP_KEY and app_key == APP_KEY) and role_in_ctx != "admin":
        raise HTTPException(status_code=403, detail="Not authorized to create keys.")

    raw_key = secrets.token_hex(32)
    vf_dt = datetime.fromisoformat(valid_from) if valid_from else None
    exp_dt = datetime.fromisoformat(expires_at) if expires_at else None

    key_id = key_store.create_key(
        name=name,
        raw_key=raw_key,
        role=role,
        rate_limit_per_sec=rate_limit_per_sec,
        valid_from=vf_dt,
        expires_at=exp_dt,
        owner_email=owner_email,
    )

    return {"status": "created", "key_id": key_id, "api_key": raw_key, "role": role}


@app.get("/auth/keys")
def list_api_keys(_: None = Depends(require_role("admin"))):
    keys = key_store.list_keys()
    return [
        {
            "id": k.id,
            "name": k.name,
            "owner_email": k.owner_email,
            "role": k.role,
            "is_active": k.is_active,
            "rate_limit_per_sec": k.rate_limit_per_sec,
            "created_at": k.created_at.isoformat() if k.created_at else None,
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
            "valid_from": k.valid_from.isoformat() if k.valid_from else None,
            "expires_at": k.expires_at.isoformat() if k.expires_at else None,
            "rotated_from": k.rotated_from,
        }
        for k in keys
    ]


@app.post("/auth/keys/{key_id}/rotate")
def rotate_api_key(
    key_id: int,
    expires_in_days: int | None = Body(None),
    grace_days: int | None = Body(None),
    _: None = Depends(require_role("admin")),
):
    new_key = secrets.token_hex(32)
    new_id = key_store.rotate_key(
        key_id, new_key, expires_in_days=expires_in_days, grace_days=grace_days
    )
    return {
        "status": "rotated",
        "old_key_id": key_id,
        "new_key_id": new_id,
        "new_api_key": new_key,
    }


@app.post("/auth/keys/{key_id}/deactivate")
def deactivate_api_key(
    key_id: int,
    _: None = Depends(require_role("admin")),
):
    key_store.deactivate_key(key_id)
    return {"status": "deactivated", "key_id": key_id}


# HEALTH
@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "champion_version": model_manager.champion_version,
        "challenger_version": model_manager.challenger_version,
    }


# PREDICT
@app.post("/predict", response_model=ModelPrediction)
def predict_one(
    payload: ModelInput,
    _: None = Depends(require_role("consumer")),
    __: None = Depends(require_oidc()) if os.getenv("ENABLE_OIDC") == "true" else None,
):
    if not model_manager.champion_loaded():
        raise HTTPException(status_code=503, detail="Champion model not loaded yet.")

    X = np.array([[payload.f0, payload.f1, payload.f2]])

    df = pd.DataFrame(X, columns=["f0", "f1", "f2"])
    validate_inference_df(df)

    try:
        (result, kind), alias, shadow_used = model_manager.predict(df)
    except Exception as e:
        MODEL_INFERENCE_ERRORS.labels(alias="unknown", endpoint="/predict").inc()
        raise HTTPException(status_code=500, detail="Model inference failed.") from e

    if shadow_used:
        MODEL_SHADOW_INFERENCES.labels(endpoint="/predict").inc()

    if kind == "proba":
        proba_arr = np.array(result)
        proba_vec = proba_arr[0]
        class_id = int(np.argmax(proba_vec))
        proba_val = float(proba_vec[class_id])
    else:
        label_arr = np.array(result).ravel()
        class_id = int(label_arr[0])
        proba_val = None

    MODEL_INFERENCES.labels(alias=alias, endpoint="/predict").inc()

    return ModelPrediction(class_id=class_id, proba=proba_val)


@app.post("/predict_batch", response_model=List[ModelPrediction])
def predict_batch(
    payload: ModelBatchInput,
    _: None = Depends(require_role("consumer")),
    __: None = Depends(require_oidc()) if os.getenv("ENABLE_OIDC") == "true" else None,
):
    """
    Batch prediction: same logic as /predict, but applied to multiple rows.
    """
    if not model_manager.champion_loaded():
        raise HTTPException(status_code=503, detail="Champion model not loaded yet.")

    # Convert list of ModelInput to ndarray
    X = np.array([[row.f0, row.f1, row.f2] for row in payload.instances])

    df = pd.DataFrame(X, columns=["f0", "f1", "f2"])
    validate_inference_df(df)

    predictions: List[ModelPrediction] = []

    try:
        # traffic strategy is per-request; apply at batch granularity
        (result, kind), alias, shadow_used = model_manager.predict(df)
    except Exception as e:
        MODEL_INFERENCE_ERRORS.labels(alias="unknown", endpoint="/predict_batch").inc()
        raise HTTPException(status_code=500, detail="Model inference failed.") from e

    if shadow_used:
        MODEL_SHADOW_INFERENCES.labels(endpoint="/predict_batch").inc()

    if kind == "proba":
        probas = np.array(result)
        for proba_vec in probas:
            class_id = int(np.argmax(proba_vec))
            predictions.append(
                ModelPrediction(class_id=class_id, proba=float(proba_vec[class_id]))
            )
    else:
        labels = np.array(result).ravel()
        for label in labels:
            predictions.append(ModelPrediction(class_id=int(label), proba=None))

    for _ in range(len(predictions)):
        MODEL_INFERENCES.labels(alias=alias, endpoint="/predict_batch").inc()

    return predictions


# PROMETHEUS
@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
