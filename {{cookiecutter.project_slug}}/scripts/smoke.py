"""
CI-friendly smoke test:
- Ensures /predict is gated (503) when champion is missing.
- Ensures /predict works after stubbing a champion model.
"""

import os
import pathlib

import numpy as np
from fastapi.testclient import TestClient

# isolate test artifacts
tmp_root = pathlib.Path(".ci_artifacts")
tmp_root.mkdir(exist_ok=True)

os.environ.setdefault("AUTH_DB_URL", f"sqlite:///{tmp_root / 'auth.db'}")
os.environ.setdefault("APP_KEY", "ci-app-key")
os.environ.setdefault("MLFLOW_TRACKING_URI", "file:///tmp/mlruns-ci")
os.environ.setdefault("MODEL_NAME", "ci_model")
os.environ.setdefault("TRAFFIC_STRATEGY", "champion_only")
os.environ.setdefault("RATE_LIMIT_BACKEND", "local")


def get_client():
    from src.api import main  # Imported after env vars are set

    return TestClient(main.app), main


def create_consumer_key(client):
    resp = client.post(
        "/auth/key",
        headers={"X-App-Key": os.environ["APP_KEY"]},
        json={"name": "ci-consumer", "role": "consumer", "rate_limit_per_sec": 10},
    )
    assert resp.status_code == 200, f"Key creation failed: {resp.text}"
    data = resp.json()
    return data["api_key"]


def assert_predict_503_when_no_champion():
    client, _ = get_client()
    api_key = create_consumer_key(client)
    resp = client.post("/predict", headers={"X-API-Key": api_key}, json={"input": 0.5})
    assert resp.status_code == 503, (
        f"Expected 503, got {resp.status_code} ({resp.text})"
    )


def assert_predict_200_when_champion_stubbed():
    client, main = get_client()
    api_key = create_consumer_key(client)

    class DummyModel:
        def predict_proba(self, df):
            return np.array([[0.2, 0.8] for _ in range(len(df))])

    main.model_manager.champion_model = DummyModel()
    main.model_manager.champion_version = 1

    resp = client.post(
        "/predict",
        headers={"X-API-Key": api_key},
        json={"input": 0.5},
    )
    assert resp.status_code == 200, (
        f"Expected 200, got {resp.status_code} ({resp.text})"
    )
    data = resp.json()
    assert data["class_id"] == 1


if __name__ == "__main__":
    assert_predict_503_when_no_champion()
    assert_predict_200_when_champion_stubbed()
    print("Smoke tests passed.")
