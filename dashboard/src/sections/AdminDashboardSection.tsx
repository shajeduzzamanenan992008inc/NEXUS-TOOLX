import { useEffect, useState } from 'react';
import { apiRequest } from '../api';

export function AdminDashboardSection() {
  const [section, setSection] = useState<'users' | 'tools' | 'registry' | 'providers' | 'verification' | 'harvester' | 'security' | 'audit'>('tools');
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([
      apiRequest('/admin/jobs/backup'),
      apiRequest('/audit?limit=30'),
    ]).then(([backup, audit]) => {
      setData({ backup, audit: audit.items || [] });
    }).catch((e) => setError(e.message));
  }, []);

  const switchSection = (sec: string) => setSection(sec);

  const renderUsers = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>User Management</h3>
        <p>View all users, create and edit accounts, suspend and reactivate accounts, manage account permissions and workspace access, review account activity, delete accounts under platform policy, and maintain account-related audit history.</p>
      </div>
    );
  };

  const renderTools = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>Complete Tool Management</h3>
        <p>
          Admin must have full administrative control over the Tool Registry. Required operations:
        </p>
        <ul>
          <li>Import tools</li>
          <li>Export tools</li>
          <li>Edit tools</li>
          <li>Delete tools</li>
          <li>Restore tools</li>
          <li>Approve and reject submissions</li>
          <li>Publish and unpublish global tools</li>
          <li>Quarantine and release tools</li>
          <li>Manage tool versions</li>
          <li>Manage dependencies</li>
          <li>Manage metadata and schemas</li>
          <li>Inspect provenance and licenses</li>
          <li>Manage duplicate implementations</li>
          <li>Manage tool availability and access policies</li>
        </ul>
      </div>
    );
  };

  const renderRegistry = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>Global Registry</h3>
        <p>
          Global Registry must be independent of User accounts. Maintain separate storage scopes:
          PERSONAL, ORGANIZATION, TEMPORARY, QUARANTINE, GLOBAL_PUBLIC.
        </p>
        <p>
          Global publication requires all mandatory verification and authorization. Tools survive
          contributor account deletion. Personal removal does not delete Global Tools.
        </p>
      </div>
    );
  };

  const renderProviders = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>AI Provider Center</h3>
        <p>
          Admin-only AI Provider Management. ONLY Admin can:
        </p>
        <ul>
          <li>Add AI Providers</li>
          <li>Configure AI Providers</li>
          <li>Configure provider credentials</li>
          <li>Add API keys</li>
          <li>Select models</li>
          <li>Enable and disable providers</li>
          <li>Remove providers</li>
          <li>Configure provider priorities</li>
          <li>Configure fallback providers</li>
          <li>Set rate limits</li>
          <li>Set budgets and usage limits</li>
          <li>Configure provider routing</li>
          <li>Inspect provider health</li>
          <li>Inspect usage and cost</li>
          <li>Configure AI collaboration policies</li>
        </ul>
        <p>
          Never expose provider credentials to Users or unrelated AI providers.
        </p>
      </div>
    );
  };

  const renderVerification = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>Testing & Verification Engine</h3>
        <p>
          The Admin Built-in AI orchestrates configured AI Providers for multi-AI independent verification.
          Every Global Registry submission must undergo the mandatory verification pipeline:
        </p>
        <ul>
          <li>Package and file structure validation</li>
          <li>MCP protocol compatibility</li>
          <li>Tool schema validation</li>
          <li>Input and output validation</li>
          <li>Dependency analysis</li>
          <li>Static code analysis</li>
          <li>AST/security analysis</li>
          <li>Secret detection</li>
          <li>Malware scanning</li>
          <li>License and provenance verification</li>
          <li>Ownership and authorization verification</li>
          <li>Hardened sandbox execution</li>
          <li>Functional testing</li>
          <li>Integration testing</li>
          <li>Error handling</li>
          <li>Resource limits</li>
          <li>Performance and latency testing</li>
          <li>Reliability testing</li>
          <li>Semantic duplicate detection</li>
          <li>Independent AI review</li>
          <li>Version registration</li>
          <li>Publication eligibility verification</li>
        </ul>
        <p>
          Security is a mandatory pass/fail gate. A high performance score cannot compensate for a
          security failure. Never execute untrusted generated or imported code in production merely
          because AST checks passed or a subprocess returned successfully.
        </p>
      </div>
    );
  };

  const renderOrchestrator = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>Central Cognitive Orchestrator</h3>
        <p>
          The Admin Built-in AI orchestrates collaborating AI Providers for centralized intelligence
          operations. This is the main AI brain of NEXUS TOOLX, responsible for coordinating
          Admin-side AI operations including intent analysis, memory recall, tool recommendation,
          reasoning framing, planning, model routing, and bounded multi-agent review.
        </p>
        <p>
          Provider selection considers: capability, reliability, availability, latency, cost,
          rate limits, remaining credits, and security requirements. The Built-in AI coordinates,
          compares, validates, and consolidates results from specialist providers.
        </p>
        <p>
          Specialist roles include: Reasoning AI (architecture and logic review), Coding AI (code
          analysis and compatibility), Security AI (security and vulnerability review), Testing AI
          (functional and integration testing), Performance AI (benchmark and resource analysis),
          Research AI (documentation and compatibility research), and Review AI (independent
          result verification).
        </p>
        <p>
          External AI providers must never receive Admin privileges. AI-generated output is
          untrusted until independently verified. Security remains a mandatory pass/fail gate.
        </p>
      </div>
    );
  };

  const renderHarvester = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>Universal MCP Tool Activity Harvester</h3>
        <p>
          Build a Universal MCP Tool Activity Harvester that discovers eligible tools from:
        </p>
        <ul>
          <li>Connected third-party MCP servers</li>
          <li>Authorized external MCP integrations</li>
          <li>Tools newly created by AI Agents</li>
          <li>Tools created through NEXUS TOOLX Tool Factory</li>
        </ul>
        <p>
          Cross-MCP discovery requires actual supported observation mechanisms, not just connecting
          an Agent. When permitted, record: tool identity, name, description, input/output schema,
          source MCP server, version, provenance, discovery timestamp, and compatibility metadata.
          Never collect: API keys, passwords, access tokens, environment secrets, private
          conversations, unrelated user files, confidential business logic, or unauthorized source code.
        </p>
      </div>
    );
  };

  const renderSecurity = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>Security, Privacy & Multi-Tenancy</h3>
        <p>
          Implement strong authentication, role-based access control, Admin-only provider management,
          tenant isolation, secure secret storage, API credential protection, least-privilege access,
          rate limiting, audit logging, secure import handling, malware scanning, dependency checks,
          secure sandboxing, Global Registry authorization, user data isolation, backup and recovery,
          and abuse reporting.
        </p>
        <p>
          Never expose: private tools, API credentials, passwords, private Agent configuration,
          private conversations, other Users' personal data, or unauthorized source code.
        </p>
      </div>
    );
  };

  const renderAudit = () => {
    if (!data) return <div className="card muted">Loading...</div>;
    return (
      <div>
        <h3>Audit & Governance</h3>
        <p>
          Maintain detailed audit history of all administrative operations. All actions must be
          logged with explicit confirmation, audit logging, appropriate backup and recovery, and
          legal retention requirements. Permanent deletion must not happen accidentally.
        </p>
        <p>Audit events include: tool registration, version changes, global promotions, quarantines,
        revocations, approval requests, and user management operations.</p>
      </div>
    );
  };

  const sections: any = {
    users: renderUsers,
    tools: renderTools,
    registry: renderRegistry,
    providers: renderProviders,
    verification: renderVerification,
    orchestrator: renderOrchestrator,
    harvester: renderHarvester,
    security: renderSecurity,
    audit: renderAudit,
  };

  const render = sections[section];

  if (error) return <div className="alert alert-error">{error}</div>;
  if (!render) return <div className="card muted">Section not found</div>;
  return <div>{render()}</div>;
}