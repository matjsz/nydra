import os
from loguru import logger


def load_vault_env():
    """
    Optionally pull secrets from Vault and set them as environment variables.
    Requires hvac and VAULT_* env vars.
    """
    if os.getenv("VAULT_ENABLED", "false").lower() != "true":
        return
    try:
        import hvac  # type: ignore
    except ImportError as exc:
        raise RuntimeError("VAULT_ENABLED=true but hvac is not installed (use extra [vault]).") from exc

    addr = os.getenv("VAULT_ADDR")
    token = os.getenv("VAULT_TOKEN")
    token_file = os.getenv("VAULT_TOKEN_FILE")
    namespace = os.getenv("VAULT_NAMESPACE")
    mount = os.getenv("VAULT_KV_MOUNT", "secret")
    path = os.getenv("VAULT_KV_PATH", "app")

    if not addr:
        raise RuntimeError("VAULT_ENABLED=true but VAULT_ADDR is not set.")

    if not token and token_file:
        with open(token_file, "r", encoding="utf-8") as f:
            token = f.read().strip()
    if not token:
        raise RuntimeError("VAULT_ENABLED=true but VAULT_TOKEN or VAULT_TOKEN_FILE not set.")

    client = hvac.Client(url=addr, token=token, namespace=namespace)
    if not client.is_authenticated():
        raise RuntimeError("Vault authentication failed.")

    logger.info(f"[vault] Fetching secrets from mount={mount}, path={path}")
    secret = client.secrets.kv.v2.read_secret_version(path=path, mount_point=mount)
    data = secret["data"]["data"]
    for k, v in data.items():
        os.environ.setdefault(k, str(v))
