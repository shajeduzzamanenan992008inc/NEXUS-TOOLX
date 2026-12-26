# Mission 25.1 — Production Configuration & Secret Management

## Implemented configuration system
`core/config.py` (`Settings`, pydantic-settings, `.env` + environment):
- Environments: `APP_ENV=development|testing|staging|production` (case-insensitive; `is_production` true only for `production`).
- New/hardened settings:
  - `encryption_key_previous` — decrypt-only rotation fallback.
  - `allow_tenant_self_signup` (default `true`; production must be `false`).
  - `enable_api_docs` (default `true`; production must be `false`).
  - `backup_dir` (default `./backups`).
  - `mcp_host` (`127.0.0.1`), `mcp_port` (`8765`).
- `production_config_errors()` returns blocking errors when `APP_ENV=production`:
  1. `JWT_SECRET` not explicitly supplied (not in `model_fields_set`), <32 chars, or contains `CHANGE_ME`.
  2. `ENCRYPTION_KEY` empty, <32 chars, or contains `CHANGE_ME`.
  3. `APP_DEBUG=true`.
  4. `CORS_ORIGINS` contains `*`.
  5. `SANDBOX_ALLOW_NETWORK=true`.
  6. `ALLOW_TENANT_SELF_SIGNUP=true`.
  7. `ENABLE_API_DOCS=true`.
- `api/app.py::_lifespan` raises `RuntimeError("Unsafe production configuration: ...")` before serving if any error exists, so the API refuses to start with unsafe production settings.
- `validate_production_safety()` remains for integration-audit warnings; adds warnings for SQLite in production and missing Redis. Public `/health` hides detailed production warnings (returns `[]` in production); authenticated `/diagnostics` retains component warnings.
- API docs routes (`/docs`, `/redoc`, `/openapi.json`) disabled in production; SPA catch-all returns 404 for those paths when disabled.
- Default `JWT_SECRET` is random per process only in development; production requires explicit secret, so tokens do not silently invalidate on restart.

## `.env.example`
- Removed invalid `[TEMPLATE]` first line.
- Documents development defaults and production requirements, generation commands for JWT/Fernet keys, new settings, MCP host/port/path, release provenance, provider keys (empty), Redis optional, SQLite/PostgreSQL URL examples.
- Contains only placeholders (`CHANGE_ME...`) — no real secrets. Copying it unchanged into production will fail startup by design because placeholders trigger `CHANGE_ME` validation and flags.

## Environment separation
- Development/tests: SQLite, memory cache, docs enabled, self-signup enabled, random/stable test secrets via tests.
- Staging/production: separate `.env`/secret store, PostgreSQL, Redis recommended, explicit CORS origin, API docs off, self-signup off, separate encryption keys and provider credentials. Procedures in `docs/deployment.md` §4 and `docs/operations.md` §6.

## Security verification (actual tests)
`tests/test_mission24_security_and_release.py`:
- `test_production_configuration_validation_and_tenant_signup_guard` — **PASS**: unsafe settings produce all 7 expected errors; safe settings produce `[]`; production + `ALLOW_TENANT_SELF_SIGNUP=false` blocks new tenant registration with `AuthorizationError`.
- `test_credential_key_rotation_and_invalid_ciphertext` — **PASS**: encrypt with key1, rotate to key2 with `ENCRYPTION_KEY_PREVIOUS=key1`, old decrypts, new encrypts with key2, removing previous key fails safely, malformed/tampered tokens raise `SecurityViolationError`.

## Secret handling audit
- No `.env` exists in the workspace; no provider keys in env; `.env*` (except `.env.example`) excluded by `.gitignore` and `.dockerignore`.
- Provider keys read from env vars only; never returned by `/models`; logs redact `password`, `secret`, `api_key`, `token`, `authorization`, `credential`, `encryption_key`.
- MCP credentials and `stdio_env` values encrypted at rest with Fernet; serialization returns `has_credential` only.
- No secrets added to Dockerfile, compose, render, CI, or docs (only `${VAR:?}` placeholders / generated values).
- `.dockerignore` excludes `.env*` (except `.env.example`), `data`, `backups`, `scripts`, vendored trees; `.env` is not copied into images.

## Status
**PASS** for configuration validation, `.env.example`, and tested secret handling.
**BLOCKED** for real secret-store integration (no Vault/SSM/Doppler configured) and staging/production env separation runtime verification (no staging host).
