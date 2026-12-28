# THIRD-PARTY NOTICES — NEXUS TOOLX

This file records third-party source and provider notices relevant to the
REA-derived reverse-engineering integration (Mission 28). NEXUS TOOLX itself
remains under its own project license.

## REA reference source

- Package: `rea-agents` version `7.1.0`
- Source repository: <https://github.com/morluto/rea>
- Observed upstream reference HEAD during reconciliation:
  `a155cecd96e1b93a838cc278d74d9c9b45b06276` (final remote check later showed
  `fca8fa417764e0a28af089f5b4195d593ff238f6`; the vendored tree has no `.git`
  metadata, so per-file SHA-256 hashes in `licenses/REA-SOURCE-PROVENANCE.json`
  bind the actual local bytes rather than claiming a verified upstream checkout).
- License: MIT
- Copyright: Copyright (c) 2026 morluto
- Full license text: `licenses/REA-LICENSE` (must be retained with copies or
  substantial portions of the REA source).

NEXUS TOOLX uses the locally vendored REA TypeScript tree as a source and
capability reference. NEXUS owns the tool catalog, native Python adapters,
MCP gateway, authentication, RBAC, tenant isolation, audit, verification and
registry lifecycle. NEXUS does not launch `npx rea-agents`, does not connect to
an external REA MCP server, and does not require a separate REA MCP
configuration.

## Vendored upstream third-party components

The local REA-derived tree retains upstream third-party notices and source. See
`third_party/README.md` and the license files under `third_party/`:

| Component | Upstream | Declared license / disposition |
| --- | --- | --- |
| `jadx-headless-mcp` | <https://github.com/1013503897/jadx-headless-mcp> | Apache-2.0; submodule source only, not built into the NEXUS runtime. Users supply an authorized JADX JAR separately. |
| Binwalk | <https://github.com/ReFirmLabs/binwalk> | MIT; external firmware provider; not bundled or executed by NEXUS until an authorized installation is verified. |
| Unblob | <https://github.com/onekey-sec/unblob> | MIT; external firmware provider; not bundled or executed by NEXUS. |
| evmole | upstream `third_party/evmole` | Upstream `LICENSE` retained; no NEXUS execution path added. |
| pwndbg | upstream `third_party/pwndbg` | Upstream `LICENSE.md` retained; no NEXUS execution path added. |
| pwntools / wabt / web-network-captures | upstream `third_party/*` | Upstream README provenance retained; no NEXUS execution path added. |

## Upstream npm dependency inventory (reference only)

The observed upstream manifest `licenses/upstream/rea-package-observed.json`
pins direct runtime, optional and development npm dependencies. The manifest
declares Node.js `^22.23.4 || ^24.22.1 || >=26.12.1` and npm `11.21.3`.

NEXUS does **not** currently install or import these npm packages: NEXUS has no
root REA `package.json`, `package-lock.json`, `tsconfig.json` or `node_modules`
for the vendored TypeScript tree, and the integrated adapters are Python-native.
The upstream direct pins are recorded for provenance only. A full transitive
npm dependency audit is **BLOCKED / NOT TESTED** until a reproducible TypeScript
build with a reviewed lockfile and dependency scanner is established. No npm
package from that manifest is redistributed by the NEXUS-native adapter layer.

## Separate or proprietary analysis providers

Provider executables such as Ghidra, IDA Pro/Hex-Rays, Hopper, Binary Ninja,
JADX, Apktool, JEB, Cutter, Rizin, GDB, Frida, Playwright browsers, Android
platform-tools and other specialized engines are **not bundled** by NEXUS.
Each provider remains governed by its own license. Users must supply an
authorized installation where required; NEXUS does not bypass activation,
licensing, authentication or vendor restrictions, and does not mark missing
providers verified. No provider binaries were found copied into the REA-derived
source tree for Mission 28.

## NEXUS-native Mission 28 adapters

- `engines/reverse_engineering/native_analyzers.py`
- `engines/reverse_engineering/catalog.py`
- `registry/metadata/re_tools.py`
- `registry/metadata/rea_tool_catalog.json`

These are NEXUS-authored Python modules derived from public REA contract
metadata and MIT-licensed source. They do not include upstream provider
binaries.

## Python runtime dependencies

NEXUS TOOLX uses its existing Python dependencies as declared by the project
(`pyproject.toml`). Mission 28 adds no new Python package dependency.
