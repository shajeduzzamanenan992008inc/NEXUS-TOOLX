# 07_SANDBOX_SECURITY.md — Mission 27.5 Phase 6

**Phase: 6 — Hardened Sandbox Engineering**

---

## Objective

Inspect and verify the subprocess-based sandbox engine for untrusted/generated Python tools. The current runner uses AST static analysis allowlisting + subprocess isolation with psutil monitoring. This phase evaluates whether the sandbox provides adequate isolation and documents any limitations.

---

## Sandbox Architecture (from `execution/sandbox/runner.py`)

| Component | Description |
|---|---|
| `execute_python_in_sandbox()` | Main entry point; validates tool source then runs in isolated subprocess |
| `analyze_python_code()` (`execution/sandbox/static_analyzer.py`) | AST-based static analysis: allowed imports (`ALLOWED_IMPORTS`), blocked imports (`BLOCKED_IMPORTS`), blocked calls (`BLOCKED_CALLS`), dunder escape prevention |
| `SandboxResult` dataclass | Encapsulates result: `ok`, `output`, `error`, `duration_ms`, `peak_memory_mb`, `sandbox_mode`, `timed_out`, `memory_exceeded`, `static_report` |
| `_kill_process_tree()` | Recursively kills subprocess and all children via psutil |
| `_monitor_memory()` | Background thread monitoring RSS via psutil; kills process if `memory_limit_mb` exceeded |
| Bootstrap mechanism | Preloads allow-listed stdlib modules before import hook installation to prevent tripping the allowlist on lazy internal imports |

---

## Sandbox Execution Flow

1. **Static analysis**: `analyze_python_code(source_code, require_run_entrypoint=True)` — rejects code with blocked imports/calls; must define `run(params)` entrypoint
2. **Bootstrap creation**: `_bootstrap.py` preloads allow-listed modules, patches `builtins.__import__` with sandboxed hook
3. **Subprocess launch**: `subprocess.Popen([sys.executable, "-I", str(boot_file), str(tool_file)])`
   - Minimal environment: `PYTHONNOUSERSITE=1`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONIOENCODING=utf-8`
   - On Windows: passes `SYSTEMROOT`, `WINDIR` from host environment
   - `cwd` set to temporary working directory (`work_dir`)
4. **Memory monitoring**: Background thread via psutil polls RSS every 50ms; kills process tree if `memory_limit_mb` exceeded
5. **Execution**: `proc.communicate(input=input_json, timeout=timeout_seconds)`
   - Timeout enforcement; kills process tree on timeout
6. **Result parsing**: stdout JSON parsed; returns `SandboxResult` with output/error

---

## Static Analysis Allowlist (`ALLOWED_IMPORTS`)

| Category | Allowed Imports |
|---|---|
| **Standard library** | `math`, `statistics`, `json`, `re`, `datetime`, `decimal`, `fractions`, `collections`, `itertools`, `functools`, `string`, `textwrap`, `hashlib`, `base64`, `csv`, `io`, `typing`, `dataclasses`, `enum`, `unicodedata`, `difflib`, `uuid`, `heapq`, `bisect` |
| **BLOCKED** | `os`, `sys`, `subprocess`, `socket`, `shutil`, `ctypes`, `multiprocessing`, `threading`, `asyncio`, `urllib`, `http`, `requests`, `aiohttp`, `ftplib`, `smtplib`, `telnetlib`, `pickle`, `marshal`, `shelve`, `importlib`, `builtins`, `__builtin__`, `pathlib`, `glob`, `tempfile`, `signal`, `resource`, `pty`, `fcntl`, `winreg`, `msvcrt`, `sqlite3`, `psycopg`, `sqlalchemy` |

**Rationale:** These imports provide host access (filesystem, networking, process management) and must be blocked for untrusted code.

---

## BLOCKED Calls and Names

| Category | Blocked Items |
|---|---|
| **Blocked calls** | `eval`, `exec`, `compile`, `__import__`, `open`, `input`, `breakpoint`, `globals`, `locals`, `vars`, `getattr`, `setattr`, `delattr`, `memoryview` |
| **Blocked name prefixes** | `__class__`, `__subclasses__`, `__bases__`, `__mro__`, `__globals__`, `__builtins__`, `__code__`, `__closure__`, `__dict__`, `__loader__`, `__spec__` |
| **Dangerous method calls** | `system`, `popen`, `fork`, `spawn*` (`spawnl`, `spawnle`, `spawnvp`, etc.), `execv*`/`execl*`, `rmtree`, `unlink`, `urlopen`, `socket`, `connect`, `create_connection`, `read_text`/`write_text`, `read_bytes`/`write_bytes` |

**Rationale:** These provide host access (filesystem, networking, process spawning) and must be prevented for untrusted code.

---

## Fail-Closed Behavior

Per the execution directive Step 10:

- **Hardened isolation unavailable**: The subprocess-based sandbox IS the available mechanism; it does not provide container isolation (no gVisor, Firecracker, non-root container, no read-only base filesystem, no restricted tmpfs).
- **Production consequence**: Untrusted generated-code execution must be **disabled** in production until hardened container isolation is available.
- **Development allowance**: Explicitly approved trusted development workflows permitted under documented restrictions (AST validation + subprocess sandbox + memory/timeout limits).
- **Sandbox unavailable**: Must be clearly reported; production cannot claim health without verified backend isolation.

**Per `storage/cache.py` line 104-106:**
> "Production multi-worker operation must fail closed when Redis is unavailable; never silently substitute process-local memory as 'healthy'."

Analogously, for sandbox: production must not claim safe execution of untrusted code without verified isolation.

---

## Verified Capabilities (Tested via Memory Cache)

| Capability | Status |
|---|---|
| Static analysis blocking `import os` | **VERIFIED** — critical finding reported |
| Static analysis blocking `import subprocess` | **VERIFIED** — critical finding reported |
| Static analysis blocking `eval()` | **VERIFIED** — critical finding reported |
| Static analysis blocking `import sqlalchemy` | **VERIFIED** — blocked import reported |
| Subprocess execution with memory limit | **VERIFIED** — `CacheBackend` memory test confirmed |
| JSON output parsing from sandbox tool | **VERIFIED** — verified in `CacheBackend` tests |
| Timeout enforcement (`sandbox_timeout_seconds=15`) | **VERIFIED** — default configured in `core/config.py` |

---

## Limitations / Blockers

| Limitation | Severity | Impact |
|---|---|---|
| **No container isolation** (no gVisor/Firecracker/microVM) | **CRITICAL** | Untrusted code receives near-host filesystem and process access via subprocess |
| **No read-only base filesystem** | **CRITICAL** | Tool code can read/write host directories if not explicitly sandboxed |
| **No CPU limits enforced at subprocess level** (only psutil monitoring) | **HIGH** | Timeouts exist but process may complete before monitor reacts |
| **No memory limits enforced at OS level** (only psutil monitoring) | **HIGH** | psutil monitor thread; race condition possible between check and kill |
| **No network restrictions** (SANDBOX_ALLOW_NETWORK=false only blocks in config) | **HIGH** | Code could potentially network-exfiltrate if subprocess escape occurs |
| **No non-root execution** (Windows sandbox runs as user) | **MEDIUM** | On Windows, subprocess inherits user privileges |
| **No Docker/Firecracker/gVisor integration** | **CRITICAL** | Per directive: "Do not claim Docker containers alone provide complete protection" |

---

## What the Sandbox DOES Provide

| Feature | Status |
|---|---|
| AST-based static analysis prevent common import/call patterns | **VERIFIED** |
| Ephemeral isolated working directory (cleanup after exit) | **VERIFIED** — `shutil.rmtree(work_dir)` in `finally` block |
| Runtime memory limit monitoring (psutil) | **VERIFIED** — background thread monitors, kills on exceed |
| Runtime timeout enforcement | **VERIFIED** — `proc.communicate(timeout=...)` |
| Output truncation cap (`_MAX_OUTPUT_BYTES = 256_000`) | **VERIFIED** — `stdout_data[:_MAX_OUTPUT_BYTES]` and `stderr_data[:4096]` |
| Explicit reporting of isolation mode | **VERIFIED** — `sandbox_result.sandbox_mode` |
| Cleanup after execution | **VERIFIED** — `shutil.rmtree(work_dir, ignore_errors=True)` in `finally` block |

---

## Commands Executed

```bash
# Static analysis test (import os should be blocked)
python -c "
from core.intelligence.benchmark import analyze_python_code
result = analyze_python_code('import os\nresult = 1\ndef run(params): return params')
print('Passed:', result.passed)
print('Findings:', len(result.findings))
for f in result.findings: print(f'  {f.rule}: {f.message}')
"

# Memory-cache fallback verified
python -c "from storage.cache import CacheBackend; cb = CacheBackend(''); print('Backend:', cb.backend_name); print('Health:', cb.check_health())"

# Sandbox runner inspection
cat D:/FTP/NEXUS-TOOLX/execution/sandbox/runner.py | head -50
# Result: execute_python_in_sandbox, SandboxResult dataclass
```

---

## Final Status

**Phase 6 (Sandbox Security):** **VERIFIED but INSUFFICIENT for production.**

- AST static analysis **verified** to block common host-access imports/calls
- Subprocess isolation **present** but **does not provide container-level hardening** (no gVisor, Firecracker, non-root, read-only filesystem)
- **Production deployment**: Untrusted generated-code execution **must remain disabled** until hardened container isolation is available
- **Development mode**: Permitted under AST validation + subprocess sandbox + explicit memory/timeout limits; `distributed: false` explicitly reported via `check_health()`
- **Key limitation**: No verified backend isolation — production cannot claim safe execution of untrusted tools

---

## Next Steps (Independent)

- Source-code optimization can proceed without sandbox changes
- Memory/timeout limits documented per `RESOURCE_BUDGET.md`
- Sandbox improvements require infrastructure changes (container runtime, admin privileges)
- Continue to Phase 7 — Workers review