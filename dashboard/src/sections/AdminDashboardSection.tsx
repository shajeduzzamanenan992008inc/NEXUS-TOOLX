import { useEffect, useState } from 'react';
import { apiRequest } from '../api';

type AdminSectionId =
  | 'users'
  | 'tools'
  | 'registry'
  | 'providers'
  | 'verification'
  | 'harvester'
  | 'security'
  | 'audit';

const ADMIN_TABS: { id: AdminSectionId; label: string }[] = [
  { id: 'users', label: 'User Management' },
  { id: 'tools', label: 'Tool Management' },
  { id: 'registry', label: 'Global Registry' },
  { id: 'providers', label: 'AI Providers' },
  { id: 'verification', label: 'Verification' },
  { id: 'harvester', label: 'Harvester' },
  { id: 'security', label: 'Security' },
  { id: 'audit', label: 'Audit' },
];

export function AdminDashboardSection() {
  const [section, setSection] = useState<AdminSectionId>('users');
  const [users, setUsers] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [audit, setAudit] = useState<any[]>([]);
  const [error, setError] = useState('');

  const loadUsers = () =>
    apiRequest('/admin/users').then((r) => setUsers(r.items || r || [])).catch((e) => setError(e.message));
  const loadJobs = () =>
    apiRequest('/admin/jobs').then((r) => setJobs(r.items || r || [])).catch((e) => setError(e.message));
  const loadAudit = () =>
    apiRequest('/audit?limit=30').then((r) => setAudit(r.items || [])).catch((e) => setError(e.message));

  useEffect(() => {
    loadUsers();
    loadJobs();
    loadAudit();
  }, []);

  const triggerBackup = async () => {
    setError('');
    try {
      await apiRequest('/admin/jobs/backup', { method: 'POST' });
      await loadJobs();
    } catch (e: any) {
      setError(e.message);
    }
  };

  const renderContent = () => {
    switch (section) {
      case 'users':
        return (
          <div>
            <h3>User Management ({users.length})</h3>
            {users.length === 0 ? (
              <div className="card muted">No users found or /admin/users unavailable.</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Email</th><th>Display Name</th><th>Role</th><th>Status</th></tr></thead>
                  <tbody>
                    {users.map((u: any) => (
                      <tr key={u.id}>
                        <td>{u.email}</td>
                        <td>{u.display_name}</td>
                        <td><span className="badge info">{u.role}</span></td>
                        <td><span className={`badge ${u.is_active ? 'ok' : 'warn'}`}>{u.is_active ? 'active' : 'suspended'}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        );
      case 'tools':
        return (
          <div>
            <h3>Complete Tool Management</h3>
            <p className="muted">
              Admin operations: import/export, edit, delete, restore, approve/reject submissions,
              publish/unpublish global tools, quarantine/release, version and dependency management,
              provenance and license inspection, availability and access policies.
              Every operation is authorized server-side; frontend visibility is not a security boundary.
            </p>
            <div className="row">
              <button className="btn" onClick={() => apiRequest('/tools?scope=global').then((r) => console.log(r)).catch((e) => setError(e.message))}>List Global Tools</button>
              <button className="btn" onClick={() => apiRequest('/tools/duplicates').then((r) => console.log(r)).catch((e) => setError(e.message))}>Scan Duplicates</button>
            </div>
          </div>
        );
      case 'registry':
        return (
          <div>
            <h3>Global Registry & Scopes</h3>
            <p className="muted">
              Registry scopes: PERSONAL, ORGANIZATION, TEMPORARY, QUARANTINE, GLOBAL_PUBLIC.
              Global Registry records are independently owned — contributor account deletion does
              NOT delete published Global Tools. Personal copy removal does not affect other users.
            </p>
            <div className="row">
              <button className="btn" onClick={() => apiRequest('/approvals').then((r) => setAudit(r.items || [])).catch((e) => setError(e.message))}>Review Submissions</button>
            </div>
          </div>
        );
      case 'providers':
        return (
          <div>
            <h3>AI Provider Center</h3>
            <p className="muted">
              Admin-only provider management: add/configure providers, rotate credentials, select
              models, enable/disable providers, configure priorities/fallbacks, set budgets and
              rate limits, inspect usage/health. Provider credentials are never returned to the
              dashboard; only the environment-variable name is shown.
            </p>
            <div className="row">
              <button className="btn" onClick={() => apiRequest('/models').then((r) => setJobs(r.providers || [])).catch((e) => setError(e.message))}>Load Providers</button>
            </div>
            {jobs.length > 0 && (
              <pre className="pre-json">{JSON.stringify(jobs, null, 2)}</pre>
            )}
          </div>
        );
      case 'verification':
        return (
          <div>
            <h3>Multi-AI Verification Center</h3>
            <p className="muted">
              The Admin Built-in AI orchestrates configured providers to perform the mandatory 22-stage
              verification pipeline (schema validation, MCP compatibility, dependency analysis, static
              & AST analysis, secret detection, malware scanning, license/provenance verification,
              sandboxed execution, functional/integration testing, resource limits, performance,
              reliability, semantic duplicate detection, independent AI review, version registration,
              publication eligibility). Security is a mandatory pass/fail gate.
            </p>
            <div className="row">
              <button className="btn" onClick={() => apiRequest('/evaluations').then((r) => setAudit(r.runs || [])).catch((e) => setError(e.message))}>Review Verification Runs</button>
            </div>
          </div>
        );
      case 'harvester':
        return (
          <div>
            <h3>Universal MCP Tool Activity Harvester</h3>
            <p className="muted">
              Discovers eligible tools from connected third-party MCP servers, authorized external
              integrations, AI Agent-created tools, and Tool Factory creations through supported
              observation mechanisms. Only permitted metadata is recorded — never API keys,
              passwords, tokens, private conversations, or unauthorized source code.
            </p>
          </div>
        );
      case 'security':
        return (
          <div>
            <h3>Security, Governance & Audit</h3>
            <p className="muted">
              Strong authentication, role-based access control, Admin-only provider management,
              tenant isolation, secure secret storage, API credential protection, least-privilege
              access, rate limiting, audit logging, secure import handling, malware scanning,
              dependency checks, secure sandboxing, Global Registry authorization, user data
              isolation, backup and recovery.
            </p>
            <div className="row">
              <button className="btn" onClick={() => apiRequest('/security/posture').then((r) => setAudit(r.events || [])).catch((e) => setError(e.message))}>Security Posture</button>
              <button className="btn btn-primary" onClick={triggerBackup}>Snapshot Database Backup</button>
            </div>
            {audit.length > 0 && (
              <pre className="pre-json">{JSON.stringify(audit, null, 2)}</pre>
            )}
          </div>
        );
      case 'audit':
        return (
          <div>
            <h3>Audit Logs & Background Jobs</h3>
            {audit.length > 0 ? <pre className="pre-json">{JSON.stringify(audit, null, 2)}</pre> : (
              <div className="card muted">No audit records loaded.</div>
            )}
            <h4>Background Jobs</h4>
            {jobs.length > 0 ? <pre className="pre-json">{JSON.stringify(jobs, null, 2)}</pre> : (
              <div className="card muted">No jobs found or /admin/jobs unavailable.</div>
            )}
          </div>
        );
      default:
        return <div className="card muted">Unknown section</div>;
    }
  };

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="row" style={{ marginBottom: 14 }}>
        {ADMIN_TABS.map((tab) => (
          <button
            key={tab.id}
            className={`btn ${section === tab.id ? 'btn-primary' : ''}`}
            onClick={() => setSection(tab.id)}
            aria-current={section === tab.id ? 'page' : undefined}
          >
            {tab.label}
          </button>
        ))}
      </div>
      {renderContent()}
    </div>
  );
}
