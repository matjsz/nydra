import pandas as pd
import pytest

from src.api.utils.contracts import validate_inference_df


def test_inference_contract_passes_valid_df():
    df = pd.DataFrame({"f0": [0.1, 0.2], "f1": [0.3, 0.4], "f2": [0.5, 0.6]})
    validated = validate_inference_df(df)
    assert not validated.empty
    assert list(validated.columns) == ["f0", "f1", "f2"]


def test_inference_contract_rejects_missing_column():
    df = pd.DataFrame({"f0": [0.1, 0.2], "f1": [0.3, 0.4]})
    with pytest.raises(Exception):
        validate_inference_df(df)
