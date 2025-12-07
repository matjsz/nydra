## Secrets and key rotation

### API keys
- Keys are hashed in the auth DB. To rotate/reissue, use `/auth/key` to create new keys and deactivate old ones (`KeyStore.deactivate_key`). Consider timeboxing validity and expiring dormant keys.
- Default TTLs and grace windows can be enforced via `KEY_DEFAULT_TTL_DAYS` and `KEY_ROTATION_GRACE_DAYS`. Rotation carries forward `expires_at` when unspecified.
- A scheduled Metaflow job (`src/flows/key_maintenance.py`) can deactivate expired keys and email owners ahead of expiry (configure `SMTP_*` + `KEY_NOTIFY_DAYS`). The email subject is `{PROJECT_NAME} - API Key Near Expiration Date`.
- An always-on Key Manager can run inside the API process (`ENABLE_KEY_MANAGER=true`) to warn/notify when keys are expiring. It emits Prometheus gauges (`ml_api_keys_*`) and can notify owners via SMTP; optional Redis locking avoids duplicate notifications across replicas.
- Auditing is logged for create/rotate/deactivate/list operations; Prometheus counters export per-role and per-key usage metrics.

### DB credentials / AUTH_DB_URL
- Keep in secrets; rotate by updating the secret and restarting pods. Prefer managed credentials or Vault-issued dynamic creds where possible.

### KMS integration
- For APP_KEY/API key issuance automation, pull secrets from a KMS/secret manager at startup or sidecar. Avoid baking secrets into images or repos.
