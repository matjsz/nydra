from pydantic import BaseModel
from typing import List, Optional


class ModelInput(BaseModel):
    f0: float
    f1: float
    f2: float


class ModelBatchInput(BaseModel):
    instances: List[ModelInput]


class ModelPrediction(BaseModel):
    class_id: int
    proba: Optional[float] = None
