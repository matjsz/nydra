import json
import os
import tempfile

import mlflow
import pandas as pd
from dotenv import load_dotenv
from metaflow import FlowSpec, Parameter, step
from mlflow.tracking import MlflowClient
from scipy import stats

load_dotenv()


class DriftFlow(FlowSpec):
    """
    Checks simple data drift against baseline stats logged by training.
    Uses mean/std shift and KS statistic to flag drift; extend as needed.
    """

    model_name = Parameter("model_name", default=os.getenv("MODEL_NAME", "my_model"))
    dataset_path = Parameter(
        "dataset_path", default=None
    )  # optional CSV with column f0
    experiment_name = Parameter(
        "experiment_name", default=os.getenv("MLFLOW_EXPERIMENT_NAME", "ml_demo")
    )

    @step
    def start(self):
        self.tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
        mlflow.set_tracking_uri(self.tracking_uri)
        mlflow.set_experiment(self.experiment_name)
        self.client = MlflowClient(tracking_uri=self.tracking_uri)
        self.next(self.load_baseline)

    @step
    def load_baseline(self):
        try:
            mv = self.client.get_model_version_by_alias(self.model_name, "champion")
        except Exception as e:
            raise RuntimeError(
                "Champion alias not set; cannot fetch baseline stats."
            ) from e

        self.run_id = mv.run_id
        with tempfile.TemporaryDirectory() as td:
            path = self.client.download_artifacts(
                self.run_id, "baseline_stats.json", dst_path=td
            )
            with open(path) as f:
                self.baseline = json.load(f)
        # uses primary feature f0 for simple drift demo
        if "f0" in self.baseline:
            self.baseline_feature = self.baseline["f0"]
        else:
            # backward compatibility with flat baseline
            self.baseline_feature = self.baseline
        self.next(self.load_current)

    @step
    def load_current(self):
        if self.dataset_path:
            df = pd.read_csv(self.dataset_path)
        else:
            # synthetic sample slightly shifted for demo purposes
            df = pd.DataFrame(
                {
                    "f0": stats.norm.rvs(
                        loc=self.baseline_feature["mean"] + 0.1,
                        scale=self.baseline_feature["std"],
                        size=500,
                    )
                }
            )
        self.current = df
        self.next(self.compute_drift)

    @step
    def compute_drift(self):
        mean_shift = abs(self.current["f0"].mean() - self.baseline_feature["mean"])
        std_shift = abs(self.current["f0"].std() - self.baseline_feature["std"])
        ks_stat, ks_p = stats.ks_2samp(
            self.current["f0"],
            stats.norm.rvs(
                loc=self.baseline_feature["mean"],
                scale=self.baseline_feature["std"],
                size=len(self.current["f0"]),
            ),
        )

        threshold_mean = (
            3 * self.baseline_feature["std"] if self.baseline_feature["std"] else 0.1
        )
        drift_detected = mean_shift > threshold_mean or ks_p < 0.05

        with mlflow.start_run(run_name="drift-check") as run:
            mlflow.log_metric("drift_mean_shift", mean_shift)
            mlflow.log_metric("drift_std_shift", std_shift)
            mlflow.log_metric("drift_ks_stat", ks_stat)
            mlflow.log_metric("drift_ks_pvalue", ks_p)
            mlflow.log_param("drift_detected", drift_detected)
            mlflow.log_dict(
                {
                    "baseline": self.baseline,
                    "current_mean": float(self.current["f0"].mean()),
                    "current_std": float(self.current["f0"].std()),
                },
                artifact_file="drift_report.json",
            )

        self.drift_detected = drift_detected
        self.next(self.end)

    @step
    def end(self):
        print(f"Drift detected: {self.drift_detected}")


if __name__ == "__main__":
    DriftFlow()
