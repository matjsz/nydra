import os
from typing import List

import pandas as pd
from pydantic import BaseModel, ValidationError

SCHEMA_VERSION = os.getenv("INFERENCE_SCHEMA_VERSION", "v1")
EXPECTED_TRAINING_SCHEMA_VERSION = os.getenv(
    "EXPECTED_TRAINING_SCHEMA_VERSION", os.getenv("TRAINING_SCHEMA_VERSION", SCHEMA_VERSION)
)
ENABLE_CONTRACTS = os.getenv("ENABLE_INFERENCE_CONTRACTS", "true").lower() == "true"


class InferenceRecord(BaseModel):
    f0: float
    f1: float
    f2: float


class TrainingRecord(InferenceRecord):
    target: int


def _validate_records(records: List[dict], model: type[BaseModel]) -> pd.DataFrame:
    validated = []
    for r in records:
        obj = model.model_validate(r)
        validated.append(obj.model_dump())
    return pd.DataFrame(validated)


def validate_inference_df(df: pd.DataFrame) -> pd.DataFrame:
    if not ENABLE_CONTRACTS:
        return df
    if EXPECTED_TRAINING_SCHEMA_VERSION and EXPECTED_TRAINING_SCHEMA_VERSION != SCHEMA_VERSION:
        raise ValueError(
            f"Inference schema version {SCHEMA_VERSION} does not match expected training schema {EXPECTED_TRAINING_SCHEMA_VERSION}"
        )
    missing = [c for c in ["f0", "f1", "f2"] if c not in df.columns]
    if missing:
        raise ValueError(f"Missing inference columns: {missing}")
    try:
        return _validate_records(df[["f0", "f1", "f2"]].to_dict(orient="records"), InferenceRecord)
    except ValidationError as e:
        raise ValueError(f"Inference data failed validation: {e}") from e


def validate_training_df(df: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in ["f0", "f1", "f2", "target"] if c not in df.columns]
    if missing:
        raise ValueError(f"Missing training columns: {missing}")
    try:
        return _validate_records(df[["f0", "f1", "f2", "target"]].to_dict(orient="records"), TrainingRecord)
    except ValidationError as e:
        raise ValueError(f"Training data failed validation: {e}") from e
