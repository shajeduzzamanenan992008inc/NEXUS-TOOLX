# Mission 32.1 — 07 Sandbox Verification

## Result

- **Hardened sandbox implementation and mocked/unit tests: PASS** (9 behavioral tests).
- **Live container-runtime isolation verification: BLOCKED** — Docker and Podman are not installed. Production execution remains blocked by design and no isolation attestation exists.

## Test execution

`tests/test_mission32_hardened_sandbox.py` contains **9 test functions**, all executed in the final targeted run (`scratchpad/m321_targeted_final.log`):

```text
....................ssss................................................ [ 84%]
.............                                                            [100%]
...
EXIT:0
```

The targeted run collected 85 tests (81 passed + 4 PostgreSQL skips), exit 0; all 9 sandbox tests passed. The final full suite (236 items = 232 passed + 4 skipped, exit 0) also passed all 9; full-suite evidence is in `04_FULL_REGRESSION.md`.

Verified behaviors (with mocked container runtime/process, so these verify command construction, gating, cleanup, and result classification — not live kernel isolation):

- unavailable runtime blocks execution without host fallback;
- missing image blocks execution;
- container command applies filesystem, network, process, capability, PID, CPU, memory, secret, output, and timeout controls (`--read-only`, `--network none`, `--cap-drop ALL`, `no-new-privileges`, non-root user, `--pids-limit`, cgroup memory/swap, tmpfs);
- timeout kills the container and cleans up;
- output limit terminates the container;
- memory-limit OOM is reported;
- production requires a real isolation attestation;
- self-test without runtime fails and writes no attestation;
- development backend remains selected only by explicit default outside production.

## Real self-test

Command:

```bash
.venv/Scripts/python.exe scripts/sandbox_isolation_selftest.py
```

Observed output (`scratchpad/m321_session_sandbox_selftest.log`):

```json
{
  "checks": {},
  "passed": false,
  "reason": "container-runtime-not-found"
}
Sandbox isolation self-test FAILED; production remains blocked.
```

Exit code: **1**. No attestation file was written.

## Environment evidence

`docker` and `podman` are MISSING (`Get-Command`). No sandbox image was built, no container was executed, and no isolation attestation exists. The development AST/subprocess sandbox is not relabeled as production isolation. To clear: install Docker or Podman, build `deploy/sandbox/Dockerfile`, run `scripts/sandbox_isolation_selftest.py` to produce a real attestation after all probes pass, and rerun the sandbox tests with the real runtime.
