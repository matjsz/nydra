import os
from datetime import datetime

import mlflow
import pandas as pd
from src.api.utils.contracts import (
    SCHEMA_VERSION as INFERENCE_SCHEMA_VERSION,
    validate_training_df,
)
from dotenv import load_dotenv
from metaflow import FlowSpec, Parameter, step
from mlflow.tracking import MlflowClient
from sklearn.datasets import make_classification
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

load_dotenv()


class TrainFlow(FlowSpec):
    """
    Minimal Metaflow pipeline that trains a binary classifier and registers
    it in MLflow Model Registry under the provided model name.
    """

    model_name = Parameter("model_name", default=os.getenv("MODEL_NAME", "my_model"))
    schema_version = Parameter(
        "schema_version", default=os.getenv("TRAINING_SCHEMA_VERSION", "v1")
    )
    experiment_name = Parameter(
        "experiment_name", default=os.getenv("MLFLOW_EXPERIMENT_NAME", "ml_demo")
    )
    register_model = Parameter("register_model", default=True, type=bool)

    @step
    def start(self):
        self.tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
        mlflow.set_tracking_uri(self.tracking_uri)
        mlflow.set_experiment(self.experiment_name)
        if INFERENCE_SCHEMA_VERSION != self.schema_version:
            raise RuntimeError(
                f"Inference schema ({INFERENCE_SCHEMA_VERSION}) does not match training schema ({self.schema_version})."
                " Align schema versions before training."
            )
        self.next(self.prepare_data)

    @step
    def prepare_data(self):
        # small synthetic dataset for the template.
        X, y = make_classification(
            n_samples=2_000,
            n_features=3,
            n_informative=3,
            n_redundant=0,
            random_state=42,
        )

        self.df = pd.DataFrame(X, columns=[f"f{i}" for i in range(X.shape[1])])
        self.df["target"] = y
        self.df = validate_training_df(self.df)
        self.next(self.train_model)

    @step
    def train_model(self):
        X = self.df[[c for c in self.df.columns if c.startswith("f")]]
        y = self.df["target"]

        X_train, X_val, y_train, y_val = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )

        model = LogisticRegression(max_iter=200)

        with mlflow.start_run() as run:
            mlflow.log_params(
                {
                    "model": "logistic_regression",
                    "solver": model.solver,
                    "timestamp": datetime.utcnow().isoformat(),
                    "schema_version": self.schema_version,
                }
            )

            model.fit(X_train, y_train)

            val_proba = model.predict_proba(X_val)[:, 1]
            auc = roc_auc_score(y_val, val_proba)
            mlflow.log_metric("val_auc", auc)

            baseline_stats = {}
            for col in ["f0", "f1", "f2"]:
                baseline_stats[col] = {
                    "mean": float(X_train[col].mean()),
                    "std": float(X_train[col].std()),
                    "p50": float(X_train[col].quantile(0.5)),
                    "p95": float(X_train[col].quantile(0.95)),
                }
            mlflow.log_dict(baseline_stats, artifact_file="baseline_stats.json")
            mlflow.log_text(self.schema_version, artifact_file="schema_version.txt")

            mlflow.sklearn.log_model(model, artifact_path="model")
            self.run_id = run.info.run_id

        self.model = model
        self.auc = auc

        self.choice = "register_model_step" if self.register_model else "end"

        if not self.register_model:
            self.registered_version = None

        self.next(
            {"register_model_step": self.register_model_step, "end": self.end},
            condition="choice",
        )

    @step
    def register_model_step(self):
        client = MlflowClient(tracking_uri=self.tracking_uri)
        result = mlflow.register_model(
            model_uri=f"runs:/{self.run_id}/model",
            name=self.model_name,
        )

        # if no aliases are set, default to challenger for safe rollout.
        try:
            client.get_model_version_by_alias(self.model_name, "champion")
            alias_missing = False
        except Exception:
            alias_missing = True

        try:
            client.get_model_version_by_alias(self.model_name, "challenger")
            challenger_missing = False
        except Exception:
            challenger_missing = True

        if alias_missing:
            client.set_registered_model_alias(
                self.model_name, result.version, "champion"
            )
        elif challenger_missing:
            client.set_registered_model_alias(
                self.model_name, result.version, "challenger"
            )

        self.registered_version = result.version
        self.next(self.end)

    @step
    def end(self):
        print(
            f"Finished training. Run: {self.run_id}, "
            f"version: {self.registered_version}, val_auc={self.auc:.4f}"
        )


if __name__ == "__main__":
    TrainFlow()
