"""Lawful alternatives for the three missing proprietary REA tool binaries.

The proprietary providers are IDA Pro/Hex-Rays (``ida``), Hopper
(``hopper``), and JEB Decompiler (``jeb``). NEXUS never downloads, installs,
redistributes, or activates proprietary binaries without authorization. Their
capabilities stay explicitly unavailable, and only safe compatible
replacements implemented in-process by NEXUS are offered.

Compatible replacements:

* Hopper ``read_bytes`` -> bounded file-bound byte read
  (``nexus_re_native_read_file_bytes``)
* Hopper ``search_bytes`` -> bounded file-bound wildcard byte search
  (``nexus_re_native_search_file_bytes``)

Explicitly unsupported (no honest native substitute):

* Hopper ``address_to_file_offset`` -> requires loaded-image virtual address
  normalization from the proprietary engine.
* JEB ``open_jeb_project`` / ``list_jeb_units`` / ``decompile_jeb_item`` /
  ``inspect_jeb_client`` -> requires the licensed JEB engine.
* IDA ``search_guidance`` / ``read_guidance_section`` -> require IDA Pro and its
  REA guidance bundle.
* Frida-backed tools that list ``ida`` only as a secondary provider remain
  unsupported unless the open-source Frida provider itself is installed and
  licensed; they are never substituted by IDA.
"""

from __future__ import annotations

import hashlib
from typing import Any

from core.errors import ValidationFailureError
from core.types import Principal
from engines.reverse_engineering.catalog import catalog_tools, provider_inventory
from engines.reverse_engineering.native_analyzers import (
    MAX_FILE_BYTES,
    _read_file,
    _require,
    redact_secret_text,
    validate_local_file,
)

PROPRIETARY_PROVIDERS = ("ida", "hopper", "jeb")

PROPRIETARY_REA_BINARIES: dict[str, dict[str, Any]] = {
    "ida": {
        "provider": "ida",
        "display_name": "IDA Pro / Hex-Rays",
        "license_spdx": "Proprietary",
        "executables": ["ida64", "ida", "idat64", "idat"],
        "host_os": ["windows", "linux", "macos"],
        "required_functionality": (
            "Licensed IDA Pro/Hex-Rays installation used by REA for IDA guidance "
            "browsing and as a paired provider reference in Frida/application contracts."
        ),
        "dependency_references": {
            "provider_definition": "engines/reverse_engineering/catalog.py:PROVIDER_DEFINITIONS['ida']",
            "catalog": "registry/metadata/rea_tool_catalog.json",
            "contract_sources": [
                "src/contracts/applicationToolContracts.ts",
                "src/contracts/fridaToolContracts.ts",
                "src/contracts/native/binaryDiagnosticsToolContracts.ts",
            ],
            "rea_repository": "https://github.com/morluto/rea",
            "rea_commit": "a155cecd96e1b93a838cc278d74d9c9b45b06276",
        },
        "install_guidance": (
            "Provide an authorized IDA Pro/Hex-Rays installation and license; "
            "NEXUS does not install or activate it."
        ),
        "download_or_install": "NOT PERFORMED (no authorization)",
        "native_alternatives": [
            "Existing NEXUS-native binary layout, hardening, entropy, strings, and search adapters.",
        ],
        "unsupported_capabilities": [
            "search_guidance",
            "read_guidance_section",
            "inspect_firmware_architecture_candidates (IDA ranking unavailable; Binwalk/other providers may be used only if installed)",
        ],
    },
    "hopper": {
        "provider": "hopper",
        "display_name": "Hopper",
        "license_spdx": "Proprietary",
        "executables": ["hopper"],
        "host_os": ["windows", "macos"],
        "required_functionality": (
            "Licensed Hopper disassembler used by REA to read and search analyzed "
            "memory and translate normalized virtual addresses to file offsets."
        ),
        "dependency_references": {
            "provider_definition": "engines/reverse_engineering/catalog.py:PROVIDER_DEFINITIONS['hopper']",
            "catalog": "registry/metadata/rea_tool_catalog.json",
            "contract_sources": ["src/contracts/hopperMemoryContracts.ts"],
            "rea_repository": "https://github.com/morluto/rea",
            "rea_commit": "a155cecd96e1b93a838cc278d74d9c9b45b06276",
        },
        "install_guidance": (
            "Provide an authorized Hopper installation; NEXUS does not bundle or activate it."
        ),
        "download_or_install": "NOT PERFORMED (no authorization)",
        "native_alternatives": [
            "Compatible replacement: bounded local-file byte read (file offset based).",
            "Compatible replacement: bounded local-file wildcard byte search (file offset based).",
        ],
        "compatible_replacements": {
            "read_bytes": "nexus_re_native_read_file_bytes",
            "search_bytes": "nexus_re_native_search_file_bytes",
        },
        "unsupported_capabilities": [
            "address_to_file_offset (requires proprietary loaded-image address normalization)",
        ],
    },
    "jeb": {
        "provider": "jeb",
        "display_name": "JEB Decompiler",
        "license_spdx": "Proprietary",
        "executables": ["jeb", "jeb_console"],
        "host_os": ["windows", "linux", "macos"],
        "required_functionality": (
            "Licensed JEB engine used by REA for project opening, unit listing, "
            "client inspection, and decompilation of Dalvik/Java/native items."
        ),
        "dependency_references": {
            "provider_definition": "engines/reverse_engineering/catalog.py:PROVIDER_DEFINITIONS['jeb']",
            "catalog": "registry/metadata/rea_tool_catalog.json",
            "contract_sources": ["src/contracts/jeb/jebToolContracts.ts"],
            "rea_repository": "https://github.com/morluto/rea",
            "rea_commit": "a155cecd96e1b93a838cc278d74d9c9b45b06276",
        },
        "install_guidance": "Provide an authorized JEB installation and license.",
        "download_or_install": "NOT PERFORMED (no authorization)",
        "native_alternatives": [],
        "unsupported_capabilities": [
            "open_jeb_project",
            "list_jeb_units",
            "decompile_jeb_item",
            "inspect_jeb_client",
        ],
    },
}


def _tools_for_provider(provider: str) -> list[str]:
    return sorted(
        str(tool.get("name"))
        for tool in catalog_tools()
        if provider in (tool.get("providers") or [])
    )


def proprietary_binaries_report(*, include_inventory: bool = True) -> dict[str, Any]:
    """Return exact identification, licensing, references, and lawful alternatives."""
    inventory = {item["provider"]: item for item in provider_inventory()} if include_inventory else {}
    binaries: dict[str, Any] = {}
    for provider in PROPRIETARY_PROVIDERS:
        entry = dict(PROPRIETARY_REA_BINARIES[provider])
        entry["catalog_tools"] = _tools_for_provider(provider)
        entry["catalog_tool_count"] = len(entry["catalog_tools"])
        if inventory:
            status = inventory.get(provider, {})
            entry["current_status"] = status.get("status", "UNAVAILABLE")
            entry["available"] = bool(status.get("available", False))
            entry["status_reason"] = status.get("reason", "unknown")
        binaries[provider] = entry
    return {
        "policy": (
            "No download, installation, redistribution, or activation of proprietary "
            "binaries without explicit authorization. Missing binaries are never "
            "reported as available or verified."
        ),
        "count": len(PROPRIETARY_PROVIDERS),
        "binaries": binaries,
        "compatible_native_replacements": {
            "nexus_re_native_read_file_bytes": {
                "replaces": ["hopper.read_bytes"],
                "scope": "bounded local file bytes at a nonnegative file offset",
                "limitation": "Does not translate loaded-image virtual addresses.",
            },
            "nexus_re_native_search_file_bytes": {
                "replaces": ["hopper.search_bytes"],
                "scope": "bounded local file masked byte search with ?? wildcards",
                "limitation": "Searches file bytes; does not model initialized memory sections.",
            },
        },
        "explicitly_unsupported": {
            "hopper.address_to_file_offset": "Requires proprietary loaded-image address normalization.",
            "jeb.open_jeb_project": "Requires licensed JEB engine.",
            "jeb.list_jeb_units": "Requires licensed JEB engine.",
            "jeb.decompile_jeb_item": "Requires licensed JEB engine.",
            "jeb.inspect_jeb_client": "Requires licensed JEB engine.",
            "ida.search_guidance": "Requires IDA Pro/Hex-Rays and REA guidance bundle.",
            "ida.read_guidance_section": "Requires IDA Pro/Hex-Rays and REA guidance bundle.",
        },
    }


# ---------------------------------------------------------------------------
# Compatible native replacements (lawful, in-process, bounded)
# ---------------------------------------------------------------------------

MAX_READ_BYTES = 4096
MAX_SEARCH_PATTERN_BYTES = 64
MAX_SEARCH_MATCHES = 200


def nexus_re_native_read_file_bytes(params: dict[str, Any], principal: Principal, _db: Any) -> dict[str, Any]:
    """Bounded file-offset byte read (compatible replacement for hopper.read_bytes)."""
    _require(principal, "reverse_engineering:analyze")
    path = validate_local_file(params.get("path"), max_bytes=MAX_FILE_BYTES)
    try:
        offset = int(params.get("offset", 0))
        length = int(params.get("length", 256))
    except (TypeError, ValueError) as exc:
        raise ValidationFailureError("offset and length must be integers.") from exc
    if offset < 0:
        raise ValidationFailureError("offset must be a nonnegative integer.")
    if length < 1 or length > MAX_READ_BYTES:
        raise ValidationFailureError(f"length must be between 1 and {MAX_READ_BYTES}.")
    data = _read_file(path)
    chunk = data[offset : offset + length]
    preview = redact_secret_text(
        "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
    )
    return {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "file_size_bytes": len(data),
        "offset": offset,
        "length": len(chunk),
        "truncated": offset + length < len(data),
        "bytes_hex": chunk.hex(),
        "printable_preview": preview,
        "replacement_for": "hopper.read_bytes",
        "note": "File-offset based replacement; virtual addresses must be mapped by binary layout metadata first.",
    }


def _compile_mask_pattern(raw_pattern: Any) -> tuple[bytes, list[int]]:
    if not isinstance(raw_pattern, str) or not raw_pattern.strip():
        raise ValidationFailureError("pattern is required (hex byte pairs with ?? wildcards).")
    tokens = raw_pattern.strip().split()
    if len(tokens) > MAX_SEARCH_PATTERN_BYTES:
        raise ValidationFailureError(f"pattern exceeds {MAX_SEARCH_PATTERN_BYTES} bytes.")
    pattern = bytearray()
    mask: list[int] = []
    for token_part in tokens:
        if len(token_part) != 2:
            raise ValidationFailureError("each pattern token must be two hex chars or ??.")
        if token_part == "??":  # noqa: S105 - wildcard marker, not a secret
            pattern.append(0)
            mask.append(0)
            continue
        try:
            value = int(token_part, 16)
        except ValueError as exc:
            raise ValidationFailureError("pattern contains a non-hex token.") from exc
        pattern.append(value)
        mask.append(1)
    if not any(mask):
        raise ValidationFailureError("pattern must include at least one concrete byte.")
    return bytes(pattern), mask


def nexus_re_native_search_file_bytes(params: dict[str, Any], principal: Principal, _db: Any) -> dict[str, Any]:
    """Bounded masked byte search over local file bytes (replaces hopper.search_bytes)."""
    _require(principal, "reverse_engineering:analyze")
    path = validate_local_file(params.get("path"), max_bytes=MAX_FILE_BYTES)
    pattern, mask = _compile_mask_pattern(params.get("pattern"))
    try:
        start = int(params.get("offset", 0))
    except (TypeError, ValueError) as exc:
        raise ValidationFailureError("offset must be an integer.") from exc
    if start < 0:
        raise ValidationFailureError("offset must be a nonnegative integer.")
    limit = max(1, min(int(params.get("limit", 50)), MAX_SEARCH_MATCHES))
    data = _read_file(path)
    concrete = [(index, pattern[index]) for index, enabled in enumerate(mask) if enabled]
    matches: list[dict[str, Any]] = []
    truncated = False
    plen = len(pattern)
    position = start
    while position <= len(data) - plen:
        found = True
        for index, value in concrete:
            if data[position + index] != value:
                found = False
                break
        if found:
            if len(matches) >= limit:
                truncated = True
                break
            matches.append(
                {
                    "offset": position,
                    "bytes_hex": data[position : position + plen].hex(),
                }
            )
            position += plen
        else:
            position += 1
    return {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "file_size_bytes": len(data),
        "pattern": pattern.hex(),
        "mask": "".join("1" if m else "0" for m in mask),
        "offset": start,
        "limit": limit,
        "count": len(matches),
        "truncated": truncated,
        "matches": matches,
        "replacement_for": "hopper.search_bytes",
        "note": "File-byte search replacement; does not model loaded-image initialized memory.",
    }


NATIVE_REPLACEMENT_HANDLERS = {
    "nexus.re.native.read_file_bytes": nexus_re_native_read_file_bytes,
    "nexus.re.native.search_file_bytes": nexus_re_native_search_file_bytes,
}

__all__ = [
    "NATIVE_REPLACEMENT_HANDLERS",
    "PROPRIETARY_PROVIDERS",
    "PROPRIETARY_REA_BINARIES",
    "nexus_re_native_read_file_bytes",
    "nexus_re_native_search_file_bytes",
    "proprietary_binaries_report",
]
