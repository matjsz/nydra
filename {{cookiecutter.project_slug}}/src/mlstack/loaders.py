import mlflow.pyfunc
import mlflow.sklearn


def _require(extra: str, import_func):
    try:
        return import_func()
    except Exception as e:
        raise ImportError(
            f"Model flavor requires optional dependency; install extra [{extra}]."
        ) from e


def load_model(uri: str, flavor: str):
    """
    Loads a model given a model registry URI and flavor.
    Defaults to mlflow.pyfunc which supports most frameworks that log to MLflow.
    """
    flavor = (flavor or "mlflow_pyfunc").lower()

    if flavor == "mlflow_sklearn":
        return mlflow.sklearn.load_model(uri)

    if flavor == "mlflow_pytorch":
        mlflow_pytorch = _require("torch", lambda: __import__("mlflow.pytorch", fromlist=["pytorch"]))
        return mlflow_pytorch.load_model(uri)

    if flavor == "mlflow_tensorflow":
        mlflow_tf = _require("tensorflow", lambda: __import__("mlflow.tensorflow", fromlist=["tensorflow"]))
        return mlflow_tf.load_model(uri)

    if flavor == "mlflow_transformers":
        mlflow_tx = _require("transformers", lambda: __import__("mlflow.transformers", fromlist=["transformers"]))
        return mlflow_tx.load_model(uri)

    # Default
    return mlflow.pyfunc.load_model(uri)
