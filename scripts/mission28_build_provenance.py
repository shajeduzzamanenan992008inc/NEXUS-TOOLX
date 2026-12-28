"""Build Mission 28 license provenance records and a minimal SBOM.

Inputs are the vendored REA source contracts referenced by the generated catalog
and the observed upstream npm package manifest (if present). The script never
downloads or executes upstream code.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "registry" / "metadata" / "rea_tool_catalog.json"
UPSTREAM_PACKAGE = ROOT / "licenses" / "upstream" / "rea-package-observed.json"
OUT_PROVENANCE = ROOT / "licenses" / "REA-SOURCE-PROVENANCE.json"
OUT_SBOM = ROOT / "licenses" / "SBOM.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    tools = catalog["tools"]
    source_commit = catalog.get("source_commit") or catalog.get("reference_head_observed") or "unknown"
    package_version = catalog.get("vendored_package_version", "7.1.0")
    source_paths = sorted({tool["source_path"] for tool in tools})
    source_files = []
    for rel in source_paths:
        path = ROOT / rel
        source_files.append(
            {
                "path": rel,
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
                "license_spdx": "MIT",
                "source_repository": catalog["source_repository"],
                "source_commit": source_commit,
            }
        )
    provenance = {
        "schema": "nexus.rea_source_provenance.v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "source_repository": catalog["source_repository"],
        "source_commit_recorded": source_commit,
        "vendored_package": "rea-agents",
        "vendored_package_version": package_version,
        "license": {
            "spdx": "MIT",
            "copyright": "Copyright (c) 2026 morluto",
            "license_file": "licenses/REA-LICENSE",
        },
        "catalog_tool_count": len(tools),
        "source_contract_file_count": len(source_files),
        "source_contract_files": source_files,
        "notes": [
            "Local vendored REA TypeScript source has no .git metadata; commit identity is recorded as the upstream reference observed during reconciliation.",
            "Per-file SHA-256 binds the actual vendored source bytes used for extraction.",
            "NEXUS does not redistribute proprietary provider binaries or activation mechanisms.",
        ],
    }
    OUT_PROVENANCE.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")

    direct_dependencies: dict[str, Any] = {}
    observed_manifest = None
    if UPSTREAM_PACKAGE.exists():
        pkg = json.loads(UPSTREAM_PACKAGE.read_text(encoding="utf-8"))
        observed_manifest = {
            "path": UPSTREAM_PACKAGE.relative_to(ROOT).as_posix(),
            "name": pkg.get("name"),
            "version": pkg.get("version"),
            "license": pkg.get("license"),
            "engines": pkg.get("engines"),
            "packageManager": pkg.get("packageManager"),
            "dependencies": pkg.get("dependencies", {}),
            "optionalDependencies": pkg.get("optionalDependencies", {}),
            "devDependencies": pkg.get("devDependencies", {}),
        }
        direct_dependencies = {
            "runtime_pinned": pkg.get("dependencies", {}),
            "optional_pinned": pkg.get("optionalDependencies", {}),
            "development_pinned": pkg.get("devDependencies", {}),
        }

    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(UTC).isoformat(),
            "component": {
                "type": "application",
                "name": "nexus-toolx",
                "description": "NEXUS TOOLX with NEXUS-native reverse-engineering adapters derived from REA",
            },
            "supplier": {"name": "NEXUS TOOLX"},
        },
        "components": [
            {
                "type": "library",
                "bom-ref": "rea-vendored-source",
                "name": "rea-agents",
                "version": package_version,
                "licenses": [{"license": {"id": "MIT"}}],
                "externalReferences": [
                    {"type": "vcs", "url": "https://github.com/morluto/rea"},
                ],
                "properties": [
                    {"name": "nexus:source_commit_recorded", "value": source_commit},
                    {"name": "nexus:source_contract_files", "value": str(len(source_files))},
                    {"name": "nexus:redistribution", "value": "reference-source-only; no upstream binary bundled"},
                ],
            },
            {
                "type": "library",
                "bom-ref": "nexus-native-reverse-engineering",
                "name": "nexus-native-reverse-engineering",
                "version": "1.0.0",
                "licenses": [{"license": {"id": "MIT"}}],
                "properties": [
                    {"name": "nexus:adapter_file", "value": "engines/reverse_engineering/native_analyzers.py"},
                    {"name": "nexus:catalog_file", "value": "registry/metadata/rea_tool_catalog.json"},
                ],
            },
        ],
        "dependencies": [
            {"ref": "nexus-toolx", "dependsOn": ["rea-vendored-source", "nexus-native-reverse-engineering"]},
        ],
        "properties": [
            {"name": "nexus:observed_upstream_manifest", "value": json.dumps(observed_manifest, sort_keys=True) if observed_manifest else "not-present"},
            {"name": "nexus:upstream_direct_dependency_counts", "value": json.dumps(dict(Counter({k: len(v) for k, v in direct_dependencies.items()})), sort_keys=True)},
            {"name": "nexus:transitive_dependency_audit", "value": "NOT TESTED: no lockfile, node_modules, or TS build installed in NEXUS; upstream deps are not active NEXUS runtime dependencies"},
        ],
    }
    OUT_SBOM.write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"source_files": len(source_files), "catalog_tools": len(tools)}))


if __name__ == "__main__":
    main()
