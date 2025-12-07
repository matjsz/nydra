"""
End-to-end check:
- Runs training flow (registers model + baseline stats).
- Runs drift check flow.
- Spins up FastAPI TestClient, issues API key via APP_KEY, and exercises /predict.
"""

import os
import shutil
import subprocess
import tempfile

from fastapi.testclient import TestClient
import numpy as np

# isolated workspace
tmp_root = tempfile.mkdtemp(prefix="e2e-")
mlruns_path = os.path.join(tmp_root, "mlruns")
auth_db_path = os.path.join(tmp_root, "auth.db")

os.environ.setdefault("MLFLOW_TRACKING_URI", f"file://{mlruns_path}")
os.environ.setdefault("MODEL_NAME", "e2e_model")
os.environ.setdefault("APP_KEY", "e2e-app-key")
os.environ.setdefault("AUTH_DB_URL", f"sqlite:///{auth_db_path}")
os.environ.setdefault("RATE_LIMIT_BACKEND", "local")


def run_cmd(cmd):
    subprocess.run(cmd, check=True)


def run_training():
    run_cmd(["python", "-m", "src.flows.train", "run", "--register_model", "True"])


def run_drift():
    run_cmd(["python", "-m", "src.flows.drift", "run"])


def api_predict():
    from src.api import main  # import after env set

    client = TestClient(main.app)
    resp = client.post(
        "/auth/key",
        headers={"X-App-Key": os.environ["APP_KEY"]},
        json={"name": "e2e", "role": "consumer", "rate_limit_per_sec": 10},
    )
    resp.raise_for_status()
    api_key = resp.json()["api_key"]

    resp = client.post(
        "/predict",
        headers={"X-API-Key": api_key},
        json={"input": 0.5},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "class_id" in data


def main():
    try:
        run_training()
        run_drift()
        api_predict()
        print("E2E passed.")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    main()
