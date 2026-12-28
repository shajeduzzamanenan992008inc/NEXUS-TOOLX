import { useEffect, useState } from 'react';
import { apiRequest } from '../api';

type AdminSectionId =
  | 'users'
  | 'tools'
  | 'registry'
  | 'providers'
  | 'autonomous'
  | 'verification'
  | 'harvester'
  | 'security'
  | 'audit';

const ADMIN_TABS: { id: AdminSectionId; label: string }[] = [
  { id: 'users', label: 'User Management' },
  { id: 'tools', label: 'Tool Management' },
  { id: 'registry', label: 'Global Registry' },
  { id: 'providers', label: 'AI Providers' },
  { id: 'autonomous', label: 'Autonomous Agents' },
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
  const [registrySummary, setRegistrySummary] = useState<any>(null);
  const [registryLists, setRegistryLists] = useState<{ global: any[]; temporary: any[]; quarantine: any[] }>({
    global: [],
    temporary: [],
    quarantine: [],
  });
  const [autonomous, setAutonomous] = useState<any>(null);
  const [error, setError] = useState('');

  const loadAutonomous = () =>
    apiRequest('/autonomous/summary')
      .then(setAutonomous)
      .catch((e: any) => setError(e.message));

  const loadRegistries = async () => {
    setError('');
    try {
      const [summary, globalList, temporaryList, quarantineList] = await Promise.all([
        apiRequest('/registries/summary'),
        apiRequest('/registries/global?page_size=25'),
        apiRequest('/registries/temporary?page_size=25'),
        apiRequest('/registries/quarantine?page_size=25'),
      ]);
      setRegistrySummary(summary);
      setRegistryLists({
        global: globalList.items || [],
        temporary: temporaryList.items || [],
        quarantine: quarantineList.items || [],
      });
    } catch (e: any) {
      setError(e.message);
    }
  };

  const registryAction = async (path: string, body: Record<string, any>) => {
    setError('');
    try {
      await apiRequest(path, { method: 'POST', body: JSON.stringify(body) });
      await loadRegistries();
    } catch (e: any) {
      setError(e.message);
    }
  };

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
    void loadRegistries();
    loadAutonomous();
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
            <h3>Three-Registry Structure</h3>
            <p className="muted">
              <strong>Global Registry</strong> — Verified • Approved • Publicly Available: only fully tested
              and approved tools are public and executable across tenants.<br />
              <strong>Temporary Registry</strong> — Pending • AI Limit Paused • Unverified: safe storage for
              incomplete Global Tool submissions; nothing here is public or executable.<br />
              <strong>Quarantine Registry</strong> — Failed • Suspicious • Blocked: tools with a security or
              critical verification failure, rejected submissions, or revoked tools.
            </p>
            <div className="grid-4" style={{ gridTemplateColumns: '1fr 1fr 1fr', marginBottom: 14 }}>
              <div className="card" style={{ margin: 0 }}>
                <div className="muted">Global Registry (public)</div>
                <div className="metric-value">{registrySummary?.global?.total ?? registryLists.global.length}</div>
                <div className="muted">Verified • Approved • Publicly Available</div>
              </div>
              <div className="card" style={{ margin: 0 }}>
                <div className="muted">Temporary Registry</div>
                <div className="metric-value">{registrySummary?.temporary?.total ?? registryLists.temporary.length}</div>
                <div className="muted">Pending • AI Limit Paused • Unverified</div>
              </div>
              <div className="card" style={{ margin: 0 }}>
                <div className="muted">Quarantine Registry</div>
                <div className="metric-value">{registrySummary?.quarantine?.total ?? registryLists.quarantine.length}</div>
                <div className="muted">Failed • Suspicious • Blocked</div>
              </div>
            </div>
            <div className="row" style={{ marginBottom: 14 }}>
              <button className="btn btn-primary" onClick={() => void loadRegistries()}>Refresh Registries</button>
              <button className="btn" onClick={() => apiRequest('/approvals').then((r) => setAudit(r.items || [])).catch((e) => setError(e.message))}>Review Submissions</button>
            </div>

            <h4>Global Registry ({registryLists.global.length})</h4>
            {registryLists.global.length === 0 ? (
              <div className="card muted">No tools are publicly available yet.</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Tool</th><th>Version</th><th>Trust</th><th>Tests</th><th>Status</th></tr></thead>
                  <tbody>
                    {registryLists.global.map((t: any) => (
                      <tr key={t.id}>
                        <td><strong>{t.full_name}</strong></td>
                        <td>{t.version}</td>
                        <td><span className="badge ok">{t.trust_status}</span></td>
                        <td>{t.test_status}</td>
                        <td><span className="badge info">public</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <h4>Temporary Registry ({registryLists.temporary.length})</h4>
            {registryLists.temporary.length === 0 ? (
              <div className="card muted">No incomplete Global submissions are stored.</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Tool</th><th>Status</th><th>Reason</th><th>Checkpoint</th><th>Actions</th></tr></thead>
                  <tbody>
                    {registryLists.temporary.map((s: any) => (
                      <tr key={s.submission_id || s.tool_id}>
                        <td><strong>{s.full_name}</strong><div className="muted">{s.version}</div></td>
                        <td><span className="badge warn">{s.status_label}</span></td>
                        <td className="muted">{s.failure_reason || '—'}</td>
                        <td className="muted">
                          {s.stages_completed}/{s.stages_total}
                          {s.ai_provider_checkpoint ? ` • ${s.ai_provider_checkpoint}` : ''}
                        </td>
                        <td>
                          {s.submission_id && (
                            <div className="row">
                              {s.status === 'READY_FOR_PUBLICATION' && (
                                <button className="btn btn-primary" onClick={() => void registryAction(`/registries/temporary/${s.submission_id}/publish`, { note: 'Approved from dashboard' })}>Publish</button>
                              )}
                              {(s.status === 'AI_LIMIT_PAUSED' || s.status === 'PROVIDER_UNAVAILABLE') && (
                                <button className="btn" onClick={() => void registryAction(`/registries/temporary/${s.submission_id}/resume`, {})}>Resume</button>
                              )}
                              <button className="btn" onClick={() => void registryAction(`/registries/temporary/${s.submission_id}/pause`, { reason: 'AI provider limit reached', provider_checkpoint: 'admin-dashboard' })}>Pause (AI Limit)</button>
                              <button className="btn btn-danger" onClick={() => void registryAction(`/registries/temporary/${s.submission_id}/reject`, { reason: 'Rejected from dashboard' })}>Reject</button>
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <h4>Quarantine Registry ({registryLists.quarantine.length})</h4>
            {registryLists.quarantine.length === 0 ? (
              <div className="card muted">Quarantine Registry is empty.</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Tool</th><th>Category</th><th>Reason</th><th>Status</th><th>Actions</th></tr></thead>
                  <tbody>
                    {registryLists.quarantine.map((q: any) => (
                      <tr key={q.submission_id || q.tool_id}>
                        <td><strong>{q.full_name}</strong><div className="muted">{q.version}</div></td>
                        <td><span className="badge danger">{q.status_label}</span></td>
                        <td className="muted">{q.failure_reason || '—'}</td>
                        <td className="muted">{q.status}</td>
                        <td>
                          {!q.is_revoked && (
                            <button className="btn" onClick={() => void registryAction(`/registries/quarantine/${q.tool_id}/release`, { note: 'Released from dashboard for re-verification' })}>Release to Temporary</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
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
      case 'autonomous': {
        const s = autonomous || {};
        const prov = s.providers || {};
        const mis = s.missions || {};
        return (
          <div>
            <h3>Supreme Autonomous Agents (Mission 29)</h3>
            <p className="muted">
              Admin-only view of the central orchestrator, 12 specialist agents, provider health,
              running missions, pending import approvals and registry counts. The user-facing help
              chat cannot reach these endpoints and cannot consume Admin AI credits.
            </p>
            <div className="row" style={{ marginBottom: 14 }}>
              <button className="btn btn-primary" onClick={loadAutonomous}>Refresh Autonomous Summary</button>
            </div>
            {!autonomous ? (
              <div className="card muted">No autonomous summary loaded. Click Refresh — endpoints require an Admin/Operator session.</div>
            ) : (
              <>
                <div className="grid-4" style={{ gridTemplateColumns: '1fr 1fr 1fr', marginBottom: 14 }}>
                  <div className="card" style={{ margin: 0 }}>
                    <div className="muted">Specialist Agents</div>
                    <div className="metric-value">{s.specialists?.count ?? '—'}</div>
                  </div>
                  <div className="card" style={{ margin: 0 }}>
                    <div className="muted">Live Available Providers</div>
                    <div className="metric-value">{prov.live_available ?? '—'} / {prov.total ?? 0}</div>
                    <div className="muted">configured-not-probed: {prov.configured_not_probed ?? 0} • deterministic non-LLM: {prov.deterministic_non_llm ?? 0}</div>
                  </div>
                  <div className="card" style={{ margin: 0 }}>
                    <div className="muted">Registries</div>
                    <div className="metric-value">
                      {s.registries?.global ?? 0} / {s.registries?.temporary ?? 0} / {s.registries?.quarantine ?? 0}
                    </div>
                    <div className="muted">Global / Temporary / Quarantine</div>
                  </div>
                </div>

                <h4>Orchestrator & Specialists</h4>
                <pre className="pre-json">{JSON.stringify({ orchestrator: s.orchestrator, roles: (s.specialists?.roles || []), import_policy_mode: s.import_policy_mode }, null, 2)}</pre>

                <h4>Provider Inventory</h4>
                <pre className="pre-json">{JSON.stringify(prov.inventory || [], null, 2)}</pre>

                <h4>Missions ({mis.total ?? 0}, running: {mis.running ?? 0})</h4>
                {(mis.recent || []).length === 0 ? (
                  <div className="card muted">No autonomous missions created yet.</div>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>Type</th><th>Status</th><th>Tasks</th><th>Objective</th></tr></thead>
                      <tbody>
                        {(mis.recent || []).map((m: any) => (
                          <tr key={m.id}>
                            <td>{m.mission_type}</td>
                            <td><span className="badge info">{m.status}</span></td>
                            <td>{m.completed_tasks}/{m.total_tasks} (failed {m.failed_tasks}, blocked {m.blocked_tasks})</td>
                            <td className="muted">{(m.objective || '').slice(0, 80)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <h4>Pending Import Approvals ({(s.pending_import_approvals || []).length})</h4>
                {(s.pending_import_approvals || []).length === 0 ? (
                  <div className="card muted">No import requests are waiting for a decision.</div>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>Request</th><th>Tool</th><th>Policy</th><th>Status</th><th>Actions</th></tr></thead>
                      <tbody>
                        {(s.pending_import_approvals || []).map((r: any) => (
                          <tr key={r.id}>
                            <td>{r.id.slice(0, 8)} • {r.source_type}:{r.source_identity}</td>
                            <td><strong>{r.tool_identity?.canonical_id}</strong></td>
                            <td>{r.policy_mode}</td>
                            <td><span className="badge warn">{r.status}</span></td>
                            <td>
                              <div className="row">
                                <button className="btn btn-primary" onClick={() => void apiRequest(`/autonomous/import-requests/${r.id}/approve`, { method: 'POST', body: JSON.stringify({ note: 'Approved from Admin dashboard' }) }).then(loadAutonomous).catch((e: any) => setError(e.message))}>Approve</button>
                                <button className="btn btn-danger" onClick={() => void apiRequest(`/autonomous/import-requests/${r.id}/reject`, { method: 'POST', body: JSON.stringify({ reason: 'Rejected from Admin dashboard' }) }).then(loadAutonomous).catch((e: any) => setError(e.message))}>Reject</button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
          </div>
        );
      }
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
