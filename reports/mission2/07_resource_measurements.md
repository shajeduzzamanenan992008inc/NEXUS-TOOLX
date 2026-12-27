# Mission 2 — 07 Resource Measurements

## 1. Environment

Measured with `scripts/measure_installer_resources.py` on the project machine:

- OS: `win32` (Windows), Python 3.12.16, 4 logical CPUs
- Total RAM: 4028 MB; available RAM during run: 518 MB
- No Docker, WSL or local AI model used

Method: each CLI command is run as a real subprocess (`main.py <command>`).
RSS is summed across the process tree (the virtualenv `python.exe` trampoline
starts the base interpreter as one child on this machine). Sampling interval is
10–50 ms. The bridge is started as `main.py bridge --transport stdio`, idle on
stdin, measured for 8 s, then terminated.

## 2. Measured values

| Operation | Peak RSS (tree) | Wall time | Exit code |
|---|---|---|---|
| `status --json` | 40.8 MB | 2.50 s (first run) | 0 |
| `setup --dry-run --client cursor --json` | 40.5 MB | 1.47 s | 0 |
| `setup --yes --client cursor --skip-verify --json` | 40.6 MB | 1.61 s | 0 |
| `uninstall --yes --purge --json` | 40.5 MB | 1.54 s | 0 |
| `doctor --json` (runs real bridge handshake, ~8 s bridge lifetime) | 201.6 MB | 11.11 s | 0 |

Bridge (`bridge --transport stdio`):

| Metric | Value |
|---|---|
| Idle RSS after startup | 111.9 MB |
| Peak RSS | 111.9 MB |
| CPU time consumed during startup window | 4.41 s |
| Running after 1 s idle | true (stays alive waiting for client) |
| Child processes | 1 (virtualenv Python trampoline) |
| Terminated cleanly on stop | true |

Disk usage:

| Item | Size |
|---|---|
| `nexus_installer/*.py` | 76.3 KB |
| `main.py` | 6.3 KB |
| `npm/nexus-toolx/` (launcher + metadata) | 3.7 KB |
| npm tarball `nexus-toolx-1.0.0-rc.1.tgz` | 1.7 KB |
| CLI state directory after `setup` (cursor config, backup, install.json) | 728 bytes |

## 3. Optimization applied

The first measurement showed about 5.5 s per CLI command because `main.py`
imported FastAPI, uvicorn, the MCP SDK, storage and workers at module import
time. Heavy imports were moved into the branches that need them (lazy loading).
After that change:

- `setup --dry-run`: 5.46 s → 1.47 s; peak RSS stayed about 40.5 MB.
- `status`: 5.58 s → 2.50 s (first run in the script; setup measured 1.47–1.61 s).
- No background process is started by CLI commands.
- `doctor` and the bridge are heavier because they load the full MCP server and
  engines (about 112 MB for the bridge).

## 4. Fit for the 4 GB Windows target

- CLI commands fit easily in the remaining RAM (about 40 MB each, sequential).
- One bridge process adds about 112 MB; recommended to run only the clients in
  use. No daemon or worker is required for the local bridge.
- The full API server and dashboard are not started by the installer.
- Measurements are from this machine only. Other operating systems were not
  measured.
