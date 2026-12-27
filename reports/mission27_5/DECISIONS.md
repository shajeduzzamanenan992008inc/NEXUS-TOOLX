# Decisions.md — Mission 27.5

**Objective:** Document all significant infrastructure and architecture decisions made during Mission 27.5, with rationale and alternatives considered.

---

## 1. Docker Desktop — Not Installed (Native Infrastructure Selected)

| Decision | Rationale |
|---|---|
| Do NOT install Docker Desktop on this Windows 10 Pro system | Virtualization (VT-x/AMD-V) is disabled in BIOS firmware (Insyde F.14, 2014-era HP 14 Notebook). Docker Desktop on Windows requires WSL 2 + virtualization. |
| Do NOT enable virtualization features in BIOS | Per mission non-negotiable rule: "Never make BIOS changes or delete existing data without approval." BIOS changes require user approval and system reboot. |
| Do NOT install WSL 2 | Requires virtualization; unnecessary overhead for this system's 4 GB RAM constraint. |

**Alternative considered:** Remote Docker host (cloud VM, Codespaces) — deferred pending user decision.

---

## 2. PostgreSQL — Native 18.7 Installation Used

| Decision | Rationale |
|---|---|
| Use existing native PostgreSQL 18.7 instead of Docker-based `pgvector/pg16` | PostgreSQL was pre-installed on this system (installed 2026-11-16). Per mission rule: "If an existing PostgreSQL server is found, investigate it before attempting a new installation." |
| Do NOT replace with Docker-based PostgreSQL | Docker unavailable; would duplicate existing working installation unnecessarily. |
| Use scram-sha-256 authentication (existing) | Respect existing configuration; password not recoverable — user must supply locally. |

**Alternative considered:** Fresh PostgreSQL installation — skipped per "investigate before new installation" rule.

---

## 3. Redis — Memory-Fallback Path

| Decision | Rationale |
|---|---|
| Use process-local memory cache when Redis unavailable | `REDIS_URL=` (empty) in `.env` → `CacheBackend` reports `backend: "memory"`, `distributed: false`. Explicitly labeled, no false "distributed healthy" claims. |
| Do NOT install unsupported native Windows Redis builds | Per execution directive: "On Windows, use an officially supported Linux/WSL2 or Docker-based route where appropriate." None of these are viable on this system (virtualization disabled, 4 GB RAM). |
| Do NOT claim distributed coordination | `check_health()` explicitly returns `distributed: False`; no fabricated success indicators. |

**Alternative considered:** Chocolatey install (requires admin), Docker/WSL (virtualization disabled), Memurai (not found) — all blocked.

---

## 4. RAM Constraints — 4 GB Total, 364 MB Available

| Decision | Rationale |
|---|---|
| Conserve Windows OS stability as highest priority | Only 364 MB available after OS + system processes. Running multiple services concurrently would risk OOM or instability. |
| Single-service-at-a-time deployment | Run one infrastructure service at a time (e.g., PostgreSQL only, then application only). |
| Resource limits in code/config | Enforced via `core/config.py` sandbox limits, SQLAlchemy pool sizes, tool_max_* upload limits. |
| Development mode with SQLite/memory cache supported | `APP_ENV=development` (default) + `REDIS_URL=` allows full application operation without distributed services. |

**Alternative considered:** Purchase/upgrade hardware — deferred; mission must proceed on this system.

---

## 5. User Credentials — Not in Chat or Reports

| Decision | Rationale |
|---|---|
| Never include passwords, API keys, or private connection strings in chat output or generated reports | Per mission non-negotiable rule #7: "Never hardcode API keys, passwords, access tokens, or private credentials." Per rule #6: "Never expose credentials in terminal output, logs, reports, commits, or GitHub." |
| User supplies PostgreSQL password locally in `.env` | The `.env` file is untracked (`gitignore`) and never committed. User pastes credentials themselves outside of chat. |

**Alternative considered:** Assistant requesting password in chat — rejected per rules #6 and #7.

---

## 6. Phase Ordering — Infrastructure-First, Then Integration

| Decision | Rationale |
|---|---|
| Proceed Phase 0 → 1 → 2 → 3 → 4 → 5 before application integration | Per mission section 23: "Prioritize infrastructure provisioning before broad application refactoring." After each phase: verify, record evidence, update BLOCKERS.md, continue to next independent phase. |
| Do NOT stop after Docker installation | Per section 24: "Do not stop after Docker installation. Do not stop after PostgreSQL installation. Do not stop after all services report healthy. Continue through actual application integration and end-to-end verification." |
| Do NOT mark VERIFIED based only on successful installation | Per section 21: "Never mark a component VERIFIED based only on successful installation." Verification requires actual testing of functionality. |

---

## 7. Production Certification — Conditional

| Decision | Rationale |
|---|---|
| Full production certification NOT justified at this time | Multiple mandatory requirements remain BLOCKED: Docker Desktop, Redis installation, PostgreSQL credentials, virtualization enablement. |
| Conditional/blocked certification appropriate | Per section 23: "If a mandatory requirement remains blocked, issue a CONDITIONAL or BLOCKED certification instead of claiming full completion." |
| Development mode fully operational | With `APP_ENV=development`, `REDIS_URL=`, and SQLite/memory fallbacks, the application runs end-to-end in dev mode on this system. |

---

## Summary of Decisions

| # | Decision Area | Choice | Why |
|---|---|---|---|
| 1 | Docker Desktop | Blocked | Virtualization disabled; 4 GB RAM insufficient |
| 2 | PostgreSQL server | Use native 18.7 | Already installed; per rule "investigate before new installation" |
| 3 | pgvector extension | Check compatibility post-credentials | Native PostgreSQL 18 — verify pgvector support |
| 4 | Redis server | Memory fallback only | Installation blocked; `REDIS_URL=` OK for dev mode |
| 5 | Resource allocation | ~300 MB app + ~200 MB PostgreSQL | Conservative budget for 364 MB available |
| 6 | Production certification | Conditional/blocked | Multiple blockers remain |
| 7 | User credentials | Supply locally in `.env` only | Per rules #6, #7 — never in chat or reports |
| 8 | BIOS virtualization | Not enabled in this session | Requires user approval + reboot |

---

## Related Reports

- `phase_01_docker.md` — Docker blocked; native path selected
- `phase_02_postgresql.md` — PostgreSQL credentials pending
- `phase_04_redis.md` — Redis blocked, memory fallback used
- `RESOURCE_BUDGET.md` — Conservative budget for 4 GB RAM system
- `BLOCKERS.md` — All blockers documented