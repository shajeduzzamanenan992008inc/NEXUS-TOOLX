# CONTRIBUTING — NEXUS-TOOLX

**Original Author / Licensor:** Shajeduzzaman Enan  
**Repository:** `shajeduzzamanenan992008inc/NEXUS-TOOLX`  
**Active License:** [NEXUS-TOOLX Public Attribution Non-Commercial License v1.0](LICENSE)

## Contribution policy

Contributions are welcome for this repository. A pull request is not automatically accepted and does not itself transfer copyright. Before submitting, confirm that you own the contribution or have authority to submit it. Contributors retain ownership of their original work. Contributions accepted into the Project are governed by the applicable terms in the root LICENSE to the extent the contributor has the rights to grant those terms. Commercial use, commercial redistribution, and relicensing of Licensed Materials require separate explicit written permission from the applicable rights holder.

## Required practices

1. Never include secrets, API keys, MCP auth tokens, database credentials, signing keys, passwords, private `.env` values, or sensitive execution logs/memory dumps.
2. Describe changes, security impact, autonomy/sandbox impact, database/pgvector migration impact, and tests performed (for Python/FastAPI, MCP server, background workers, or React/TypeScript dashboard as applicable).
3. Follow existing architecture (L1–L9 layers), formatting (Python/Ruff, TypeScript), test, and security guidance.
4. Changes affecting L1 authentication/RBAC, L6 tool registries/factories/federation, L7 authorized reverse engineering, L8 secure execution/AST static audit/subprocess sandboxing/autonomy levels (L0–L5), L9 controlled self-improvement/approval rollouts, database migrations, CI/CD workflows, and release builds require maintainer review.
5. Preserve copyright, attribution, third-party notices, and license requirements.
6. Do not submit third-party code, models, or assets without confirming permission and required notices.

See the root [LICENSE](LICENSE) and [AGENTS.md](AGENTS.md). The LICENSE applies only to licensable first-party materials in this repository; separately licensed third-party and excluded materials remain subject to their own terms.
