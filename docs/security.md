# Security & Trust Lifecycle

## Tool Trust Lifecycle
```mermaid
stateDiagram-v2
    [*] --> UNTRUSTED
    UNTRUSTED --> ANALYZED : AST Static Audit
    ANALYZED --> TESTED : Sandbox Smoke Test
    TESTED --> VERIFIED : Verification Suite Passed
    VERIFIED --> APPROVED : Operator / Admin Approval
    UNTRUSTED --> QUARANTINED
    ANALYZED --> QUARANTINED
    TESTED --> QUARANTINED
    VERIFIED --> QUARANTINED
    APPROVED --> QUARANTINED
    QUARANTINED --> ANALYZED : Remediation Review
    UNTRUSTED --> REVOKED
    APPROVED --> REVOKED
    QUARANTINED --> REVOKED
```

## Defense-in-Depth Controls
- **Passwords:** Argon2id via `argon2-cffi`.
- **Tokens & API Keys:** Signed JWT (`HS256`, issuer `nexus-toolx`) and HMAC-SHA256 hashed `nx_...` API keys with scoped permissions.
- **Credential Isolation:** Fernet encryption for external MCP credentials.
- **Tenant Isolation:** Every query/mutation enforces tenant ownership except explicitly `APPROVED` global tools.
- **Sandbox Execution:** AST import/call/dunder allowlist + stripped minimal environment + isolated temp directory + hard timeout + psutil memory monitor & process-tree kill. On multi-tenant Linux production deployments, pair with gVisor/Firecracker/container isolation (`docker-compose.yml` applies `read_only`, `cap_drop: ALL`, `no-new-privileges`).
- **Memory Protection:** Regex secret scanning blocks API keys, private keys, and password assignments from entering ordinary memory records.
- **Controlled Autonomy:** `L0`–`L5` autonomy enforcement with approval gates and emergency stop.
- **Prohibited RE Actions:** License/auth bypass, DRM circumvention, credential theft, and unauthorized extraction are explicitly rejected and logged as `critical` security events.
