# Mission 30 — Verified Self-Learning & Self-Training

## Overview

A controlled learning pipeline that collects verified remediation and decision
traces, implements privacy-preserving dataset quality checks, and supports staged
learning methods from RAG to full fine-tuning. Self-learning must never weaken
security rules or override backend policy.

## 8.1 Verified Trace Collection

### Trace structure: `Input → Context → Failure → Fix/Decision → Verification → Outcome`

Every trusted learning dataset entry stores:

| Field | Description |
|---|---|
| `task_id` | Unique trace identifier (UUID). |
| `tool_id` / `version_id` | Learning version this trace belongs to. |
| `model_provider_used` | Which AI provider/model generated the fix/proposal. |
| `original_version` | Immutable version before the fix. |
| `patched_version` | New version after the fix (or `null` if no fix). |
| `redacted_context` | Context with API keys, tokens, passwords, personal data removed. |
| `root_cause` | Documented root cause of the original failure. |
| `proposed_fix` | The fix/decision that was taken. |
| `independent_test_evidence` | Test results from independent re-evaluation. |
| `final_outcome` | `passed`, `failed`, `rolled_back`, `superseded`. |
| `reviewer_id` / `approver_id` | Human admin/operator who approved activation. |
| `timestamp` | ISO-8601 when the trace was recorded. |
| `trace_version` | Version of this trace schema (for forward compat). |

### Only verified outcomes enter the trusted dataset:

- An AI response alone is **not** verified learning data.
- An untested patch is **not** verified learning data.
- A claimed success without independent re-testing is **not** verified learning data.
- The full pipeline: `create_version → evaluate_version → approve_version → activate_version`
  must complete with all gates passing before the trace is marked `final_outcome == "passed"`.

**Key modules**: `engines/mission30/learning.py` (`VerifiedLearningService`),
`storage/models.py` (`Mission30LearningVersion`, `Mission30LearningEvaluation`,
`ImprovementProposal`)

## 8.2 Privacy and Dataset Quality

Before an example enters the trusted learning dataset:

1. **Remove API keys, tokens, passwords and secrets** — regex-based redaction
   of `_FORBIDDEN_KEY_TOKENS` (security, auth, rbac, permission, sandbox, secret,
   credentials, credential, role, roles, role, roles, role, role, secret, secrets).
2. **Redact personal and sensitive data** — any identifiers, emails, names, URLs
   that are not part of the public tool contract.
3. **Check source and licensing restrictions** — ensure the trace originates from
   an authorized source; respect third-party licenses.
4. **Preserve provenance** — `author_id`, `evaluator_id`, `version_id`, `tool_id`
   must remain intact for audit.
5. **Detect malicious or poisoned training samples** — sanity checks on proposed
   fixes: do not accept code that disables security controls, exports secrets,
   or modifies RBAC/sandbox policies.
6. **Deduplicate examples** — hash-based dedup on `(tool_id, root_cause, proposed_fix)`
   to avoid redundant entries.
7. **Validate trace quality** — `final_outcome` must be one of: `passed`,
   `failed`, `rolled_back`, `superseded`; `reviewer_id` must be a different
   actor than `author_id` (separation of duties).
8. **Exclude failed, unresolved or unverified traces** — only `final_outcome == "passed"`
   with independent approval activates learning.

**Key modules**: `engines/mission30/learning.py` (`_validate_cases`, `_evaluate_policy`,
`approve_version` — all separation-of-duties checks), `engines/autonomous/providers.py`

## 8.3 Learning Methods (Staged Strategy)

### Method 1: RAG using verified traces and documentation

- Retrieval-augmented generation: when a specialist agent needs context, query
  the verified trace database for similar prior remediations.
- Prompt includes: root cause, proposed fix, test results, independent reviewer notes.
- **Only verified traces** (independent approval + deterministic evaluation passed)
  are used as retrieval sources.
- Fallback: if no verified traces available, proceed with offline AI without RAG.

### Method 2: Prompt and policy distillation

- Distill successful prompt patterns and policy structures from verified traces.
- Patterns stored as reusable templates (not raw model outputs).
- Example: "When schema failure involves missing `required` field, add field with
  default and re-validate."
- These templates accelerate future remediation without model training.

### Method 3: LoRA/fine-tuning when enough curated data and compute are available

- When the verified trace dataset reaches a threshold (configurable, default 100
  high-quality examples per category), attempt LoRA fine-tuning.
- Compute and time requirements are verified before starting.
- Training run produces a new model version with `version_number` and
  `activation_history`.
- **Every updated model must be evaluated** (held-out evaluation dataset,
  regression tests, security-specific evaluations) before deployment.

### Method 4: Full fine-tuning only when justified and technically feasible

- Only when Method 3 yields insufficient improvement, and technically feasible
  (compute, data quality, convergence).
- Full model versioned; dataset versioned; rollback plan required.
- **Self-learning must never weaken security rules or override backend policy.**
  A full fine-tuning that degrades security compliance is blocked.

## 8.4 Model Evaluation and Rollback

### Before deploying an updated model:

1. **Use held-out evaluation datasets** — separate from training traces; measure
   accuracy, reliability and resource use.
2. **Run regression tests** — ensure no previously-passing test fails.
3. **Run security-specific evaluations** — CVE checks, sandbox verification,
   permission gate tests.
4. **Compare against the previous model** — baseline comparison report.
5. **Measure accuracy, reliability and resource use** — quantitative metrics.
6. **Require applicable approval** — `approve_version()` with independent
   reviewer (different from author); `activate_version()` with committee role.
7. **Version every model and dataset** — `Mission30LearningVersion` rows track
   `version_number`, `previous_version_id`, `activation_reason`.
8. **Support rollback** — `rollback_version()` restores previous active version;
   `previous_version_id` chain preserved.

### Rollback guarantee:

- If an updated model causes regressions or security failures, `rollback_version()`
  restores the previous active version within minutes.
- Rollback reason recorded; `activation_reason` updated to reflect restoration.
- All prior versions retained in the database for audit.

**Key modules**: `engines/mission30/learning.py` (`VerifiedLearningService`),
`storage/models.py` (`Mission30LearningVersion`, `Mission30LearningEvaluation`),
`engines/autonomous/providers.py` (`ProviderCoordinator`)

## 8.5 Summary of Verified Self-Learning Guarantees

| Guarantee | How it's enforced |
|---|---|
| Only verified outcomes in trusted dataset | Full pipeline: create → evaluate → approve → activate; author ≠ approver |
| No AI response treated as verification evidence | `evaluate_version()` requires deterministic pass + independent approval |
| Privacy preserved in all traces | Forbidden key redaction + provenance check + deduplication |
| Model rollback always available | `rollback_version()` backed by `previous_version_id` chain |
| Self-learning never weakens security | `_FORBIDDEN_CATEGORIES` + `_FORBIDDEN_KEY_TOKENS` + reviewer gate |
| Offline-first with online assist | `ProviderCoordinator` offline_first mode; provider unavailability → checkpoint |
| Full fine-tuning only when justified | Threshold gate (100+ traces), evaluation, approval, rollback plan |