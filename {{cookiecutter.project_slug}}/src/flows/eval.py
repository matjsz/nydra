import json
import os
import tempfile

import mlflow
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from metaflow import FlowSpec, Parameter, step
from mlflow.tracking import MlflowClient
from sklearn.metrics import roc_auc_score, accuracy_score

load_dotenv()


class EvalFlow(FlowSpec):
    """
    Evaluates champion vs challenger on a holdout set and logs comparison.
    Blocks promotion if regression by setting a flag and exit code.
    """

    model_name = Parameter("model_name", default=os.getenv("MODEL_NAME", "my_model"))
    dataset_path = Parameter("dataset_path", default=None)  # CSV with columns f0,target
    experiment_name = Parameter(
        "experiment_name", default=os.getenv("MLFLOW_EXPERIMENT_NAME", "ml_demo")
    )
    min_auc_delta = Parameter("min_auc_delta", default=0.0, type=float)  # challenger - champion must be >=
    min_acc_delta = Parameter("min_acc_delta", default=0.0, type=float)

    @step
    def start(self):
        self.tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
        mlflow.set_tracking_uri(self.tracking_uri)
        mlflow.set_experiment(self.experiment_name)
        self.client = MlflowClient(tracking_uri=self.tracking_uri)
        self.next(self.load_models)

    @step
    def load_models(self):
        def load_alias(alias):
            try:
                mv = self.client.get_model_version_by_alias(self.model_name, alias)
                uri = f"models:/{self.model_name}/{mv.version}"
                return mlflow.pyfunc.load_model(uri), mv.version
            except Exception:
                return None, None

        self.champion, self.champion_version = load_alias("champion")
        self.challenger, self.challenger_version = load_alias("challenger")

        if self.champion is None:
            raise RuntimeError("Champion model not found.")

        if not self.dataset_path:
            raise RuntimeError("dataset_path is required for eval; provide a CSV with columns f0,target.")
        self.df = pd.read_csv(self.dataset_path)

        self.next(self.score_models)

    @step
    def score_models(self):
        X = self.df[["f0"]]
        y = self.df["target"]

        champ_pred = self.champion.predict(X)
        if hasattr(self.champion, "predict_proba"):
            champ_proba = self.champion.predict_proba(X)[:, 1]
        else:
            champ_proba = champ_pred

        if self.challenger:
            chal_pred = self.challenger.predict(X)
            chal_proba = (
                self.challenger.predict_proba(X)[:, 1]
                if hasattr(self.challenger, "predict_proba")
                else chal_pred
            )
        else:
            chal_pred = None
            chal_proba = None

        self.metrics = {
            "champion": {
                "accuracy": float(accuracy_score(y, champ_pred)),
                "auc": float(roc_auc_score(y, champ_proba)),
            }
        }

        if chal_pred is not None:
            self.metrics["challenger"] = {
                "accuracy": float(accuracy_score(y, chal_pred)),
                "auc": float(roc_auc_score(y, chal_proba)),
            }
            self.metrics["delta"] = {
                "accuracy": self.metrics["challenger"]["accuracy"] - self.metrics["champion"]["accuracy"],
                "auc": self.metrics["challenger"]["auc"] - self.metrics["champion"]["auc"],
            }
        else:
            self.metrics["challenger"] = None
            self.metrics["delta"] = None

        self.next(self.log_and_decide)

    @step
    def log_and_decide(self):
        report_md = self._render_report()
        report_html = f"<html><body><pre>{report_md}</pre></body></html>"

        with mlflow.start_run(run_name="eval-champion-vs-challenger") as run:
            mlflow.log_params(
                {
                    "champion_version": self.champion_version,
                    "challenger_version": self.challenger_version,
                    "min_auc_delta": self.min_auc_delta,
                    "min_acc_delta": self.min_acc_delta,
                    "dataset_path": self.dataset_path,
                }
            )
            if self.metrics["challenger"]:
                mlflow.log_metric("champion_auc", self.metrics["champion"]["auc"])
                mlflow.log_metric("challenger_auc", self.metrics["challenger"]["auc"])
                mlflow.log_metric("delta_auc", self.metrics["delta"]["auc"])
                mlflow.log_metric("champion_acc", self.metrics["champion"]["accuracy"])
                mlflow.log_metric("challenger_acc", self.metrics["challenger"]["accuracy"])
                mlflow.log_metric("delta_acc", self.metrics["delta"]["accuracy"])

            mlflow.log_text(json.dumps(self.metrics, indent=2), artifact_file="eval_report.json")
            mlflow.log_text(report_md, artifact_file="eval_report.md")
            mlflow.log_text(report_html, artifact_file="eval_report.html")

        self.eval_run_id = run.info.run_id

        if self.metrics["challenger"] is None:
            self.block_promotion = False
        else:
            delta_auc = self.metrics["delta"]["auc"]
            delta_acc = self.metrics["delta"]["accuracy"]
            self.block_promotion = delta_auc < self.min_auc_delta or delta_acc < self.min_acc_delta

        self.next(self.end)

    @step
    def end(self):
        if self.block_promotion:
            print("Regression detected; block promotion.")
            raise SystemExit(1)
        print("Evaluation passed; promotion allowed.")

    def _render_report(self) -> str:
        lines = ["# Evaluation Report", ""]
        lines.append(f"- Model: {self.model_name}")
        lines.append(f"- Champion version: {self.champion_version}")
        lines.append(f"- Challenger version: {self.challenger_version}")
        lines.append("")
        lines.append("## Metrics")
        lines.append(f"- Champion AUC: {self.metrics['champion']['auc']:.4f}")
        if self.metrics["challenger"]:
            lines.append(f"- Challenger AUC: {self.metrics['challenger']['auc']:.4f}")
            lines.append(f"- Delta AUC: {self.metrics['delta']['auc']:.4f}")
        else:
            lines.append("- Challenger: not available")
        return "\n".join(lines)


if __name__ == "__main__":
    EvalFlow()
