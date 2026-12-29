# Hardened Sandbox Deployment (B-1/B-4)

NEXUS TOOLX runs untrusted/generated Python tools inside a hardened container
backend (`SANDBOX_BACKEND=hardened_container_microvm`). The backend is real
Docker/Podman execution with filesystem, network, process, resource, secret,
output, and cleanup controls. It never falls back to host subprocess execution.

Production execution and Global Registry publication stay blocked until both
conditions are met:

1. A working Docker or Podman runtime is available and `SANDBOX_CONTAINER_IMAGE`
   points to a built sandbox image.
2. `scripts/sandbox_isolation_selftest.py` runs real isolation probes against
   that runtime and image and records a passing attestation.

## Prerequisites

- Docker Engine 20.10+ or Podman 4.0+ with a reachable daemon.
- At least 1 CPU core, 512 MB RAM, and 2 GB free disk for images and temp dirs.
- Python 3.12 environment with project dependencies.

## Build the sandbox image

```sh
docker build -f deploy/sandbox/Dockerfile -t nexus-toolx-sandbox:local .
# For production, pin a digest and reference it:
# SANDBOX_CONTAINER_IMAGE=nexus-toolx-sandbox@sha256:<digest>
```

## Configure

```sh
SANDBOX_BACKEND=hardened_container_microvm
SANDBOX_CONTAINER_IMAGE=nexus-toolx-sandbox:local
# Optional: SANDBOX_CONTAINER_RUNTIME=docker|podman
SANDBOX_MEMORY_MB=256
SANDBOX_TIMEOUT_SECONDS=15
SANDBOX_CPU_SECONDS=10
SANDBOX_PIDS_LIMIT=64
SANDBOX_OUTPUT_MAX_BYTES=256000
SANDBOX_ISOLATION_ATTESTATION_FILE=./data/sandbox/isolation_attestation.json
```

## Run the real isolation self-test (required before production)

```sh
.venv/Scripts/python.exe scripts/sandbox_isolation_selftest.py
```

The script verifies, against the real runtime and image:

- read-only filesystem (write attempt fails)
- host file is not visible inside the container
- network egress is blocked (`--network none`)
- host secrets are not present in the container environment
- PID limit is enforced
- memory limit is enforced (OOM kill)
- wall-clock timeout is enforced
- output limit is enforced

When every check passes it writes an attestation JSON file containing the
runtime, executable, image, timestamp, and check results. The backend reports
`production_ready=true` only when the attestation matches the active runtime
and image.

## Controls applied by the backend

- filesystem: `--read-only` root, read-only bind mount of the tool directory,
  `noexec,nosuid` tmpfs at `/tmp`
- network: `--network none`
- process: dedicated container, `--cap-drop ALL`,
  `--security-opt no-new-privileges:true`, non-root user, `--pids-limit`
- resources: `--memory`/`--memory-swap`, `--cpus`, `--ulimit cpu`, `nofile`,
  wall-clock timeout with container kill
- secret isolation: only explicit minimal environment variables; host env,
  API keys, database URLs, and JWT secrets are never inherited
- output: bounded stdout/stderr capture; container killed on overflow
- cleanup: container force-removed and host temp dir deleted in all paths
- audit: structured JSONL at `<SANDBOX_WORK_DIR>/sandbox_audit.jsonl`
