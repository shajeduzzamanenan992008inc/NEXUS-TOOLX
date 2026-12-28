"""Build the Mission 28 REA tool inventory from the vendored source tree.

This script reads only the local NEXUS tree. It never starts REA, never uses
npx, and never connects to an MCP server. It extracts tool contracts from the
vendored `src/contracts` tree and reconciles them with the recorded advertised
tool snapshots in `scripts/verify/advertised-schemas/tools/*.json`.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = ROOT / "src" / "contracts"
SNAPSHOT_DIR = ROOT / "scripts" / "verify" / "advertised-schemas" / "tools"
OUT_DIR = ROOT / "reports" / "mission28"
CATALOG_PATH = ROOT / "registry" / "metadata" / "rea_tool_catalog.json"

REA_REPOSITORY = "https://github.com/morluto/rea"
REA_COMMIT = "a155cecd96e1b93a838cc278d74d9c9b45b06276"
VENDORED_PACKAGE_VERSION = "7.1.0"

NAME_IN_OBJECT = re.compile(r'\bname:\s*["\']([a-z][a-z0-9_]*)["\']')
NAME_CONST_OBJECT = re.compile(r'\bname:\s*([A-Z][A-Z0-9_]+)')
EXPORT_STRING_CONST = re.compile(r'export const ([A-Z][A-Z0-9_]+)\s*=\s*["\']([a-z][a-z0-9_]*)["\']\s*as const')
HELPER_CALL = re.compile(
    r'\b(official|enhanced|session|functionWorkflow|ledger|providerTool|contract|native|artifact|workflow|managed)\(' 
    r'\s*\n?\s*["\']([a-z][a-z0-9_]*)["\']'
)
DESC_AFTER_NAME = re.compile(
    r'(?:description:\s*)?(?:\(\s*)?(["\'])(.*?)\1',
    re.S,
)
DESCRIPTION_FIELD = re.compile(r'description:\s*\n?\s*(["\'])(.*?)\1', re.S)

EFFECT_NAMES = (
    "mutatesTarget",
    "mutatesSession",
    "writesFilesystem",
    "launchesProcess",
    "accessesNetwork",
    "changesUiState",
    "mayDiscardData",
    "executesForeignCode",
    "mutatesDevice",
    "idempotent",
)

CRITICAL_NAME_HINTS = (
    "rizin_command",
    "cutter_command",
    "frida",
    "gdb",
    "adb_shell",
    "run_frida",
    "runscript",
    "inject",
    "write_memory",
    "set_reg",
    "breakpoint",
)
ELEVATED_NAME_HINTS = (
    "debug",
    "trace",
    "capture",
    "decompile",
    "emulate",
    "build",
    "execute",
    "run_",
    "install",
    "sign",
    "dump",
    "extract",
)

PROVIDER_RULES: list[tuple[tuple[str, ...], str]] = [
    (("ghidra",), "ghidra"),
    (("ida",), "ida"),
    (("hopper",), "hopper"),
    (("cutter",), "cutter"),
    (("rizin",), "rizin"),
    (("gdb",), "gdb"),
    (("frida",), "frida"),
    (("jadx",), "jadx"),
    (("apktool",), "apktool"),
    (("adb",), "adb"),
    (("apk_signature", "apk_signature"), "apksigner"),
    (("browser", "playwright", "web_runtime", "web_network", "web-"), "playwright"),
    (("electron",), "electron"),
    (("pcap",), "pcap"),
    (("sqlite",), "sqlite"),
    (("firmware",), "binwalk"),
    (("uefi",), "uefi"),
    (("objdump",), "objdump"),
    (("dotnet", "managed", "il2cpp"), "dotnet"),
    (("jvm", "jvm-", "java-", "-java"), "jvm"),
    (("jeb",), "jeb"),
    (("evm", "solidity"), "evm"),
    (("gpu",), "gpu"),
    (("rust",), "rust"),
    (("go-", "go_", "go/"), "go"),
    (("wasm",), "wasm"),
    (("python",), "python"),
    (("yara",), "yara"),
    (("model",), "model"),
    (("signal",), "signal"),
]


def _first_index(text: str, start: int, tokens: tuple[str, ...]) -> int:
    positions = [pos for token in tokens if (pos := text.find(token, start)) != -1]
    return min(positions) if positions else len(text)


def _effects(block: str) -> dict[str, bool]:
    out: dict[str, bool] = {}
    for effect in EFFECT_NAMES:
        out[effect] = bool(re.search(rf"\b{effect}\s*:\s*true\b", block))
    return out


def _clean_description(raw: str) -> str:
    text = raw.replace("\\n", " ").replace("\\`", "`").replace('\\"', '"').replace("\\'", "'")
    return re.sub(r"\s+", " ", text).strip()[:1200]


def _family_for(path: Path) -> str:
    rel = path.relative_to(CONTRACTS_DIR).as_posix()
    if "/" in rel:
        return rel.split("/", 1)[0].replace("_", "-")
    stem = path.stem
    for suffix in ("ToolContracts", "toolContracts", "Contract", "Contracts"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
    stem = stem.replace("Contracts", "")
    if not stem or stem in {"tool", "openBinaryTool", "javascriptApplication", "catalog"}:
        return "application" if stem in {"openBinaryTool", "javascriptApplication", "catalog"} else "general"
    return re.sub(r"(?<!^)(?=[A-Z])", "-", stem).lower()


def _providers_for(name: str, family: str, block: str) -> list[str]:
    haystack = f"{family} {name}".lower()
    providers: list[str] = []
    for tokens, provider in PROVIDER_RULES:
        if any(token in haystack or token in name.lower() for token in tokens):
            if provider not in providers:
                providers.append(provider)
    if name in {"inspect_binary_layout"}:
        return ["nexus-native"]
    if not providers:
        if any(word in block for word in ("launchesProcess: true", "executesForeignCode: true", "mutatesDevice: true")):
            providers = ["host-process"]
        else:
            providers = ["nexus-native"]
    return providers


def _risk(effects: dict[str, bool], name: str) -> tuple[str, bool, bool]:
    lower = name.lower()
    critical = (
        any(h in lower for h in CRITICAL_NAME_HINTS)
        or bool(effects.get("executesForeignCode"))
        or bool(effects.get("mutatesDevice"))
        or ("command" in lower and effects.get("launchesProcess"))
    )
    elevated = (
        critical
        or bool(effects.get("mayDiscardData"))
        or bool(effects.get("mutatesTarget"))
        or bool(effects.get("launchesProcess"))
        or bool(effects.get("writesFilesystem"))
        or any(h in lower for h in ELEVATED_NAME_HINTS)
    )
    destructive = bool(
        effects.get("mayDiscardData")
        or effects.get("executesForeignCode")
        or effects.get("mutatesDevice")
        or any(h in lower for h in CRITICAL_NAME_HINTS)
    )
    return ("critical" if critical else "elevated" if elevated else "read-only"), elevated, destructive


def _required_scopes(effects: dict[str, bool], name: str, risk: str) -> list[str]:
    scopes = ["tools:read"]
    if any(word in name.lower() for word in ("debug", "frida", "command", "execute", "capture")):
        scopes.append("reverse_engineering:analyze")
    if risk in {"elevated", "critical"}:
        scopes.append("reverse_engineering:execute")
    return sorted(set(scopes))


def _contract_block(text: str, start: int) -> str:
    end = _first_index(
        text,
        start + 10,
        (
            "\n  {\n    name:",
            "\n  {\n    ...",
            "\n  official(",
            "\n  enhanced(",
            "\n  session(",
            "\n  functionWorkflow(",
            "\n] as const",
            "\n} as const satisfies",
        ),
    )
    return text[start:end]


def _add(
    found: dict[str, dict],
    *,
    name: str,
    path: Path,
    helper: str | None,
    block: str,
) -> None:
    if name in found:
        return
    rel = path.relative_to(ROOT).as_posix()
    family = _family_for(path)
    desc_match = DESCRIPTION_FIELD.search(block)
    if desc_match is None:
        # Helper-built contracts pass description as their longest string literal.
        literals = [
            m.group(2)
            for m in re.finditer(r'(["\'`])(.*?)\1', block, re.S)
            if m.group(2).strip() and m.group(2).strip() != name
        ]
        desc_raw = max(literals, key=len) if literals else ""
    else:
        desc_raw = desc_match.group(2)
    desc = _clean_description(desc_raw) if desc_raw else f"REA-derived tool `{name}` ({family})."
    if len(desc) < 12:
        desc = f"REA-derived tool `{name}` ({family})."
    effects = _effects(block)
    risk, elevated, destructive = _risk(effects, name)
    providers = _providers_for(name, family, block)
    found[name] = {
        "original_tool_name": name,
        "canonical_tool_id": f"nexus.re.{name}",
        "namespace": "nexus.re",
        "name": name,
        "source_path": rel,
        "family": family,
        "contract_style": helper or "object",
        "description": desc,
        "effects": effects,
        "risk_level": risk,
        "elevated_risk": elevated,
        "destructive": destructive,
        "required_permissions": _required_scopes(effects, name, risk),
        "providers": providers,
        "host_os": ["windows", "linux", "macos"],
        "source_repository": REA_REPOSITORY,
        "source_commit": REA_COMMIT,
        "vendored_package_version": VENDORED_PACKAGE_VERSION,
        "license_spdx": "MIT",
        "input_schema": {
            "type": "object",
            "description": f"Source adapter input schema for `{name}`; exact Zod schema is in {rel}.",
            "properties": {},
            "additionalProperties": True,
        },
        "output_schema": {
            "type": "object",
            "description": f"Source adapter output for `{name}`; provider evidence follows the NEXUS adapter contract.",
            "additionalProperties": True,
        },
        "source_excerpt_sha256": hashlib.sha256(block.encode("utf-8")).hexdigest(),
    }


def extract_source_contracts() -> dict[str, dict]:
    found: dict[str, dict] = {}
    const_values: dict[str, str] = {"NTFS_JOURNAL_OPERATION": "inspect_ntfs_journal"}
    contract_files = sorted(
        p
        for p in CONTRACTS_DIR.rglob("*.ts")
        if not p.name.endswith(".test.ts")
        and not p.name.endswith(".d.ts")
        and "fixture" not in p.name.lower()
    )
    for path in contract_files:
        text = path.read_text(encoding="utf-8", errors="replace")
        is_contract_file = (
            path.name.endswith("ToolContracts.ts")
            or path.name.endswith("toolContracts.ts")
            or path.name.endswith("Contracts.ts")
            or "Contract.ts" in path.name
            or "TOOL_CONTRACTS" in text
            or "satisfies ToolContract" in text
            or "DISCOVER_TOOLS" in text
        )
        if not is_contract_file:
            continue
        for const_match in NAME_CONST_OBJECT.finditer(text):
            value = const_values.get(const_match.group(1))
            if value:
                block = _contract_block(text, const_match.start())
                _add(found, name=value, path=path, helper=None, block=block)
        # Object-literal contracts, including single-contract files.
        for match in NAME_IN_OBJECT.finditer(text):
            name = match.group(1)
            start = match.start()
            block = _contract_block(text, start)
            # Exclude known non-tool example values and schema status literals.
            if name in {"grafana", "open", "held", "failed", "inspect_macho_example"}:
                continue
            _add(found, name=name, path=path, helper=None, block=block)
        # Helper-built contracts: official("x", ...), session("x", ...), etc.
        for match in HELPER_CALL.finditer(text):
            helper, name = match.groups()
            start = match.start()
            block = _contract_block(text, start)
            if helper == "contract" and "toolContractMetadata" not in block:
                continue
            _add(found, name=name, path=path, helper=helper, block=block)
    return found


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)

    source_contracts = extract_source_contracts()
    snapshots = {p.stem for p in SNAPSHOT_DIR.glob("*.json")}
    source_names = set(source_contracts)
    missing_from_source = sorted(snapshots - source_names)
    missing_from_snapshot = sorted(source_names - snapshots)

    snapshot_only: list[dict] = []
    for name in missing_from_source:
        snapshot_only.append(
            {
                "original_tool_name": name,
                "canonical_tool_id": f"nexus.re.{name}",
                "namespace": "nexus.re",
                "name": name,
                "source_path": f"scripts/verify/advertised-schemas/tools/{name}.json",
                "family": "snapshot-only",
                "contract_style": "snapshot-only",
                "description": "Earlier advertised REA schema snapshot; no matching current contract name was found by the local extractor.",
                "effects": {effect: False for effect in EFFECT_NAMES},
                "risk_level": "unknown",
                "elevated_risk": False,
                "destructive": False,
                "required_permissions": ["tools:read"],
                "providers": ["nexus-native"],
                "host_os": ["windows", "linux", "macos"],
                "source_repository": REA_REPOSITORY,
                "source_commit": REA_COMMIT,
                "vendored_package_version": VENDORED_PACKAGE_VERSION,
                "license_spdx": "MIT",
                "input_schema": {"type": "object", "additionalProperties": True},
                "output_schema": {"type": "object", "additionalProperties": True},
                "source_excerpt_sha256": hashlib.sha256(name.encode("utf-8")).hexdigest(),
                "redistribution_status": "snapshot-unverified",
                "integration_status": "temporary-source-unverified",
            }
        )

    inventory: list[dict] = []
    for name in sorted(source_names):
        item = source_contracts[name]
        item["redistribution_status"] = "eligible-mit-source"
        item["integration_status"] = "cataloged-temporary-pending-verification"
        inventory.append(item)

    payload = {
        "schema_version": "1.0",
        "generated_by": "scripts/mission28_build_inventory.py",
        "source_repository": REA_REPOSITORY,
        "reference_head_observed": REA_COMMIT,
        "vendored_package_version": VENDORED_PACKAGE_VERSION,
        "source_contract_files_with_contracts": len(
            {
                item["source_path"]
                for item in inventory
                if item["contract_style"] != "snapshot-only"
            }
        ),
        "source_contract_count": len(source_names),
        "advertised_snapshot_count": len(snapshots),
        "snapshot_only_count": len(snapshot_only),
        "snapshot_only_names": missing_from_source,
        "source_only_names": missing_from_snapshot,
        "tools": inventory,
        "snapshot_only_tools": snapshot_only,
    }
    CATALOG_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT_DIR / "rea_tool_inventory.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "source_contract_count": len(source_names),
                "snapshot_count": len(snapshots),
                "snapshot_only_count": len(missing_from_source),
                "source_only_count": len(missing_from_snapshot),
                "snapshot_only_sample": missing_from_source[:25],
                "source_only_sample": missing_from_snapshot[:25],
                "catalog": str(CATALOG_PATH),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
