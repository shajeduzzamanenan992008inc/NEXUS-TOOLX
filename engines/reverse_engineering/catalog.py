"""NEXUS-owned catalog and provider inventory for REA-derived capabilities.

The REA TypeScript source is a reference and provenance source only. NEXUS
loads the generated JSON catalog and exposes native adapters through the
existing Tool Registry and MCP gateway. No external REA MCP server is used.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.config import get_settings

CATALOG_PATH = Path(__file__).resolve().parents[2] / "registry" / "metadata" / "rea_tool_catalog.json"

_OS_ALIASES = {
    "Windows": "windows",
    "Linux": "linux",
    "Darwin": "macos",
}


def current_os() -> str:
    return _OS_ALIASES.get(platform.system(), platform.system().lower())


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def catalog_tools() -> list[dict[str, Any]]:
    return list(load_catalog().get("tools", []))


def get_catalog_tool(name: str) -> dict[str, Any] | None:
    return next((tool for tool in catalog_tools() if tool.get("name") == name), None)


def artifact_formats(tool: dict[str, Any]) -> list[str]:
    text = f"{tool.get('name', '')} {tool.get('family', '')} {tool.get('description', '')} {' '.join(tool.get('providers', []))}".lower()
    formats: list[str] = []
    rules = (
        ("pe", ("pe ", "pe/", "portable executable", "windows")),
        ("elf", ("elf", "linux")),
        ("macho", ("macho", "mach-o", "apple", "ios ", "macos")),
        ("apk", ("apk", "android", "dex", "smali")),
        ("javascript", ("javascript", "electron", "bundle", "source-map", "node")),
        ("wasm", ("wasm", "webassembly")),
        ("sqlite", ("sqlite",)),
        ("pcap", ("pcap", "capture", "har ", "network")),
        ("uefi", ("uefi", "firmware", "bios")),
        ("dotnet", ("dotnet", ".net", "managed", "il2cpp", "baml", "nuget")),
        ("java", ("jvm", "java", "jeb", "class", "jar")),
        ("wasm", ("wasm",)),
        ("archive", ("archive", "zip", "deb", "vsix", "wheel", "package", "oci")),
        ("api", ("openapi", "api contract", "swagger", "graphql")),
        ("binary", ("binary", "disassembl", "decompil", "symbol", "function", "debug")),
    )
    for label, needles in rules:
        if any(needle in text for needle in needles) and label not in formats:
            formats.append(label)
    return formats or ["binary"]


def _definition(
    provider: str,
    *,
    display: str,
    executables: tuple[str, ...] = (),
    version_args: tuple[str, ...] = ("--version",),
    host_os: tuple[str, ...] = ("windows", "linux", "macos"),
    license_spdx: str = "Proprietary-or-upstream",
    install_guidance: str,
    env_vars: tuple[str, ...] = (),
) -> dict[str, Any]:
    return {
        "provider": provider,
        "display_name": display,
        "executables": list(executables),
        "version_args": list(version_args),
        "host_os": list(host_os),
        "license_spdx": license_spdx,
        "install_guidance": install_guidance,
        "env_vars": list(env_vars),
    }


PROVIDER_DEFINITIONS: dict[str, dict[str, Any]] = {
    "nexus-native": _definition(
        "nexus-native",
        display="NEXUS native Python adapters",
        license_spdx="MIT",
        install_guidance="Built into NEXUS TOOLX; no external executable is required.",
    ),
    "host-process": _definition(
        "host-process",
        display="NEXUS host-process adapter",
        license_spdx="MIT",
        install_guidance="Requires production hardened sandbox isolation; blocked until a hardened backend is configured.",
        host_os=("windows", "linux", "macos"),
    ),
    "ghidra": _definition(
        "ghidra",
        display="Ghidra",
        executables=("analyzeHeadless", "ghidraRun"),
        version_args=("--version",),
        license_spdx="Apache-2.0",
        install_guidance="Install an authorized Ghidra release with a supported JDK, then put analyzeHeadless on PATH or set GHIDRA_INSTALL_DIR.",
        env_vars=("GHIDRA_INSTALL_DIR",),
    ),
    "ida": _definition(
        "ida",
        display="IDA Pro / Hex-Rays",
        executables=("ida64", "ida", "idat64", "idat"),
        license_spdx="Proprietary",
        install_guidance="Provide an authorized IDA Pro/Hex-Rays installation and license; NEXUS does not install or activate it.",
    ),
    "hopper": _definition(
        "hopper",
        display="Hopper",
        executables=("hopper",),
        host_os=("windows", "macos"),
        license_spdx="Proprietary",
        install_guidance="Provide an authorized Hopper installation; NEXUS does not bundle or activate it.",
    ),
    "cutter": _definition(
        "cutter",
        display="Cutter",
        executables=("cutter",),
        license_spdx="GPL-3.0",
        install_guidance="Install Cutter with its configured Rizin bridge; live GUI sessions are required for some commands.",
    ),
    "rizin": _definition(
        "rizin",
        display="Rizin",
        executables=("rizin",),
        license_spdx="LGPL-3.0",
        install_guidance="Install Rizin and ensure the `rizin` command is on PATH.",
    ),
    "gdb": _definition(
        "gdb",
        display="GNU GDB",
        executables=("gdb",),
        license_spdx="GPL-3.0",
        install_guidance="Install GDB with Python support for authorized local debugging.",
    ),
    "frida": _definition(
        "frida",
        display="Frida",
        executables=("frida", "frida-ps"),
        license_spdx="LGPL-2.1",
        install_guidance="Install compatible Frida host and target components for authorized instrumentation.",
    ),
    "jadx": _definition(
        "jadx",
        display="JADX",
        executables=("jadx", "jadx-gui"),
        version_args=("--version",),
        license_spdx="Apache-2.0",
        install_guidance="Install JADX with a supported Java runtime, or configure a separately obtained JADX headless JAR.",
    ),
    "apktool": _definition(
        "apktool",
        display="Apktool",
        executables=("apktool",),
        version_args=("--version",),
        license_spdx="Apache-2.0",
        install_guidance="Install Apktool and a supported Java runtime.",
    ),
    "adb": _definition(
        "adb",
        display="Android Debug Bridge",
        executables=("adb",),
        version_args=("version",),
        license_spdx="Apache-2.0",
        install_guidance="Install Android platform-tools and configure an authorized device or emulator.",
    ),
    "apksigner": _definition(
        "apksigner",
        display="Android apksigner",
        executables=("apksigner",),
        version_args=("--version",),
        license_spdx="Apache-2.0",
        install_guidance="Install Android build-tools apksigner.",
    ),
    "objdump": _definition(
        "objdump",
        display="GNU objdump",
        executables=("objdump",),
        version_args=("--version",),
        license_spdx="GPL-3.0",
        install_guidance="Install GNU binutils objdump for the target architecture.",
    ),
    "binwalk": _definition(
        "binwalk",
        display="Binwalk",
        executables=("binwalk",),
        version_args=("--version",),
        license_spdx="MIT",
        install_guidance="Install Binwalk v3 or later for firmware extraction and inspection.",
    ),
    "playwright": _definition(
        "playwright",
        display="Playwright / browser runtime",
        executables=("node",),
        version_args=("--version",),
        license_spdx="Apache-2.0",
        install_guidance="Install Playwright and an authorized browser runtime; use only on authorized web targets.",
    ),
    "electron": _definition(
        "electron",
        display="Electron / Node runtime",
        executables=("node",),
        version_args=("--version",),
        license_spdx="MIT",
        install_guidance="Install a supported Node.js runtime and Electron analysis tooling.",
    ),
    "dotnet": _definition(
        "dotnet",
        display=".NET tooling",
        executables=("dotnet", "ilspycmd"),
        version_args=("--version",),
        license_spdx="MIT",
        install_guidance="Install the .NET SDK or authorized .NET inspection tools.",
    ),
    "jvm": _definition(
        "jvm",
        display="JVM / Java tooling",
        executables=("java",),
        version_args=("-version",),
        license_spdx="GPL-2.0-with-classpath-exception",
        install_guidance="Install a supported JDK and authorized JVM analysis tools.",
    ),
    "jeb": _definition(
        "jeb",
        display="JEB Decompiler",
        executables=("jeb", "jeb_console"),
        license_spdx="Proprietary",
        install_guidance="Provide an authorized JEB installation and license.",
    ),
    "evm": _definition(
        "evm",
        display="EVM / Solidity tooling",
        executables=("solc", "evm"),
        license_spdx="Apache-2.0-or-MIT",
        install_guidance="Install the EVM/Solidity toolchain required by the selected operation.",
    ),
    "gpu": _definition(
        "gpu",
        display="GPU artifact tooling",
        executables=("spirv-dis", "nvdisasm"),
        license_spdx="Apache-2.0-or-Proprietary",
        install_guidance="Install the vendor GPU tooling for the target instruction set.",
    ),
    "rust": _definition(
        "rust",
        display="Rust analysis tooling",
        executables=("rustc", "cargo"),
        version_args=("--version",),
        license_spdx="MIT-or-Apache-2.0",
        install_guidance="Install a Rust toolchain or use the native Rust metadata parser.",
    ),
    "go": _definition(
        "go",
        display="Go toolchain",
        executables=("go",),
        version_args=("version",),
        license_spdx="BSD-3-Clause",
        install_guidance="Install Go or use the NEXUS native Go metadata parser.",
    ),
    "wasm": _definition(
        "wasm",
        display="WebAssembly tooling",
        executables=("wasm-tools", "wasm2wat"),
        version_args=("--version",),
        license_spdx="Apache-2.0-or-MIT",
        install_guidance="Install wasm-tools or WABT for WebAssembly inspection.",
    ),
    "python": _definition(
        "python",
        display="Python tooling",
        executables=("python", "python3"),
        version_args=("--version",),
        license_spdx="PSF-2.0",
        install_guidance="Use the local Python runtime for bytecode and wheel inspection.",
    ),
    "yara": _definition(
        "yara",
        display="YARA",
        executables=("yara",),
        version_args=("--version",),
        license_spdx="BSD-3-Clause",
        install_guidance="Install YARA and a reviewed rule set.",
    ),
    "model": _definition(
        "model",
        display="ML model inspection tooling",
        executables=("python", "python3"),
        license_spdx="PSF-2.0",
        install_guidance="Use the Python runtime with the required model-format readers.",
    ),
    "signal": _definition(
        "signal",
        display="Signal recording tooling",
        executables=("python", "python3"),
        license_spdx="PSF-2.0",
        install_guidance="Use the Python runtime with the required RF/signal readers.",
    ),
    "pcap": _definition(
        "pcap",
        display="Packet capture tooling",
        executables=("tshark",),
        license_spdx="GPL-2.0",
        install_guidance="Install tshark/Wireshark or use local capture parsers.",
    ),
    "sqlite": _definition(
        "sqlite",
        display="SQLite tooling",
        executables=("sqlite3",),
        version_args=("--version",),
        license_spdx="Public-Domain",
        install_guidance="Install SQLite or use the Python sqlite3 runtime.",
    ),
    "uefi": _definition(
        "uefi",
        display="UEFI firmware tooling",
        executables=("uefi-firmware-parser", "uefiextract"),
        license_spdx="MIT-or-BSD",
        install_guidance="Install a reviewed UEFI analysis tool.",
    ),
}


def _find_executable(definition: dict[str, Any]) -> str | None:
    for env_key in definition.get("env_vars", []):
        root = os.getenv(env_key, "").strip()
        if not root:
            continue
        base = Path(root)
        for exe in definition.get("executables", []):
            for candidate in (base / exe, base / "bin" / exe, base / "support" / exe):
                if candidate.is_file():
                    return str(candidate)
    for exe in definition.get("executables", []):
        found = shutil.which(exe)
        if found:
            return found
    return None


def _safe_version_probe(executable: str, args: list[str]) -> tuple[str | None, str]:
    """Run a bounded version probe with a minimal environment and no shell."""
    if not args:
        return None, "no-version-argument"
    env = {
        key: os.environ[key]
        for key in ("PATH", "SYSTEMROOT", "WINDIR", "HOME", "USERPROFILE", "JAVA_HOME")
        if key in os.environ
    }
    try:
        proc = subprocess.run(  # noqa: S603 - fixed provider version probe, no user input, bounded timeout
            [executable, *args],
            capture_output=True,
            timeout=3,
            check=False,
            shell=False,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return None, "version-probe-timeout"
    except OSError as exc:
        return None, f"version-probe-error:{type(exc).__name__}"
    text = (proc.stdout or proc.stderr or b"").decode("utf-8", errors="replace").strip()
    text = redact_probe_text(text)[:240]
    if proc.returncode == 0 and text:
        return text, "ok"
    return None, f"exit-{proc.returncode}"


def redact_probe_text(text: str) -> str:
    from engines.reverse_engineering.native_analyzers import redact_secret_text

    return redact_secret_text(text)


def probe_provider(provider: str) -> dict[str, Any]:
    definition = PROVIDER_DEFINITIONS.get(provider)
    if definition is None:
        return {
            "provider": provider,
            "status": "UNAVAILABLE",
            "available": False,
            "reason": "unknown-provider",
            "install_guidance": "No reviewed provider adapter exists for this provider name.",
        }
    if provider == "nexus-native":
        return {
            **definition,
            "status": "VERIFIED",
            "available": True,
            "executable": None,
            "version": None,
            "reason": "in-process-python-adapter",
        }
    if provider == "host-process":
        return {
            **definition,
            "status": "BLOCKED",
            "available": False,
            "executable": None,
            "version": None,
            "reason": "hardened-sandbox-backend-unavailable",
        }
    os_name = current_os()
    if os_name not in definition["host_os"]:
        return {
            **definition,
            "status": "UNAVAILABLE",
            "available": False,
            "executable": None,
            "version": None,
            "reason": f"host-os-unsupported:{os_name}",
        }
    executable = _find_executable(definition)
    if not executable:
        return {
            **definition,
            "status": "UNAVAILABLE",
            "available": False,
            "executable": None,
            "version": None,
            "reason": "executable-not-found",
        }
    version, probe_status = _safe_version_probe(executable, definition["version_args"])
    return {
        **definition,
        "status": "AVAILABLE_UNVERIFIED",
        "available": True,
        "executable": executable,
        "version": version,
        "reason": probe_status,
    }


def provider_inventory(*, refresh: bool = True) -> list[dict[str, Any]]:
    _ = refresh
    catalog_providers = sorted({p for tool in catalog_tools() for p in tool.get("providers", [])})
    all_providers = sorted(set(catalog_providers) | set(PROVIDER_DEFINITIONS))
    return [probe_provider(provider) for provider in all_providers]


def provider_status_map() -> dict[str, dict[str, Any]]:
    return {entry["provider"]: entry for entry in provider_inventory()}


def search_catalog(
    *,
    query: str = "",
    family: str = "",
    provider: str = "",
    artifact_format: str = "",
    page: int = 1,
    page_size: int = 25,
    include_provider_status: bool = False,
) -> dict[str, Any]:
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    tokens = [token for token in query.lower().split() if token]
    statuses = provider_status_map() if include_provider_status else {}
    matches: list[dict[str, Any]] = []
    for tool in catalog_tools():
        formats = artifact_formats(tool)
        if family and tool.get("family", "").lower() != family.lower():
            continue
        if provider and provider.lower() not in {p.lower() for p in tool.get("providers", [])}:
            continue
        if artifact_format and artifact_format.lower() not in {fmt.lower() for fmt in formats}:
            continue
        haystack = " ".join(
            [
                str(tool.get("name", "")),
                str(tool.get("family", "")),
                str(tool.get("description", "")),
                " ".join(tool.get("providers", [])),
                " ".join(formats),
            ]
        ).lower()
        if tokens and not all(token in haystack for token in tokens):
            continue
        enriched = dict(tool)
        enriched["artifact_formats"] = formats
        enriched["provider_availability"] = {
            p: statuses.get(p, {}).get("status", "UNAVAILABLE") if statuses else None
            for p in tool.get("providers", [])
        }
        enriched["side_effect_warnings"] = [
            name
            for name, enabled in tool.get("effects", {}).items()
            if enabled and name != "idempotent"
        ]
        matches.append(enriched)
    total = len(matches)
    start = (page - 1) * page_size
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": matches[start : start + page_size],
    }


def current_settings_summary() -> dict[str, Any]:
    settings = get_settings()
    return {
        "production": settings.is_production,
        "sandbox_backend": settings.sandbox_backend,
        "environment": settings.app_env,
    }
