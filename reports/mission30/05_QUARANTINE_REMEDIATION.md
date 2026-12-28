# Mission 30 — Quarantine Registry Remediation

## 4.1 Immediate Isolation

When a tool enters Quarantine (from security/malware/critical failure gates):

- **Disable execution**: `SecureExecutionEngine.execute_tool()` blocks tools with
  `registry_scope == "quarantine"`.
- **Revoke production registration and execution permissions**: RBAC revokes
  `execute` scope; tenant match enforcement prevents non-global tools from
  running.
- **Block access to production secrets and credentials**: sandbox runner
  `revoke_secrets()`; execution environment has no access to production store.
- **Isolate artifacts from ordinary Temporary and Global processing**: quarantine
  table stores immutable original; `TemporaryRegistry` and `Global Registry`
  queries explicitly exclude `quarantine` scope.
- **Preserve original files, hashes, metadata and forensic evidence**: every
  quarantine move records `original_hash` (SHA-256 of source), `quarantine_reason`,
  `detected_by`, `detected_at`, `evidence_summary`.
- **Notify authorized Admins**: audit event `mission30.quarantine_tool_created`;
  notification dispatched to admin dashboard.
- **Prevent automatic retries that would execute the quarantined artifact**:
  ingestion worker checks `registry_scope` before any execution attempt; quarantine
  tools are permanently skipped.

### Analysis environment

- Analyze potentially malicious code **statically** or in an **appropriately
  isolated forensic environment**.
- **Never execute** on the host or in a production environment.
- Static analyzer (`engines/sandbox/static_analyzer.py`) examines imports,
  calls, names for 34+ blocked import categories and 10+ blocked calls.
- Sandbox runner (`execution/sandbox/runner.py`) development backend: minimal
  env subprocess with psutil memory monitoring + hard timeout; production requires
  registered hardened backend (currently unavailable — fails closed).

## 4.2 Collaborative Remediation

### Participants:

- User
- Admin
- Internal Security AI
- Internal Code Analysis and Repair Agents
- Offline specialist models
- Optional Online AI providers configured through `Add Provider`
- Human security reviewers and developers

### Distinction categories:

| Category | Description |
|---|---|
| Confirmed malware | Binary pattern match or behavioral analysis confirms malicious code |
| Suspicious behavior | Code exhibits behavior consistent with C2, data exfiltration, privilege escalation |
| Critical vulnerability | CVE or high-severity flaw that cannot be patched without code change |
| False positive | Thorough review determines no actual threat; requires documented evidence + reviewer approval |
| Unsafe dependency | Dependency with known vulnerability; remediable by updating dependency |
| Policy violation | Tool violates declared licensing, provenance or scope policy |
| Unknown or insufficient evidence | Not enough evidence to categorize; requires more analysis |

### Collaboration workflow:

1. Detection → quarantine move + evidence preservation.
2. AI recommends patch (static analysis + code repair agents).
3. Human reviewer inspects proposed solution; can modify, accept, reject.
4. If approved: `submit_patch()` creates new candidate version.
5. Re-verification pipeline (Phase 4.4) runs on candidate.
6. If re-test passes: promotion gates apply; if fails: return to Quarantine.

## 4.3 Human and AI Patch Submission

### Authorized User/Admin actions:

- Inspect quarantine reports (via API `GET /api/v1/quarantine/{tool_id}` or Dashboard).
- View the original artifact and evidence (immutable; read-only).
- Edit a proposed repair (in quarantine collaboration UI).
- Submit a patched version (creates new immutable candidate).
- Request a new security review.
- Reject a patch (document reason; original stays in Quarantine).
- Mark an incident as confirmed false positive with documented evidence and
  required reviewer approval.

### AI patch preparation:

- Internal AI (Code Repair Agent, Tool Builder Agent) can prepare a patch.
- **Cannot declare its own patch safe** — independent verification required.
- Patch is an immutable candidate version; original quarantined version preserved.
- Each patch gets its own version number in `mission30_remediation_cases`.

### Patch submission flow:

1. User/Admin clicks "Submit Patch" in Dashboard.
2. System creates new `Mission30RemediationCase` row with `status="submitted"`.
3. AI prepares patch (if applicable) or user edits proposed repair.
4. `submit_patch()` creates immutable candidate version; `original_quarantine_id` links to parent.
5. `POST /api/v1/quarantine/{tool_id}/request-reverification` triggers re-verification pipeline.
6. Re-verification results determine: re-test pass → promotion gates; re-test fail → back to Quarantine.

**Key modules**: `engines/mission30/quarantine.py` (`QuarantineRemediationService`),
`engines/mission30/learning.py` (`VerifiedLearningService`),
`engines/security/engine.py` (`SecurityIntelligenceEngine`)

## 4.4 Quarantine Re-Verification

### Mandatory checks (every patched candidate):

1. Malware and suspicious behavior analysis (static + forensic sandbox).
2. Static security analysis (AST analyzer + SecurityIntelligenceEngine).
3. Dependency and supply-chain analysis (dependency version check, SBOM).
4. Secret exposure checks (secret detection on patched code).
5. Permission and capability review (RBAC gate re-evaluation).
6. Provenance and licensing verification (source hash, license SPDX).
7. Sandbox isolation verification (can the patched code execute safely in sandbox?).
8. Functional and compatibility tests (re-run applicable tests).
9. Regression tests (existing test suite).
10. Independent security review (different reviewer from quarantine decision).

### Routing:

#### RE-TEST PASS

- All mandatory security and functional gates pass.
- False-positive determination has documented evidence and required reviewer approval.
- Required Human/Admin clearance recorded for previously quarantined critical-risk tools.
- Run duplicate detection and benchmarking.
- **Promote only the verified canonical version to Global Registry**.
- **Preserve the quarantine incident and remediation history for audit** (never delete).

#### RE-TEST FAIL

- Return the candidate to **Quarantine Registry**.
- Preserve all previous evidence (appended, not overwritten).
- Record the new findings (new `failure_reason`, updated evidence).
- Notify the responsible User/Admin.
- **Allow another controlled remediation cycle** (Phase 3 retry limits apply).
- **A functional test pass must never automatically clear a malware or critical
  security finding**.

**Key modules**: `engines/mission30/quarantine.py` (`QuarantineRemediationService`),
`engines/mission30/ingestion.py` (re-integration flow),
`registry/registries.py` (`RegistryStructureService.quarantine_after_lifecycle()`)