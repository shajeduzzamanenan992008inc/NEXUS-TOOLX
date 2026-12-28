# Installation and Operations

## NEXUS TOOLX runtime

Mission 28 adds no new Python dependency. Install NEXUS TOOLX with its existing
Python environment, then initialize the database:

```sh
python main.py init-db
```

Startup seeding is idempotent and runs in `main.py init-db`, the API lifespan,
and MCP `bootstrap_runtime_data()`:

- Registers the six verified native RE handlers.
- Seeds 6 verified `nexus.re.*` tools into Global for the bootstrap tenant.
- Seeds 296 catalog tools into Temporary (`UNTRUSTED`, non-executable) with
  provenance, provider checkpoint data and required verification stages.
- Seeds existing native tools and provider profiles.

No external REA MCP configuration is needed and no `npx rea-agents` command is
run.

## Important historical artifacts (uncommitted in this workspace)

Mission 28 source/deliverable locations:

- `engines/reverse_engineering/native_analyzers.py` — six native adapters
- `engines/reverse_engineering/catalog.py` — catalog/provider inventory/search
- `registry/metadata/re_tools.py` — registry seeding and handlers
- `registry/metadata/rea_tool_catalog.json` — generated catalog
- `scripts/mission28_build_inventory.py` — static contract extractor
- `scripts/mission28_build_provenance.py` — provenance/SBOM generator
- `scripts/mission28_render_inventory_md.py` — Markdown inventory renderer
- `tests/test_mission28_re_integration.py` — integration/security tests

## Environment variables

- `NEXUS_RE_ANALYSIS_ROOT` (optional): if set, native file readers only accept
  absolute paths that resolve inside this directory. Recommended for production.
- `GHIDRA_INSTALL_DIR` (optional): provider detection hint for Ghidra.
- Existing NEXUS variables (`DATABASE_URL`, `JWT_SECRET`, `ENCRYPTION_KEY`,
  `SANDBOX_WORK_DIR`, admin credentials) remain unchanged.

## Providers that are NOT installed or bundled

NEXUS does not bundle Ghidra, IDA, Hopper, Binary Ninja, Cutter, Rizin, GDB,
Frida, JADX, Apktool, ADB, Binwalk, Playwright browsers or other external
tools. To make a provider discoverable for future verification, install an
authorized copy and put its executable on `PATH` or set the documented env var.
Discovery only produces `AVAILABLE_UNVERIFIED`; it does not enable execution.

## Reproducible TypeScript build status

The vendored REA TypeScript source tree in NEXUS (6,069 files under `src/`,
plus `bridge/`, `native/`, `scripts/`, `tests/`, `docs/`) currently has:

- No root `package.json`, `package-lock.json`, `tsconfig.json` or `node_modules`.
- No verified Node.js/npm build or dependency install in NEXUS.
- An observed upstream manifest recorded at `licenses/upstream/rea-package-observed.json`
  (declares Node `^22.23.4 || ^24.22.1 || >=26.12.1`, npm `11.21.3`).

A reproducible TypeScript build and transitive npm audit are **BLOCKED / NOT
TESTED**. Mission 28 therefore integrates capabilities through NEXUS-native
Python adapters and does not treat the TypeScript tree as an executable runtime.
Do not add `npx rea-agents` to any startup script or MCP config.

## Verification commands

```sh
pytest -o addopts="" -q --tb=short tests/test_mission28_re_integration.py
python -m py_compile engines/reverse_engineering/native_analyzers.py engines/reverse_engineering/catalog.py registry/metadata/re_tools.py integrations/mcp_server.py api/app.py actions/rea_mcp_client.py actions/reverse_engineer.py
python scripts/mission28_build_inventory.py
python scripts/mission28_build_provenance.py
python scripts/mission28_render_inventory_md.py
```

## Windows notes

- Native adapters use only the Python standard library.
- Provider probes use `shell=False` and handle Windows path separators.
- If running under an isolated HOME/APPDATA in tests, ensure the active Python
  environment's site-packages are on `PYTHONPATH` as with existing NEXUS tests.
