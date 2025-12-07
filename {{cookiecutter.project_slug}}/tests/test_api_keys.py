import os
import numpy as np
from importlib import reload
from fastapi.testclient import TestClient


class DummyModel:
    def predict_proba(self, df):
        return np.array([[0.1, 0.9] for _ in range(len(df))])


def make_client(tmpdir):
    os.environ["AUTH_DB_URL"] = f"sqlite:///{tmpdir}/auth.db"
    os.environ["APP_KEY"] = "test-app-key"
    os.environ["RATE_LIMIT_BACKEND"] = "local"
    os.environ["ENABLE_INFERENCE_CONTRACTS"] = "false"
    os.environ["KEY_DEFAULT_TTL_DAYS"] = "1"
    os.environ["KEY_ROTATION_GRACE_DAYS"] = "0"
    os.environ["ENABLE_KEY_MANAGER"] = "false"

    import src.api.security.database as database
    import src.api.security.key_store as key_store

    reload(database)
    reload(key_store)
    import src.api.main as main

    reload(main)

    main.model_manager.champion_model = DummyModel()
    main.model_manager.champion_version = 1
    client = TestClient(main.app)
    return client


def test_expired_key_blocked(tmp_path):
    client = make_client(tmp_path)
    # Create key with past expiry
    resp = client.post(
        "/auth/key",
        headers={"X-App-Key": "test-app-key"},
        json={
            "name": "expired",
            "role": "consumer",
            "expires_at": "2000-01-01T00:00:00",
        },
    )
    assert resp.status_code == 200
    api_key = resp.json()["api_key"]

    resp = client.post(
        "/predict",
        headers={"X-API-Key": api_key},
        json={"f0": 0.5, "f1": 0.1, "f2": -0.2},
    )
    assert resp.status_code == 403
    assert resp.json()["error"] == "expired-api-key"


def test_rotate_key(tmp_path):
    client = make_client(tmp_path)
    # create admin key via app key
    admin_resp = client.post(
        "/auth/key",
        headers={"X-App-Key": "test-app-key"},
        json={"name": "admin", "role": "admin", "owner_email": "admin@test.com"},
    )
    admin_key = admin_resp.json()["api_key"]

    # create original consumer key
    resp = client.post(
        "/auth/key",
        headers={"X-App-Key": "test-app-key"},
        json={"name": "k1", "role": "consumer"},
    )
    api_key_old = resp.json()["api_key"]
    key_id = resp.json()["key_id"]

    # rotate
    resp = client.post(
        f"/auth/keys/{key_id}/rotate",
        headers={"X-API-Key": admin_key},
        json={"expires_in_days": 2, "grace_days": 0},
    )
    assert resp.status_code == 200
    new_key = resp.json()["new_api_key"]

    # old key should now fail
    resp_old = client.post(
        "/predict",
        headers={"X-API-Key": api_key_old},
        json={"f0": 0.5, "f1": 0.1, "f2": -0.2},
    )
    assert resp_old.status_code in (403, 401)

    # new key works
    resp_new = client.post(
        "/predict",
        headers={"X-API-Key": new_key},
        json={"f0": 0.5, "f1": 0.1, "f2": -0.2},
    )
    assert resp_new.status_code == 200


def test_list_keys_contains_owner_and_expires(tmp_path):
    client = make_client(tmp_path)
    create_resp = client.post(
        "/auth/key",
        headers={"X-App-Key": "test-app-key"},
        json={
            "name": "with-owner",
            "role": "consumer",
            "owner_email": "owner@example.com",
        },
    )
    assert create_resp.status_code == 200

    list_resp = client.get(
        "/auth/keys", headers={"X-API-Key": create_resp.json()["api_key"]}
    )
    # /auth/keys is admin-only; expect 403 with consumer key
    assert list_resp.status_code == 403

    # create admin then list
    admin_resp = client.post(
        "/auth/key",
        headers={"X-App-Key": "test-app-key"},
        json={"name": "admin", "role": "admin"},
    )
    admin_key = admin_resp.json()["api_key"]
    list_resp = client.get("/auth/keys", headers={"X-API-Key": admin_key})
    assert list_resp.status_code == 200
    payload = list_resp.json()
    assert payload[0]["owner_email"] == "owner@example.com"
    assert payload[0]["expires_at"] is not None
