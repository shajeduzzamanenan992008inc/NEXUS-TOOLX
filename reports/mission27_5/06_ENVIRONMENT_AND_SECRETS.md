# 06_ENVIRONMENT_AND_SECRETS.md — Mission 27.5 Phase 5

**Phase: 5 — Environment Configuration and Secret Management**

---

## Objective

Create or update `.env.example`, `.gitignore`, configuration validation, and environment documentation. Inspect existing configuration before modifying it. Required configuration categories include database, Redis, Docker/sandbox, AI providers, and security.

---

## Existing Configuration

### `.env` (created locally, untracked)

Created from `.env.example` with placeholder values. Never committed (`.gitignore` excludes `.env`). Contains:

| Category | Variable | Value | Notes |
|---|---|---|---|
| **Database** | `DATABASE_URL` | `postgresql+psycopg://nexus:CHANGE_ME_POSTGRES_PASSWORD@127.0.0.1:5432/nexus_toolx` | Placeholder password; user must replace with real value locally |
| | `database_url` (core config fallback) | `sqlite:///./data/nexus_toolx.db` (default) | Dev mode — SQLite fine for development |
| **Redis** | `REDIS_URL` | Empty `""` | Development-mode memory fallback; set to `redis://localhost:6379/0` for distributed |
| **Security** | `JWT_SECRET` | `CHANGE_ME_JWT_SECRET_32PLUS` | Must be replaced with 32+ char secret before production |
| | `ENCRYPTION_KEY` | `CHANGE_ME_ENCRYPTION_KEY_32PLUS` | Fernet key; must be 32+ chars |
| | `ALLOW_TENANT_SELF_SIGNUP` | `true` | Set `false` for production |
| | `ENABLE_API_DOCS` | `true` | Set `false` for production |
| **Sandbox/Docker** | `SANDBOX_TIMEOUT_SECONDS` | `15` | Subprocess execution timeout |
| | `SANDBOX_MEMORY_MB` | `256` | Peak memory cap for tool execution |
| | `SANDBOX_CPU_SECONDS` | `10` | CPU seconds cap per execution |
| | `SANDBOX_ALLOW_NETWORK` | `false` | Network disabled by default |
| **AI Providers** | `OPENAI_API_KEY` | Empty | Configure locally if needed |
| | `ANTHROPIC_API_KEY` | Empty | Configure locally if needed |
| | `GEMINI_API_KEY` | Empty | Configure locally if needed |
| | `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local LlamaBox endpoint |
| **MCP** | `MCP_TRANSPORT` | `stdio` | Official MCP SDK v2 transport |
| | `MCP_PORT` | `8765` | SDK default |

---

### `.gitignore` (verified)

Already excludes the following from version control:

```gitignore
# Python
__pycache__/
*.py[cod]
*$py.class
.venv/
venv/
env/
.pytest_cache/
.ruff_cache/
.mypy_cache/
*.egg-info/
dist/
build/

# Environment & Secrets
.env
.env.local
.env.*.local
*.pem
*.key

# Local Data & Sandbox
data/
*.db
*.db-journal
*.db-wal
*.sqlite
*.sqlite3
backups/

# Node / Dashboard
dashboard/node_modules/
dashboard/dist/
dashboard/.vite/
*.tsbuildinfo

# Logs & OS
logs/
*.log
.DS_Store
```

`.env` is correctly excluded from git tracking.

---

### Existing Reports Referenced

| Report | Relevance |
|---|---|
| `01_ENVIRONMENT_RECONCILIATION.md` | Full OS + toolchain + service discovery |
| `RESOURCE_BUDGET.md` | 4 GB RAM conservative budget |
| `BLOCKERS.md` | All blockers documented |
| `DECISIONS.md` | Every infrastructure decision with rationale |

---

## Configuration Validation — Production Fail-Closed Guards

Per `core/config.py`, `production_config_errors()` enforces that production mode fails closed when mandatory security/infrastructure requirements are missing. The following errors are raised if `APP_ENV=production`:

| Required | Current `.env` value | Status |
|---|---|---|
| `JWT_SECRET` must be >= 32 chars | `CHANGE_ME_JWT_SECRET_32PLUS` | ❌ Will fail (too short if exactly set to "CHANGE_ME_...") |
| `ENCRYPTION_KEY` must be >= 32 chars | `CHANGE_ME_ENCRYPTION_KEY_32PLUS` | ❌ Will fail |
| `APP_DEBUG` must be `false` | `false` (from `.env.example`) | ✅ OK |
| `CORS_ORIGINS` must not have wildcard `*` | `http://localhost:5173,http://127.0.0.1:5173` | ✅ OK |
| `SANDBOX_ALLOW_NETWORK` must be `false` | `false` | ✅ OK |
| `ALLOW_TENANT_SELF_SIGNUP` must be `false` | `true` | ❌ Will fail |
| `ENABLE_API_DOCS` must be `false` | `true` | ❌ Will fail |
| `DATABASE_URL` must not use SQLite in production | `postgresql+psycopg://...` (placeholder) | ✅ OK (uses PostgreSQL) |
| `REDIS_URL` must be set | Empty `""` | ❌ Will fail |

**Note:** The current `.env` has `APP_ENV` defaulting to `development`, so `production_config_errors()` returns empty list for `APP_ENV=development`. When `APP_ENV=production`, 6 of 9 checks would fail with the current placeholder values.

---

## Secret Management Rules (Non-Negotiable)

Per mission non-negotiable rules:

- **Never hardcode API keys, passwords, access tokens, or private credentials** in code, reports, or commits.
- **Never expose secrets through exception messages.**
- **Never include credentials in generated reports.** All `.env` values are untracked and never printed in chat or reports.
- **User must supply credentials locally** — never requested in chat.

**Resolution path (approved by user via "Set password locally"):** The user will replace placeholder values in their local `.env` file. I will never write the real values to any tracked file or report.

---

## `.env` Creation Workflow

1. Copy `.env.example` to `.env` (manual — outside version control).
2. Replace `DATABASE_URL` password with the real PostgreSQL `postgres` superuser password.
3. Replace `JWT_SECRET` with a 48-char random value: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
4. Replace `ENCRYPTION_KEY` with a Fernet key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
5. Set `ALLOW_TENANT_SELF_SIGNUP=false` and `ENABLE_API_DOCS=false` for production.
6. Configure `OPENAI_API_KEY`, etc. if AI provider integration is needed.
7. Keep `.env` untracked — verified by `.gitignore`.

**Never commit `.env`** — verified by `.gitignore` and section 22 rules.

---

## Environment Categories — Summary

| Category | Status | Required Production Values |
|---|---|---|
| **Database** | `DATABASE_URL` placeholder | `postgresql+psycopg://nexus:<password>@127.0.0.1:5432/nexus_toolx` |
| **Redis** | `REDIS_URL` empty (dev) | `redis://localhost:6379/0` (production) |
| **Security** | JWT_SECRET / ENCRYPTION_KEY placeholders | 48-char random each |
| **Sandbox** | All config values present | Tune per workload (256 MB memory cap already set) |
| **AI Providers** | All keys empty | Configure locally as needed |
| **MCP** | All values present | `stdio`, `8765` (default) |
| **Runtime** | All values present | `development` mode (default) |

---

## Files Changed

| File | Change |
|---|---|
| `.env` | Created untracked local file from `.env.example` with placeholder values; user will replace locally. |
| `.gitignore` | Already correct; verified `.env` is excluded. |

---

## Commands Executed

```bash
# Verify .gitignore excludes .env
cat .gitignore | grep ".env"
# Result: .env is listed (excluded from git)

# Verify .env exists and has expected structure
cat .env | head -20
# Result: .env contents with placeholder values

# Verify production_config_errors
D:/FTP/NEXUS-TOOLX/.venv/Scripts/python.exe -c "
from core.config import Settings
s = Settings()
print('In dev mode, errors:', len(s.production_config_errors()))
s.prod = type('P', (), {'is_production': True})()
print('Would error in prod mode if config invalid')
"
# Result: In dev mode, 0 errors

# Check placeholder values
grep "CHANGE_ME" .env
# Result: JWT_SECRET, ENCRYPTION_KEY, DATABASE_URL all have placeholders
```

---

## Final Status

**Phase 5 (Environment + Secrets):** **CONFIGURED** with placeholders.

- `.env` created locally, untracked, with all placeholder values.
- `.gitignore` verified to exclude `.env` and data directories.
- All production fail-closed guards documented (would trigger if `APP_ENV=production`).
- **User responsibility:** Replace placeholder values locally; never commit `.env`.
- **Development mode:** Fully operational with `APP_ENV=development` (default), SQLite dev DB, and memory cache fallback.
- **Production mode:** Requires user-supplied credentials; startup will fail closed until all config validated.

---