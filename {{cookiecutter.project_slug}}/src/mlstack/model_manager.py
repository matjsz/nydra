import os
import random
import threading
import time
from typing import Optional, Tuple

import mlflow
from mlflow.tracking import MlflowClient
from loguru import logger
import pandas as pd

from .loaders import load_model


class ModelManager:
    """
    MLflow-backed model registry manager with hot-reload and traffic strategies.
    Supports mlflow pyfunc and common flavors (sklearn, pytorch, tensorflow, transformers).
    """

    def __init__(
        self,
        model_name: str,
        poll_interval: int = 10,
        flavor: Optional[str] = None,
        traffic_strategy: str = "canary",  # champion_only | canary | shadow
        pct_canary: float = 0.05,
    ):
        self.model_name = model_name
        self.tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
        self.client = MlflowClient(tracking_uri=self.tracking_uri)
        self.poll_interval = poll_interval
        self.flavor = flavor or os.getenv("MODEL_FLAVOR", "mlflow_pyfunc")

        self.traffic_strategy = traffic_strategy
        self.pct_canary = float(pct_canary)

        self.champion_model = None
        self.champion_version = None

        self.challenger_model = None
        self.challenger_version = None

        self.lock = threading.Lock()

        threading.Thread(target=self._watcher_loop, daemon=True).start()
        self._check_reload("champion")
        self._check_reload("challenger")

    # BACKGROUND WATCHER
    def _watcher_loop(self):
        while True:
            try:
                self._check_reload("champion")
                self._check_reload("challenger")
            except Exception as e:
                logger.error(f"[ModelManager] Error at watcher: {e}")
            time.sleep(self.poll_interval)

    # CHECK IF NEW VERSION EXISTS
    def _check_reload(self, alias: str):
        try:
            mv = self.client.get_model_version_by_alias(self.model_name, alias)
        except Exception:
            mv = None

        if mv is None:
            return

        version = int(mv.version)

        if alias == "champion" and version != self.champion_version:
            self._reload(alias, version)

        if alias == "challenger" and version != self.challenger_version:
            self._reload(alias, version)

    def _reload(self, alias: str, version: int):
        logger.info(f"[ModelManager] Reloading {alias} v{version}")
        with self.lock:
            uri = f"models:/{self.model_name}/{version}"
            model = load_model(uri, self.flavor)
            if alias == "champion":
                self.champion_model = model
                self.champion_version = version
            else:
                self.challenger_model = model
                self.challenger_version = version
        logger.info(f"[ModelManager] {alias.capitalize()} ready (v{version})")

    # PREDICT
    def champion_loaded(self) -> bool:
        return self.champion_model is not None

    def _predict_internal(self, model, df: pd.DataFrame) -> Tuple:
        """
        Supports predict_proba or predict. Returns (result, kind)
        where kind is 'proba' or 'label'.
        """
        if hasattr(model, "predict_proba"):
            return model.predict_proba(df), "proba"
        if hasattr(model, "predict"):
            return model.predict(df), "label"
        # MLflow pyfunc models expose predict
        return model.predict(df), "label"

    def predict(self, df: pd.DataFrame):
        """
        Routing logic:
        - champion_only: use champion
        - canary: pct_canary chance to use challenger, fallback to champion if missing
        - shadow: always champion for response; run challenger in background for metrics if present
        """
        with self.lock:
            champion = self.champion_model
            challenger = self.challenger_model

        if champion is None:
            raise RuntimeError("Champion model not loaded yet.")

        strategy = (self.traffic_strategy or "canary").lower()

        if strategy == "shadow" and challenger is not None:
            champion_pred = self._predict_internal(champion, df)
            shadow_ok = False
            try:
                _ = self._predict_internal(challenger, df)
                shadow_ok = True
            except Exception as e:
                logger.warning(f"[ModelManager] Shadow prediction failed: {e}")
            return champion_pred, "champion", shadow_ok

        if strategy in ("canary", "ab"):
            use_challenger = challenger is not None and random.random() < self.pct_canary
            if use_challenger:
                return self._predict_internal(challenger, df), "challenger", False

        # fallback champion_only
        return self._predict_internal(champion, df), "champion", False
