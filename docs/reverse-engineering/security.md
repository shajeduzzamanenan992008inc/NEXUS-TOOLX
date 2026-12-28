# Reverse-Engineering Security Policy

NEXUS TOOLX reverse-engineering tools run through NEXUS authentication, RBAC,
tenant isolation, approval checks where applicable, Tool Registry lifecycle and
audit. Security is a mandatory pass/fail gate separate from benchmarks.

## Allowed use

- User-owned applications and artifacts.
- Explicitly authorized third-party assessments.
- Interoperability research and defensive analysis.
- Malware analysis in controlled environments.
- Software compatibility investigations.
- Authorized protocol and file-format analysis.

## Blocked use

- License or activation bypass, DRM circumvention, or vendor restriction evasion.
- Credential theft, unauthorized account access, or secret extraction without authorization.
- Unauthorized data exfiltration, malware deployment or persistence.
- Unauthorized access to third-party infrastructure.
- Executing untrusted generated/provider code without hardened isolation.

NEXUS native adapters perform **read-only local inspection** by default. They
do not execute target binaries, launch user commands, install tools, or make
network requests.

## Enforcement layers

1. **Authentication and scopes** — API and MCP require valid principals and scoped access; Global execution requires `tools:execute` plus tool permissions (for example `reverse_engineering:execute` for elevated native tools). Handler authorization failures return HTTP 403 through the executor.
2. **RBAC** — Members cannot execute Global tools; Developers can execute read-only native tools; elevated native tools require explicit `reverse_engineering:execute`; Admin roles approve submissions and manage registries.
3. **Tenant isolation** — Temporary and Quarantine records are tenant-scoped; another tenant's Temporary submissions are not listed or executable. Global verified tools are publicly visible and deduplicated per canonical name.
4. **Registry lifecycle** — Only independently verified canonical adapters are promoted to Global. All other cataloged REA tools remain Temporary with `execution_status=disabled`, `UNTRUSTED`, non-public and non-executable. Quarantine tools are always non-executable.
5. **Input validation** — Native tools accept inline data or absolute local file paths only:
   - Reject URLs/schemes, relative paths, `..` traversal and missing files.
   - Optional `NEXUS_RE_ANALYSIS_ROOT` confines reads to an allowed directory.
   - Reject non-regular files and oversized inputs (64 MiB file cap; inline contract size cap).
6. **Network isolation** — Native adapters do not import or call network clients. `inspect_api_contract` parses inline/local OpenAPI JSON/YAML only and reports `external_network_used: false`.
7. **SSRF protection** — Any URL supplied where a local path or inline spec is expected is rejected before reading.
8. **Secret redaction** — Byte-string and API-spec output redacts common credential patterns (AWS keys, private-key blocks, bearer/password/token assignments, API key prefixes) as `[REDACTED]`. Provider probe output is also truncated and redacted.
9. **Resource bounds** — File size cap, string count/min-length bounds, bounded regex/complexity/input length, bounded entropy windows, bounded provider probe timeout (3 s) and output truncation.
10. **Audit** — Executions create `ToolExecution` and `AuditEvent(action="tool.execute")` records; provenance, test evidence, versions and verification status are stored in the registry.
11. **Fail closed** — Unavailable or blocked providers cannot execute. Missing hardened sandbox blocks `host-process` provider execution. Authorization, security and validation errors are not swallowed into successful executions.

## Authorization context for provider-backed operations

The catalog records required permissions, risk level and side-effect flags.
Debugger consoles, arbitrary Rizin commands, Frida scripts and external process
execution are classified **critical/elevated** and remain Temporary (non-executable)
until a provider adapter and hardened execution policy pass independent review.
Destructive or mutating operations require explicit approval by the applicable
NEXUS approval workflow; NEXUS does not auto-approve them.

## Hardened sandbox limitation

The six verified adapters are trusted, in-process Python file parsers and run
with `sandbox_mode="native_trusted"`. They are not a general sandbox for
untrusted code. AST validation alone is not treated as a hardened sandbox.
`host-process` execution is `BLOCKED` because a production hardened sandbox
backend is unavailable; no claim of container/namespace isolation is made.

## Reporting and evidence

- Security tests: `tests/test_mission28_re_integration.py`
- Integration report and exact commands: `reports/mission28/FINAL_INTEGRATION_REPORT.md`
- Provenance hashes and license records: `licenses/REA-SOURCE-PROVENANCE.json`, `licenses/SBOM.json`, `THIRD_PARTY_NOTICES.md`
