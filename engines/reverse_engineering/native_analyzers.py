"""NEXUS-native reverse-engineering adapters.

These handlers are implemented in Python inside NEXUS TOOLX. They do not launch
REA, npx, an external MCP server, or user-supplied commands. They only read
bounded local files or inline API descriptions and return structured evidence.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import struct
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from core.errors import SecurityViolationError, ValidationFailureError
from core.types import Principal
from execution.permissions.rbac import require_scope

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_SPEC_BYTES = 4 * 1024 * 1024
MAX_STRINGS = 50_000
MAX_STRING_LENGTH = 4096

_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bAKIA[A-Z0-9]{16}\b"),
    re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*[^\s\"',;]{4,}"),
)


def redact_secret_text(text: str) -> str:
    """Redact common credential forms before returning or logging text."""
    redacted = text
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def _require(principal: Principal, scope: str) -> None:
    require_scope(principal, scope)


def validate_local_file(path_value: Any, *, max_bytes: int = MAX_FILE_BYTES) -> Path:
    """Validate a local analysis target and fail closed on unsafe paths."""
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValidationFailureError("A local file path is required.")
    raw = path_value.strip()
    if "\x00" in raw or "://" in raw:
        raise SecurityViolationError("Only local filesystem paths are accepted; URLs are blocked.")
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise SecurityViolationError("Analysis targets must be absolute local paths.")
    if ".." in candidate.parts:
        raise SecurityViolationError("Path traversal segments are not allowed.")
    if candidate.is_symlink():
        raise SecurityViolationError("Symbolic-link analysis targets are not allowed.")
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValidationFailureError("Analysis target does not exist.") from exc
    except OSError as exc:
        raise ValidationFailureError("Analysis target cannot be accessed.") from exc
    if resolved.is_symlink() or not resolved.is_file():
        raise ValidationFailureError("Analysis target must be a regular file.")
    allowed_root = os.getenv("NEXUS_RE_ANALYSIS_ROOT", "").strip()
    if allowed_root:
        root = Path(allowed_root).resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise SecurityViolationError("Analysis target is outside the configured analysis root.") from exc
    try:
        size = resolved.stat().st_size
    except OSError as exc:
        raise ValidationFailureError("Analysis target size cannot be read.") from exc
    if size > max_bytes:
        raise ValidationFailureError(f"Analysis target exceeds the {max_bytes} byte limit.")
    return resolved


def _read_file(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ValidationFailureError("Analysis target cannot be read.") from exc


def _u16(data: bytes, offset: int, endian: str = "<") -> int | None:
    if offset < 0 or offset + 2 > len(data):
        return None
    return struct.unpack_from(f"{endian}H", data, offset)[0]


def _u32(data: bytes, offset: int, endian: str = "<") -> int | None:
    if offset < 0 or offset + 4 > len(data):
        return None
    return struct.unpack_from(f"{endian}I", data, offset)[0]


def _u64(data: bytes, offset: int, endian: str = "<") -> int | None:
    if offset < 0 or offset + 8 > len(data):
        return None
    return struct.unpack_from(f"{endian}Q", data, offset)[0]


def _cstring(data: bytes, offset: int, limit: int = 256) -> str:
    if offset < 0 or offset >= len(data):
        return ""
    raw = data[offset : offset + limit].split(b"\x00", 1)[0]
    return raw.decode("utf-8", errors="replace")


def _pe_layout(data: bytes) -> dict[str, Any]:
    e_lfanew = _u32(data, 0x3C)
    if e_lfanew is None or e_lfanew < 0 or e_lfanew + 24 > len(data) or data[e_lfanew : e_lfanew + 4] != b"PE\x00\x00":
        return {"format": "PE (truncated or invalid header)", "valid": False}
    machine, section_count, timestamp, _, _, opt_size, characteristics = struct.unpack_from(
        "<HHIIIHH", data, e_lfanew + 4
    )
    opt_offset = e_lfanew + 24
    magic = _u16(data, opt_offset)
    is_plus = magic == 0x20B
    dll_chars = _u16(data, opt_offset + (70 if is_plus else 70)) or 0
    subsystem = _u16(data, opt_offset + (68 if is_plus else 70)) or 0
    is_dll = bool(characteristics & 0x2000)
    sections: list[dict[str, Any]] = []
    table = opt_offset + opt_size
    for index in range(min(section_count, 256)):
        base = table + index * 40
        if base + 40 > len(data):
            break
        name = data[base : base + 8].split(b"\x00", 1)[0].decode("ascii", errors="replace")
        vsize, vaddr, raw_size, raw_ptr, _, _, _, _, sec_chars = struct.unpack_from(
            "<IIIIIIHHI", data, base + 8
        )
        sections.append(
            {
                "name": name,
                "virtual_size": vsize,
                "virtual_address": vaddr,
                "raw_size": raw_size,
                "raw_pointer": raw_ptr,
                "characteristics": hex(sec_chars),
            }
        )
    return {
        "format": "PE32+" if is_plus else "PE32",
        "valid": True,
        "machine": hex(machine),
        "section_count": section_count,
        "timestamp": timestamp,
        "is_dll": is_dll,
        "characteristics": hex(characteristics),
        "subsystem": subsystem,
        "dll_characteristics": hex(dll_chars),
        "sections": sections,
    }


def _elf_layout(data: bytes) -> dict[str, Any]:
    if len(data) < 52 or data[:4] != b"\x7fELF":
        return {"format": "ELF (truncated or invalid header)", "valid": False}
    ei_class = data[4]
    ei_data = data[5]
    endian = "<" if ei_data == 1 else ">"
    is_64 = ei_class == 2
    if is_64 and len(data) < 64:
        return {"format": "ELF64 (truncated header)", "valid": False}
    if is_64:
        e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from(
            f"{endian}HHIQQQIHHHHHH", data, 16
        )
    else:
        e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from(
            f"{endian}HHIIIIIHHHHHH", data, 16
        )
    sections: list[dict[str, Any]] = []
    shstr_off = 0
    shstr_size = 0
    if e_shoff and e_shentsize and e_shoff + e_shnum * e_shentsize <= len(data):
        if is_64:
            sh_fmt = f"{endian}IIQQQQIIQQ"
            sh_size = 64
        else:
            sh_fmt = f"{endian}IIIIIIIIII"
            sh_size = 40
        raw_sections = []
        for i in range(min(e_shnum, 512)):
            off = e_shoff + i * e_shentsize
            if off + sh_size > len(data):
                break
            fields = struct.unpack_from(sh_fmt, data, off)
            raw_sections.append(fields)
        if 0 <= e_shstrndx < len(raw_sections):
            str_sec = raw_sections[e_shstrndx]
            shstr_off = str_sec[4]
            shstr_size = str_sec[5]
        for fields in raw_sections:
            name_idx, name, sh_type, flags, addr, offset, size = fields[:7]
            sec_name = ""
            if shstr_off and name_idx < shstr_size and shstr_off + name_idx < len(data):
                sec_name = _cstring(data, shstr_off + name_idx, 128)
            sections.append(
                {
                    "name": sec_name,
                    "type": sh_type,
                    "flags": hex(flags),
                    "address": hex(addr),
                    "offset": offset,
                    "size": size,
                }
            )
    segments: list[dict[str, Any]] = []
    if e_phoff and e_phentsize and e_phoff + e_phnum * e_phentsize <= len(data):
        for i in range(min(e_phnum, 256)):
            off = e_phoff + i * e_phentsize
            if is_64 and off + 64 <= len(data):
                p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from(
                    f"{endian}IIQQQQQQ", data, off
                )
            elif not is_64 and off + 32 <= len(data):
                p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from(
                    f"{endian}IIIIIIII", data, off
                )
            else:
                break
            segments.append(
                {
                    "type": hex(p_type),
                    "flags": hex(p_flags),
                    "offset": p_offset,
                    "virtual_address": hex(p_vaddr),
                    "file_size": p_filesz,
                    "mem_size": p_memsz,
                    "align": hex(p_align),
                }
            )
    return {
        "format": "ELF64" if is_64 else "ELF32",
        "valid": True,
        "endianness": "little" if endian == "<" else "big",
        "type": e_type,
        "machine": e_machine,
        "entry_point": hex(e_entry),
        "flags": hex(e_flags),
        "section_count": e_shnum,
        "segment_count": e_phnum,
        "sections": sections,
        "segments": segments,
    }


def _macho_layout(data: bytes) -> dict[str, Any]:
    magic = data[:4]
    if magic == b"\xca\xfe\xba\xbe" and len(data) >= 8:
        endian = ">"
        nfat = _u32(data, 4, endian) or 0
        arches = []
        for i in range(min(nfat, 32)):
            off = 8 + i * 20
            if off + 20 > len(data):
                break
            cputype, cpusubtype, offset, size, align = struct.unpack_from(f"{endian}IIIII", data, off)
            arches.append(
                {"cputype": hex(cputype), "cpusubtype": hex(cpusubtype), "offset": offset, "size": size, "align": align}
            )
        return {"format": "Mach-O Universal (fat)", "valid": True, "architectures": arches}
    if magic in {b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf"}:
        endian = "<" if magic[0] in {0xCE, 0xCF} else ">"
        is_64 = magic in {b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"}
        header_size = 32 if is_64 else 28
        if len(data) < header_size:
            return {"format": "Mach-O (truncated header)", "valid": False}
        if is_64:
            cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, _ = struct.unpack_from(f"{endian}IIIIIII", data, 4)
        else:
            cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags = struct.unpack_from(f"{endian}IIIIII", data, 4)
        return {
            "format": "Mach-O 64" if is_64 else "Mach-O 32",
            "valid": True,
            "endianness": "little" if endian == "<" else "big",
            "cputype": hex(cputype),
            "cpusubtype": hex(cpusubtype),
            "filetype": filetype,
            "ncmds": ncmds,
            "sizeofcmds": sizeofcmds,
            "flags": hex(flags),
        }
    return {"format": "unknown", "valid": False}


def _layout_for(data: bytes) -> dict[str, Any]:
    if data[:2] == b"MZ":
        return _pe_layout(data)
    if data[:4] == b"\x7fELF":
        return _elf_layout(data)
    return _macho_layout(data)


def inspect_binary_layout(params: dict[str, Any], principal: Principal, _db: Any) -> dict[str, Any]:
    _require(principal, "reverse_engineering:analyze")
    _require(principal, "reverse_engineering:execute")
    path = validate_local_file(params.get("path"))
    data = _read_file(path)
    layout = _layout_for(data)
    payload: dict[str, Any] = {
        "path": str(path),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "magic_hex": data[:16].hex(),
        "layout": layout,
    }
    if layout.get("valid") and layout.get("format") == "PE32+":
        payload["isolation_note"] = "Static header/section reading only; target image was not loaded or executed."
    return payload


def _pe_hardening(data: bytes) -> dict[str, Any] | None:
    e_lfanew = _u32(data, 0x3C)
    if e_lfanew is None or e_lfanew < 0 or e_lfanew + 24 > len(data) or data[e_lfanew : e_lfanew + 4] != b"PE\x00\x00":
        return None
    opt = e_lfanew + 24
    magic = _u16(data, opt)
    if magic not in {0x10B, 0x20B}:
        return None
    is_plus = magic == 0x20B
    dll_chars = _u16(data, opt + 70) or 0
    return {
        "aslr": bool(dll_chars & 0x40),
        "high_entropy_va": bool(dll_chars & 0x20) if is_plus else False,
        "nx_compat": bool(dll_chars & 0x100),
        "force_integrity": bool(dll_chars & 0x80),
        "guard_cf": bool(dll_chars & 0x4000),
        "no_seh": bool(dll_chars & 0x400),
    }


def _elf_hardening(data: bytes, layout: dict[str, Any]) -> dict[str, Any]:
    segments = layout.get("segments") or []
    flags_by_type = {segment["type"]: int(segment["flags"], 16) for segment in segments}
    gnu_stack = flags_by_type.get("0x6474e551")
    gnu_relro = "0x6474e552" in flags_by_type
    return {
        "pie": layout.get("type") == 3,
        "nx_stack": bool(gnu_stack is not None and not (gnu_stack & 0x1)),
        "gnu_relro": gnu_relro,
        "stack_executable": bool(gnu_stack is not None and (gnu_stack & 0x1)),
    }


def inspect_binary_hardening(params: dict[str, Any], principal: Principal, _db: Any) -> dict[str, Any]:
    _require(principal, "reverse_engineering:analyze")
    path = validate_local_file(params.get("path"))
    data = _read_file(path)
    layout = _layout_for(data)
    fmt = layout.get("format", "unknown")
    if fmt.startswith("PE"):
        findings = _pe_hardening(data)
    elif fmt.startswith("ELF"):
        findings = _elf_hardening(data, layout)
    else:
        findings = None
    return {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "format": fmt,
        "hardening": findings,
        "coverage": "bounded static header checks" if findings is not None else "unsupported in this native adapter",
    }


def _shannon_entropy(counts: Counter[int], total: int) -> float:
    if total <= 0:
        return 0.0
    entropy = 0.0
    for count in counts.values():
        if count:
            p = count / total
            entropy -= p * math.log2(p)
    return round(entropy, 6)


def inspect_byte_entropy(params: dict[str, Any], principal: Principal, _db: Any) -> dict[str, Any]:
    _require(principal, "reverse_engineering:analyze")
    path = validate_local_file(params.get("path"))
    window_size = max(256, min(int(params.get("window_bytes", 4096)), 65536))
    data = _read_file(path)
    overall = Counter(data)
    windows: list[dict[str, Any]] = []
    for offset in range(0, len(data), window_size):
        chunk = data[offset : offset + window_size]
        if not chunk:
            continue
        windows.append({"offset": offset, "size": len(chunk), "entropy": _shannon_entropy(Counter(chunk), len(chunk))})
    top = sorted(windows, key=lambda item: item["entropy"], reverse=True)[:10]
    return {
        "path": str(path),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "entropy_overall": _shannon_entropy(overall, len(data)),
        "window_bytes": window_size,
        "window_count": len(windows),
        "entropy_window_min": min((w["entropy"] for w in windows), default=0.0),
        "entropy_window_max": max((w["entropy"] for w in windows), default=0.0),
        "high_entropy_windows": top,
    }


def _extract_strings(data: bytes, *, min_length: int = 4, max_strings: int = MAX_STRINGS) -> tuple[list[dict[str, Any]], bool]:
    min_len = max(1, min(int(min_length), 64))
    pattern = re.compile(rb"[\x20-\x7e]{" + str(min_len).encode("ascii") + rb",}")
    results: list[dict[str, Any]] = []
    truncated = False
    for match in pattern.finditer(data):
        if len(results) >= min(max_strings, MAX_STRINGS):
            truncated = True
            break
        raw = match.group(0)
        value = raw[:MAX_STRING_LENGTH].decode("ascii", errors="replace")
        results.append(
            {
                "offset": match.start(),
                "length": len(raw),
                "value": redact_secret_text(value),
                "redacted": redact_secret_text(value) != value,
            }
        )
    return results, truncated


def list_strings(params: dict[str, Any], principal: Principal, _db: Any) -> dict[str, Any]:
    _require(principal, "reverse_engineering:analyze")
    path = validate_local_file(params.get("path"))
    min_length = max(1, min(int(params.get("min_length", 4)), 64))
    limit = max(1, min(int(params.get("limit", 200)), 1000))
    data = _read_file(path)
    strings, truncated = _extract_strings(data, min_length=min_length, max_strings=min(MAX_STRINGS, limit + 1))
    returned = strings[:limit]
    return {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "min_length": min_length,
        "limit": limit,
        "count": len(returned),
        "truncated": truncated or len(strings) > limit,
        "strings": returned,
    }


def search_strings(params: dict[str, Any], principal: Principal, _db: Any) -> dict[str, Any]:
    _require(principal, "reverse_engineering:analyze")
    path = validate_local_file(params.get("path"))
    query = params.get("query")
    if not isinstance(query, str) or not query:
        raise ValidationFailureError("query is required for search_strings.")
    if len(query) > 200:
        raise ValidationFailureError("query exceeds the 200 character limit.")
    regex_mode = bool(params.get("regex", False))
    limit = max(1, min(int(params.get("limit", 100)), 500))
    if regex_mode:
        try:
            pattern = re.compile(query)
        except re.error as exc:
            raise ValidationFailureError(f"Invalid regular expression: {exc.msg}") from exc
        matcher = lambda text: bool(pattern.search(text))  # noqa: E731
    else:
        needle = query.lower()
        matcher = lambda text: needle in text.lower()  # noqa: E731
    data = _read_file(path)
    strings, _ = _extract_strings(data, min_length=4, max_strings=MAX_STRINGS)
    matches = [item for item in strings if matcher(item["value"])]
    return {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "query": query,
        "regex": regex_mode,
        "total_matches": len(matches),
        "truncated": len(matches) > limit,
        "matches": matches[:limit],
    }


def inspect_api_contract(params: dict[str, Any], principal: Principal, _db: Any) -> dict[str, Any]:
    _require(principal, "reverse_engineering:analyze")
    spec_json = params.get("spec_json")
    path_value = params.get("path")
    raw: Any
    source: str
    if isinstance(spec_json, str) and spec_json.strip():
        if "://" in spec_json[:200]:
            raise SecurityViolationError("Remote API contract URLs are blocked; provide local JSON/YAML or inline JSON.")
        if len(spec_json.encode("utf-8")) > MAX_SPEC_BYTES:
            raise ValidationFailureError("Inline API contract exceeds the size limit.")
        raw = spec_json
        source = "inline"
    elif path_value:
        path = validate_local_file(path_value, max_bytes=MAX_SPEC_BYTES)
        raw = path.read_text(encoding="utf-8", errors="replace")
        source = str(path)
    else:
        raise ValidationFailureError("Provide spec_json or a local path.")
    if isinstance(raw, str):
        try:
            spec = json.loads(raw)
        except json.JSONDecodeError:
            try:
                spec = yaml.safe_load(raw)
            except yaml.YAMLError as exc:
                raise ValidationFailureError("API contract is not valid JSON or YAML.") from exc
    else:
        spec = raw
    if not isinstance(spec, dict):
        raise ValidationFailureError("API contract must be a JSON/YAML object.")
    paths = spec.get("paths")
    if not isinstance(paths, dict):
        raise ValidationFailureError("API contract has no paths object.")
    endpoints: list[dict[str, Any]] = []
    for route, methods in list(paths.items())[:500]:
        if not isinstance(route, str) or not isinstance(methods, dict):
            continue
        for method, operation in methods.items():
            if str(method).lower() not in {"get", "post", "put", "patch", "delete", "options", "head"}:
                continue
            op = operation if isinstance(operation, dict) else {}
            endpoints.append(
                {
                    "method": str(method).upper(),
                    "path": route,
                    "operation_id": op.get("operationId", ""),
                    "summary": op.get("summary", ""),
                    "parameters_count": len(op.get("parameters", []) or []),
                    "has_request_body": "requestBody" in op,
                    "declared_security": bool(op.get("security") or spec.get("security")),
                }
            )
    info = spec.get("info") if isinstance(spec.get("info"), dict) else {}
    return {
        "source": source,
        "openapi": spec.get("openapi", spec.get("swagger", "")),
        "title": info.get("title", "Untitled API"),
        "version": info.get("version", ""),
        "endpoint_count": len(endpoints),
        "endpoints": endpoints[:200],
        "truncated": len(endpoints) > 200,
        "external_network_used": False,
    }


REA_NATIVE_HANDLERS = {
    "inspect_binary_layout": inspect_binary_layout,
    "inspect_binary_hardening": inspect_binary_hardening,
    "inspect_byte_entropy": inspect_byte_entropy,
    "list_strings": list_strings,
    "search_strings": search_strings,
    "inspect_api_contract": inspect_api_contract,
}
