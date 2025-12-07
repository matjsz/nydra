import os
import tempfile
from datetime import datetime

import pandas as pd
from dotenv import load_dotenv
from metaflow import FlowSpec, Parameter, step

load_dotenv()


class FeatureFlow(FlowSpec):
    """
    Simple feature pipeline:
    - generate synthetic features
    - write Parquet to local/MinIO (via MLFLOW_ARTIFACT_ROOT or a provided path)
    - optional push to Redis as an online store demo
    """

    feature_version = Parameter("feature_version", default="v1")
    output_path = Parameter("output_path", default=None)  # if None, use ./data/features
    push_redis = Parameter("push_redis", default=False, type=bool)
    redis_prefix = Parameter("redis_prefix", default="features")

    @step
    def start(self):
        self.now = datetime.utcnow().isoformat()
        self.next(self.build_features)

    @step
    def build_features(self):
        # synthetic feature table
        df = pd.DataFrame(
            {
                "entity_id": range(1, 101),
                "f0": pd.Series(range(1, 101)).astype(float),
                "f1": pd.Series(range(1, 101)).astype(float) * 0.1,
                "version": self.feature_version,
                "created_at": self.now,
            }
        )
        self.df = df
        self.next(self.write_parquet)

    @step
    def write_parquet(self):
        base = self.output_path or "./data/features"
        os.makedirs(base, exist_ok=True)
        dest = os.path.join(base, f"features_{self.feature_version}.parquet")
        self.df.to_parquet(dest, index=False)
        self.parquet_path = dest
        self.next(self.push_online)

    @step
    def push_online(self):
        if not self.push_redis:
            self.next(self.end)
            return

        try:
            import redis  # type: ignore
        except ImportError:
            raise RuntimeError("Redis extra not installed. Use uv sync --extra redis")

        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        r = redis.Redis.from_url(redis_url)
        pipe = r.pipeline()
        for _, row in self.df.iterrows():
            key = f"{self.redis_prefix}:{int(row['entity_id'])}:{self.feature_version}"
            pipe.hset(
                key,
                mapping={
                    "f0": row["f0"],
                    "f1": row["f1"],
                    "created_at": row["created_at"],
                },
            )
        pipe.execute()
        self.next(self.end)

    @step
    def end(self):
        print(f"Feature Parquet written to: {self.parquet_path}")
        if self.push_redis:
            print("Features pushed to Redis.")


if __name__ == "__main__":
    FeatureFlow()
