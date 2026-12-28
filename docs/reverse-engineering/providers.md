# Reverse-Engineering Providers

Provider state is owned by NEXUS in
`engines/reverse_engineering/catalog.py`. A provider is never marked verified
from discovery alone.

## Status meanings

| Status | Meaning |
| --- | --- |
| `VERIFIED` | NEXUS-native Python adapter implemented, self-tested and verified. Only `nexus-native` currently has this status. |
| `AVAILABLE_UNVERIFIED` | Host OS is supported, an executable was found and a bounded version probe succeeded, but compatibility/security tests are not complete. Never treated as verified. |
| `UNAVAILABLE` | Not installed, unsupported host OS, unknown provider, or probe failed. Tools requiring it stay non-executable. |
| `BLOCKED` | `host-process` requires hardened sandbox isolation that is unavailable; execution fails closed. |

Detection is read-only and bounded:

- `shutil.which` plus reviewed env vars (for example `GHIDRA_INSTALL_DIR`) locate executables.
- Version probes run with `shell=False`, a 3-second timeout, fixed arguments, a minimal environment and output truncation/secret redaction.
- No provider is downloaded, installed, activated or patched by NEXUS.

## Snapshot — 2026-12-28 (Windows x64 host)

This is a point-in-time host snapshot, not a support guarantee.

| Provider | Status | Detected | Notes |
| --- | --- | --- | --- |
| `nexus-native` | VERIFIED | in-process Python | Six verified adapters only |
| `electron` | AVAILABLE_UNVERIFIED | Node v26.13.0 | Node alone does not prove Electron analyzer compatibility |
| `playwright` | AVAILABLE_UNVERIFIED | Node v26.13.0 | Playwright/browser package not verified |
| `model` | AVAILABLE_UNVERIFIED | Python 3.15.2 | Model readers not verified |
| `python` | AVAILABLE_UNVERIFIED | Python 3.15.2 | Python format tools not verified |
| `signal` | AVAILABLE_UNVERIFIED | Python 3.15.2 | Signal readers not verified |
| `jvm` | AVAILABLE_UNVERIFIED | OpenJDK 17.0.20.1 | JVM analyzer classes not verified |
| `gdb` | AVAILABLE_UNVERIFIED | GDB 18.1 | Real debugging tests not run |
| `objdump` | AVAILABLE_UNVERIFIED | GNU objdump 2.47 | Adapter not integrated/verified |
| `host-process` | BLOCKED | — | Hardened sandbox backend unavailable |
| `adb`, `apksigner`, `apktool`, `binwalk`, `cutter`, `dotnet`, `evm`, `frida`, `ghidra`, `go`, `gpu`, `hopper`, `ida`, `jadx`, `jeb`, `pcap`, `rizin`, `rust`, `sqlite`, `uefi`, `wasm`, `yara` | UNAVAILABLE | — | Executable not found on PATH |

Counts from the runtime probe: 1 VERIFIED, 8 AVAILABLE_UNVERIFIED, 22
UNAVAILABLE, 1 BLOCKED (32 provider names including `nexus-native` and
`host-process`).

## Compatibility rules

Each provider definition declares supported host OS families. Hopper is
Windows/macOS only. Most providers declare Windows, Linux and macOS, but that
does not imply target-architecture support or verified compatibility. NEXUS
does not pretend a provider works on an unsupported OS or without its runtime,
license, device, emulator, browser or target components.

Provider-specific requirements:

- **Ghidra**: authorized Ghidra release, supported JDK and decompiler components; `analyzeHeadless` on PATH or `GHIDRA_INSTALL_DIR`.
- **IDA Pro / Hex-Rays**: authorized licensed installation; NEXUS never activates or bypasses it.
- **Hopper**: authorized supported installation (Windows/macOS).
- **Cutter / Rizin / GDB / Frida**: compatible host installations; Frida also needs compatible target components; GDB needs Python support where required.
- **JADX / Apktool**: supported Java runtime; JADX headless JAR supplied separately under its own license.
- **ADB / apksigner**: Android platform-tools/build-tools and an authorized device or emulator.
- **Playwright / Electron**: supported browser/runtime and authorization for the target application.
- **Binwalk / UEFI / PCAP / SQLite / YARA / EVM / GPU / Rust / Go / WASM**: corresponding reviewed toolchain; install and license checks apply.

## Query provider inventory

Python:

```python
from engines.reverse_engineering.catalog import provider_inventory, probe_provider
provider_inventory()
probe_provider("ghidra")
```

MCP: call `nexus_reverse_engineering_providers` (requires `tools:read`).

HTTP: `GET /api/v1/reverse-engineering/providers` with a bearer token that has `tools:read`.

## Verification policy

A mocked provider test does not prove real-provider compatibility. A missing
provider is **BLOCKED / UNAVAILABLE**, never **PASS / VERIFIED**. External
providers remain unavailable/unverified until real authorized installations
pass functional, compatibility and security tests.
