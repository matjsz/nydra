import os
from typing import Optional


def download_hf_model(repo_id: str, revision: Optional[str] = None, local_dir: str = "./hf_models"):
    """
    Downloads a HuggingFace repo to a local directory.
    Requires huggingface-hub extra.
    """
    try:
        from huggingface_hub import snapshot_download  # type: ignore
    except ImportError as e:
        raise ImportError("Install extra [huggingface] to use download_hf_model") from e
    return snapshot_download(repo_id=repo_id, revision=revision, local_dir=local_dir)


def export_ultralytics_model(weights_path: str, export_format: str = "onnx"):
    """
    Exports an Ultralytics YOLO model to the chosen format.
    Requires ultralytics extra.
    """
    try:
        from ultralytics import YOLO  # type: ignore
    except ImportError as e:
        raise ImportError("Install extra [ultralytics] to use export_ultralytics_model") from e
    model = YOLO(weights_path)
    return model.export(format=export_format)


def run_duckdb_query(query: str, db_path: str = ":memory:"):
    try:
        import duckdb  # type: ignore
    except ImportError as e:
        raise ImportError("Install extra [duckdb] to use run_duckdb_query") from e
    con = duckdb.connect(db_path)
    return con.execute(query).fetchdf()


def fetch_snowflake(query: str, **conn_kwargs):
    try:
        import snowflake.connector  # type: ignore
    except ImportError as e:
        raise ImportError("Install extra [snowflake] to use fetch_snowflake") from e
    conn = snowflake.connector.connect(**conn_kwargs)
    cur = conn.cursor()
    cur.execute(query)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def fetch_bigquery(query: str, project_id: Optional[str] = None):
    try:
        from google.cloud import bigquery  # type: ignore
    except ImportError as e:
        raise ImportError("Install extra [bigquery] to use fetch_bigquery") from e
    client = bigquery.Client(project=project_id)
    job = client.query(query)
    return job.result().to_dataframe()
