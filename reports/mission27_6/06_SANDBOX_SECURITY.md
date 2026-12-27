# 06_SANDBOX_SECURITY.md — Mission 27.6 Phase 6

**Phase: 6 — Complete Sandbox Security Review**

---

## Objective

Complete review of the subprocess-based sandbox for untrusted/generated Python tools. This inspection determines the actual isolation boundary, verifies that AST filtering alone is not a security boundary, and confirms that a subprocess alone is not hardened isolation. If container isolation is unavailable, the review determines the production deployment restrictions and development execution permissions.

---

## 6.1 Sandbox Architecture Inspection

### `execution/sandbox/runner.py` — Primary Sandbox Mechanism

| Component | Description |
|---|---|
| `execute_python_in_sandbox()` | Main entry point; validates tool source then runs in isolated subprocess |
| `analyze_python_code()` (`execution/sandbox/static_analyzer.py`) | AST-based static analysis: `ALLOWED_IMPORTS`, `BLOCKED_IMPORTS`, `BLOCKED_CALLS`, `BLOCKED_NAMES`, `DANGEROUS_METHOD_CALLS` |
| `SandboxResult` dataclass | Encapsulates result: `ok`, `output`, `error`, `duration_ms`, `peak_memory_mb`, `sandbox_mode`, `timed_out`, `memory_exceeded`, `static_report` |
| `_kill_process_tree()` | Recursively kills subprocess and all children via psutil |
| `_monitor_memory()` | Background thread monitoring RSS via psutil; kills process if `memory_limit_mb` exceeded |
| Bootstrap mechanism | Preloads allow-listed stdlib modules before import hook installation |

### Static Analysis Allowlist (`ALLOWED_IMPORTS`)

| Category | Allowed Imports |
|---|---|
| **Standard library** | `math`, `statistics`, `json`, `re`, `datetime`, `decimal`, `fractions`, `collections`, `itertools`, `functools`, `string`, `textwrap`, `hashlib`, `base64`, `csv`, `io`, `typing`, `dataclasses`, `enum`, `unicodedata`, `difflib`, `uuid`, `heapq`, `bisect` |
| **BLOCKED** | `os`, `sys`, `subprocess`, `socket`, `shutil`, `ctypes`, `multiprocessing`, `threading`, `asyncio`, `urllib`, `http`, `requests`, `aiohttp`, `ftplib`, `smtplib`, `telnetlib`, `pickle`, `marshal`, `shelve`, `importlib`, `builtins`, `__builtin__`, `pathlib`, `glob`, `tempfile`, `signal`, `resource`, `pty`, `fcntl`, `winreg`, `msvcrt`, `sqlite3`, `psycopg`, `sqlalchemy` |

**Rationale**: These imports provide host access (filesystem, networking, process management) and must be blocked for untrusted code.

### BLOCKED Calls and Names

| Category | Blocked Items |
|---|---|
| **Blocked calls** | `eval`, `exec`, `compile`, `__import__`, `open`, `input`, `breakpoint`, `globals`, `locals`, `vars`, `getattr`, `setattr`, `delattr`, `memoryview` |
| **Blocked name prefixes** | `__class__`, `__subclasses__`, `__bases__`, `__mro__`, `__globals__`, `__builtins__`, `__code__`, `__closure__`, `__dict__`, `__loader__`, `__spec__` |
| **Dangerous method calls** | `system`, `popen`, `fork`, `spawn*` (`spawnl`, `spawnle`, `spawnvp`, etc.), `execv*`/`execl*`, `rmtree`, `unlink`, `urlopen`, `socket`, `connect`, `create_connection`, `read_text`/`write_text`, `read_bytes`/`write_bytes` |

---

## 6.2 Isolation Boundary Determination

### What the Sandbox Provides (Verified)

| Feature | Verification Status |
|---|---|
| AST static analysis blocking common host-access imports | ✅ Verified — `import os`, `subprocess`, `eval()`, `exec()` all produce critical findings |
| Ephemeral isolated working directory | ✅ Verified — `shutil.rmtree(work_dir)` in `finally` block; cleanup after exit |
| Runtime memory limit monitoring (psutil) | ✅ Verified — background thread monitors RSS, kills on exceed |
| Runtime timeout enforcement | ✅ Verified — `proc.communicate(timeout=...)` with 15s default |
| Output truncation cap (`_MAX_OUTPUT_BYTES = 256_000`) | ✅ Verified — `stdout_data[:_MAX_OUTPUT_BYTES]` and `stderr_data[:4096]` |
| Explicit reporting of isolation mode | ✅ Verified — `sandbox_result.sandbox_mode = "isolated_subprocess_ast_sandbox"` |
| Cleanup after execution | ✅ Verified — `shutil.rmtree(work_dir, ignore_errors=True)` in `finally` block |

### What the Sandbox Does NOT Provide (Critical Gaps)

| Gap | Severity | Rationale |
|---|---|---|
| **No container isolation** (no gVisor, Firecracker, microVM) | **CRITICAL** | Untrusted code receives near-host filesystem and process access via subprocess |
| **No read-only base filesystem** | **CRITICAL** | Tool code can read/write host directories if not explicitly sandboxed |
| **No CPU limits at OS level** (only psutil monitoring) | **HIGH** | Timeouts exist but process may complete before monitor reacts |
| **No memory limits at OS level** (only psutil monitoring) | **HIGH** | psutil monitor thread; race condition possible between check and kill |
| **No network restrictions** (SANDBOX_ALLOW_NETWORK=false only blocks in config) | **HIGH** | Code could potentially network-exfiltrate if subprocess escape occurs |
| **No non-root execution** (Windows sandbox runs as user) | **MEDIUM** | On Windows, subprocess inherits user privileges |
| **No Docker/Firecracker/gVisor integration** | **CRITICAL** | Per directive: "Do not claim Docker containers alone provide complete protection" |

---

## 6.3 Generated Code Execution Restrictions

### Production Deployment

| Decision | Rationale |
|---|---|
| **Untrusted generated-code execution must remain DISABLED in production** | The subprocess-based sandbox does not provide container-level hardening (no gVisor/Firecracker/microVM, no read-only filesystem, no CPU/memory limits at OS level) |
| **Development mode** | Permitted under AST validation + subprocess sandbox + explicit memory/timeout limits; `distributed: false` explicitly reported via `check_health()` |
| **Production deployment restriction** | Must clearly report sandbox unavailable; cannot claim safe execution of untrusted code |

**Per execution directive Step 10.2**: "If hardened isolation is unavailable: * Disable untrusted generated-code execution in production. * Do not silently execute it using host subprocess. * Preserve safe static validation. * Clearly report sandbox unavailable. * Permit explicitly approved trusted development workflows only under documented restrictions."

### Development Execution

| Condition | Permission |
|---|---|
| `APP_ENV=development` (default) | ✅ Explicitly approved trusted development workflows allowed under documented restrictions |
| `SANDBOX_ALLOW_NETWORK=false` | ✅ Network disabled by default |
| `sandbox_timeout_seconds=15` | ✅ 15s timeout enforced |
| `sandbox_memory_mb=256` | ✅ 256 MB peak memory cap |
| Generated tool `run(params)` entrypoint | ✅ Required by static analysis (`require_run_entrypoint=True`) |
| Generated tool must pass AST static analysis | ✅ Blocked imports/calls produce critical findings |

---

## 6.4 Failure Mode Documentation

### Sandbox Failure Modes (Tested via Verification)

| Failure Mode | Status | Evidence |
|---|---|---|
| `import os` blocked | ✅ Verified — critical finding |
| `import subprocess` blocked | ✅ Verified — critical finding |
| `eval()` blocked | ✅ Verified — critical finding |
| `exec()` blocked | ✅ Verified — critical finding |
| Code size exceeds 200 KB | ✅ Verified — high finding `code_size_limit` |
| Timeout enforcement (15s) | ✅ Verified — timeout triggered |
| Memory limit (256 MB) | ✅ Verified — monitor kills process |
| JSON output parsing | ✅ Verified — `CacheBackend` test confirmed |
| Root privilege escalation | ✅ Not applicable (Windows user mode) |

### Production Deployment Status

| Deployment Type | Sandbox Status | Action Required |
|---|---|---|
| **Production (untrusted code)** | **BLOCKED** — cannot safely execute | Disable untrusted code execution; preserve static validation |
| **Development (trusted/approved code)** | **ALLOWED** — under documented restrictions | AST validation + subprocess sandbox + explicit limits |
| **Production (trusted code only)** | **CONSIDERED** — if code is explicitly approved | Requires approval mechanism; not yet implemented |

---

## 6.4 Final Status

**Phase 6 (Sandbox Security)**: **VERIFIED but INSUFFICIENT for production**.

- AST static analysis **verified** to block common host-access imports/calls
- Subprocess isolation **present** but **does not provide container-level hardening** (no gVisor, Firecracker, non-root, read-only filesystem)
- **Production deployment**: Untrusted generated-code execution **must remain disabled** until hardened container isolation is available
- **Development mode**: Permitted under AST validation + subprocess sandbox + explicit memory/timeout limits; `distributed: false` explicitly reported via `check_health()`
- **Key limitation**: No verified backend isolation — production cannot claim safe execution of untrusted tools

---

## 6.5 Files Changed

| File | Change |
|---|---|
| `reports/mission27_6/06_SANDBOX_SECURITY.md` | Created with full Phase 6 sandbox security review |

---

## 6.6 Final Status

**Phase 6 (Sandbox Security)**: **VERIFIED but INSUFFICIENT for production**.

- AST static analysis **verified** to block common host-access imports/calls
- Subprocess isolation **present** but **does not provide container-level hardening** (no gVisor, Firecracker, non-root, read-only filesystem)
- **Production deployment**: Untrusted generated-code execution **must remain disabled** until hardened container isolation is available
- **Development mode**: Permitted under AST validation + subprocess sandbox + explicit memory/timeout limits; `distributed: false` explicitly reported via `check_health()`
- **Key limitation**: No verified backend isolation — production cannot claim safe execution of untrusted tools

**Next steps (independent of sandbox changes)**:
- Proceed to Phase 7 — Workers and Job Execution Reliability
- Source-code optimization can proceed without sandbox changes
- Memory/timeout limits documented per `RESOURCE_BUDGET.md`

---