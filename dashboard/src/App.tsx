import { useEffect, useState } from 'react';
import {
  Activity,
  Bot,
  Brain,
  Cpu,
  Database,
  FlaskConical,
  GitBranch,
  Layers,
  Lock,
  LogOut,
  Network,
  PackagePlus,
  Radar,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Wrench,
  Binary,
} from 'lucide-react';
import { apiRequest, getToken, setToken } from './api';
import {
  AgentCenterSection,
  KnowledgeGraphSection,
  MemorySection,
  ModelCenterSection,
  MultiAgentSection,
  OrchestratorSection,
  OverviewSection,
  ResearchSection,
} from './sections/CoreSections';
import {
  AgentImportSection,
  FederationSection,
  ReverseEngineeringSection,
  ToolFactorySection,
  ToolRegistrySection,
  WorkflowStudioSection,
} from './sections/EcosystemSections';
import {
  AdminSection,
  AnalyticsSection,
  SecurityCenterSection,
  VerificationLabSection,
} from './sections/GovernanceSections';
import { ToolIntelligenceSection } from './sections/ToolIntelligenceSections';

type SectionId =
  | 'overview'
  | 'agents'
  | 'models'
  | 'orchestrator'
  | 'multi-agent'
  | 'memory'
  | 'kg'
  | 'research'
  | 'tools'
  | 'factory'
  | 'tool-intelligence'
  | 'import'
  | 'federation'
  | 'reverse-eng'
  | 'workflows'
  | 'security'
  | 'verification'
  | 'analytics'
  | 'admin';

const NAV_ITEMS: { id: SectionId; label: string; icon: any }[] = [
  { id: 'overview', label: 'Overview', icon: Layers },
  { id: 'agents', label: 'Agent Center', icon: Bot },
  { id: 'models', label: 'Model Center', icon: Cpu },
  { id: 'orchestrator', label: 'Intelligence Orchestrator', icon: Brain },
  { id: 'multi-agent', label: 'Multi-Agent Network', icon: Network },
  { id: 'memory', label: 'Memory Center', icon: Database },
  { id: 'kg', label: 'Knowledge Graph', icon: GitBranch },
  { id: 'research', label: 'Research Center', icon: Search },
  { id: 'tools', label: 'Tool Registry', icon: Wrench },
  { id: 'factory', label: 'AI Tool Factory', icon: Sparkles },
  { id: 'tool-intelligence', label: 'Tool Intelligence', icon: Radar },
  { id: 'import', label: 'Agent Import Center', icon: PackagePlus },
  { id: 'federation', label: 'MCP Federation Hub', icon: Network },
  { id: 'reverse-eng', label: 'Reverse Engineering Lab', icon: Binary },
  { id: 'workflows', label: 'Workflow Studio', icon: GitBranch },
  { id: 'security', label: 'Security Center', icon: ShieldCheck },
  { id: 'verification', label: 'Testing & Verification', icon: FlaskConical },
  { id: 'analytics', label: 'Analytics', icon: Activity },
  { id: 'admin', label: 'Administration', icon: Settings },
];

export default function App() {
  const [principal, setPrincipal] = useState<any>(null);
  const [checking, setChecking] = useState(Boolean(getToken()));
  const [active, setActive] = useState<SectionId>('overview');

  // Auth form state
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [tenant, setTenant] = useState('default');
  const [email, setEmail] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [authError, setAuthError] = useState('');

  useEffect(() => {
    if (!getToken()) {
      setChecking(false);
      return;
    }
    apiRequest('/auth/me')
      .then((p) => setPrincipal(p))
      .catch(() => {
        setToken(null);
        setPrincipal(null);
      })
      .finally(() => setChecking(false));
  }, []);

  const handleAuth = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setAuthError('');
    try {
      const path = mode === 'login' ? '/auth/login' : '/auth/register';
      const payload =
        mode === 'login'
          ? { tenant_slug: tenant, email, password }
          : { tenant_slug: tenant, email, display_name: displayName, password };
      const res = await apiRequest(path, { method: 'POST', body: JSON.stringify(payload) });
      setToken(res.access_token);
      setPrincipal(res.principal);
    } catch (e: any) {
      setAuthError(e.message);
    }
  };

  const logout = () => {
    setToken(null);
    setPrincipal(null);
  };

  if (checking) {
    return <div className="auth-shell muted">Verifying authenticated session...</div>;
  }

  if (!principal) {
    return (
      <div className="auth-shell">
        <div className="auth-card">
          <div className="brand-mark">
            <div className="brand-badge">NX</div>
            <div>
              <h2 style={{ margin: 0 }}>NEXUS TOOLX</h2>
              <div className="muted">Universal AI Intelligence Infrastructure</div>
            </div>
          </div>
          <p className="muted" style={{ marginBottom: 18 }}>
            Discover. Think. Create. Collaborate. Execute. Evolve.
          </p>
          {authError && <div className="alert alert-error">{authError}</div>}
          <form onSubmit={handleAuth}>
            <div className="field">
              <label htmlFor="auth-tenant">Workspace Tenant Slug</label>
              <input id="auth-tenant" className="input" value={tenant} onChange={(e) => setTenant(e.target.value)} required />
            </div>
            {mode === 'register' && (
              <div className="field">
                <label htmlFor="auth-name">Display Name</label>
                <input id="auth-name" className="input" value={displayName} onChange={(e) => setDisplayName(e.target.value)} required />
              </div>
            )}
            <div className="field">
              <label htmlFor="auth-email">Email</label>
              <input id="auth-email" type="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="auth-pw">Password (min 8 chars)</label>
              <input id="auth-pw" type="password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} minLength={8} required />
            </div>
            <button className="btn btn-primary" style={{ width: '100%', justifyContent: 'center' }} type="submit">
              <Lock size={15} /> {mode === 'login' ? 'Sign In' : 'Create Workspace Account'}
            </button>
          </form>
          <button
            className="btn"
            style={{ width: '100%', justifyContent: 'center', marginTop: 10 }}
            onClick={() => setMode(mode === 'login' ? 'register' : 'login')}
          >
            {mode === 'login' ? 'First time? Register account' : 'Already have an account? Sign in'}
          </button>
        </div>
      </div>
    );
  }

  const currentNav = NAV_ITEMS.find((n) => n.id === active)!;

  return (
    <div className="app-shell">
      <nav className="sidebar" aria-label="Primary dashboard navigation">
        <div className="brand-mark" style={{ padding: '4px 8px 14px' }}>
          <div className="brand-badge" style={{ width: 32, height: 32, fontSize: 13 }}>NX</div>
          <div>
            <div style={{ fontWeight: 700, fontSize: 14 }}>NEXUS TOOLX</div>
            <div className="muted" style={{ fontSize: 11 }}>Control Center</div>
          </div>
        </div>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              className={`nav-item ${active === item.id ? 'active' : ''}`}
              onClick={() => setActive(item.id)}
              aria-current={active === item.id ? 'page' : undefined}
            >
              <Icon size={16} />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="main-area">
        <header className="topbar">
          <div>
            <h1 style={{ margin: 0, fontSize: 20 }}>{currentNav.label}</h1>
            <div className="muted">Role: {principal.role} · Autonomy: {principal.autonomy_level}</div>
          </div>
          <div className="row">
            <span className="badge info">{principal.email || principal.actor_id}</span>
            <button className="btn" onClick={logout} aria-label="Sign out">
              <LogOut size={14} /> Sign Out
            </button>
          </div>
        </header>

        <main className="content">
          {active === 'overview' && <OverviewSection />}
          {active === 'agents' && <AgentCenterSection />}
          {active === 'models' && <ModelCenterSection />}
          {active === 'orchestrator' && <OrchestratorSection />}
          {active === 'multi-agent' && <MultiAgentSection />}
          {active === 'memory' && <MemorySection />}
          {active === 'kg' && <KnowledgeGraphSection />}
          {active === 'research' && <ResearchSection />}
          {active === 'tools' && <ToolRegistrySection />}
          {active === 'factory' && <ToolFactorySection />}
          {active === 'tool-intelligence' && <ToolIntelligenceSection />}
          {active === 'import' && <AgentImportSection />}
          {active === 'federation' && <FederationSection />}
          {active === 'reverse-eng' && <ReverseEngineeringSection />}
          {active === 'workflows' && <WorkflowStudioSection />}
          {active === 'security' && <SecurityCenterSection />}
          {active === 'verification' && <VerificationLabSection />}
          {active === 'analytics' && <AnalyticsSection />}
          {active === 'admin' && <AdminSection />}
        </main>
      </div>
    </div>
  );
}
