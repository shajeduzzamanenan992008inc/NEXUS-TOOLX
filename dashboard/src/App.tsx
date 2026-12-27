import { useEffect, useState } from 'react';
import {
  Layers,
  Lock,
  LogOut,
  Settings,
} from 'lucide-react';
import { apiRequest, getToken, setToken } from './api';
import { AdminDashboardSection } from './sections/AdminDashboardSection';
import { UserDashboardSection } from './sections/UserDashboardSection';

type SectionId = 'admin' | 'user';

const NAV_ITEMS: { id: SectionId; label: string; icon: any }[] = [
  { id: 'admin', label: 'Admin Dashboard', icon: Settings },
  { id: 'user', label: 'User Dashboard', icon: Layers },
];

export default function App() {
  const [principal, setPrincipal] = useState<any>(null);
  const [checking, setChecking] = useState(Boolean(getToken()));
  const [active, setActive] = useState<SectionId>('admin');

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
              <input id="auth-email" className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="auth-pw">Password (min 8 chars)</label>
              <input id="auth-pw" className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} minLength={8} required />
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

  // Admin capabilities are only rendered for privileged roles; the backend still enforces
  // authorization for every admin-only endpoint (frontend visibility is not a security boundary).
  const canUseAdmin = principal.role === 'admin' || principal.role === 'operator';
  const visibleNav = canUseAdmin ? NAV_ITEMS : NAV_ITEMS.filter((n) => n.id === 'user');
  const effectiveActive: SectionId = canUseAdmin ? active : 'user';
  const currentNav = NAV_ITEMS.find((n) => n.id === effectiveActive)!;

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
        {visibleNav.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              className={`nav-item ${effectiveActive === item.id ? 'active' : ''}`}
              onClick={() => setActive(item.id)}
              aria-current={effectiveActive === item.id ? 'page' : undefined}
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
          {effectiveActive === 'admin' && canUseAdmin && <AdminDashboardSection />}
          {effectiveActive === 'user' && <UserDashboardSection />}
        </main>
      </div>
    </div>
  );
}
