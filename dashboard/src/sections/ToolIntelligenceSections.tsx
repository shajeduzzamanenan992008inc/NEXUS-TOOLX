import { useEffect, useState } from 'react';
import { apiRequest, TOOL_CATEGORIES } from '../api';

const DEFAULT_BENCH_CASES = JSON.stringify(
  [
    {
      name: 'frequent_words',
      input: { text: 'the quick brown the fox the', top_n: 2 },
      expect_equals: { total_words: 6, unique_words: 4, top: [{ word: 'the', count: 3 }, { word: 'fox', count: 1 }] },
    },
  ],
  null,
  2,
);

export function ToolIntelligenceSection() {
  const [summary, setSummary] = useState<any>(null);
  const [tasks, setTasks] = useState<any[]>([]);
  const [delegations, setDelegations] = useState<any[]>([]);
  const [benchmarks, setBenchmarks] = useState<any[]>([]);
  const [relationships, setRelationships] = useState<any[]>([]);
  const [harvestEvents, setHarvestEvents] = useState<any[]>([]);
  const [verifications, setVerifications] = useState<any[]>([]);
  const [events, setEvents] = useState<any[]>([]);
  const [output, setOutput] = useState<any>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');

  const [capability, setCapability] = useState('word frequency');
  const [objective, setObjective] = useState('Count word frequency in text');
  const [category, setCategory] = useState('productivity');

  const [delegationCapability, setDelegationCapability] = useState('text metrics');
  const [delegationObjective, setDelegationObjective] = useState('Compute basic text metrics');

  const [canonicalId, setCanonicalId] = useState('capability.word_frequency');
  const [benchCases, setBenchCases] = useState(DEFAULT_BENCH_CASES);
  const [recommendation, setRecommendation] = useState<any>(null);

  const load = () => {
    Promise.all([
      apiRequest('/tool-intelligence/summary'),
      apiRequest('/tool-intelligence/generations'),
      apiRequest('/tool-intelligence/delegations'),
      apiRequest('/tool-intelligence/benchmarks'),
      apiRequest('/tool-intelligence/dedup/relationships'),
      apiRequest('/tool-intelligence/harvest/events'),
      apiRequest('/tool-intelligence/verifications?limit=10'),
      apiRequest('/tool-intelligence/events'),
    ])
      .then(([s, g, d, b, r, h, v, e]) => {
        setSummary(s);
        setTasks(g.items || []);
        setDelegations(d.items || []);
        setBenchmarks(b.items || []);
        setRelationships(r.items || []);
        setHarvestEvents(h.items || []);
        setVerifications(v.items || []);
        setEvents(e.items || []);
      })
      .catch((e: any) => setError(e.message));
  };

  useEffect(() => {
    void load();
  }, []);

  const run = async (label: string, fn: () => Promise<any>) => {
    setBusy(label);
    setError('');
    try {
      const result = await fn();
      setOutput({ action: label, result });
      await load();
      return result;
    } catch (e: any) {
      setError(e.message);
      return null;
    } finally {
      setBusy('');
    }
  };

  const generate = (ev: React.FormEvent) => {
    ev.preventDefault();
    void run('generation', () =>
      apiRequest('/tool-intelligence/generations', {
        method: 'POST',
        body: JSON.stringify({ capability, objective, category }),
      }),
    );
  };

  const detect = () => {
    void run('capability_detect', () =>
      apiRequest('/tool-intelligence/capabilities/detect', {
        method: 'POST',
        body: JSON.stringify({ capability, objective }),
      }),
    );
  };

  const createDelegation = (ev: React.FormEvent) => {
    ev.preventDefault();
    void run('delegation_create', () =>
      apiRequest('/tool-intelligence/delegations', {
        method: 'POST',
        body: JSON.stringify({ capability: delegationCapability, objective: delegationObjective }),
      }),
    );
  };

  const simulateDelegation = (id: string) => {
    void run('delegation_simulate', () =>
      apiRequest(`/tool-intelligence/delegations/${id}/simulate`, { method: 'POST', body: JSON.stringify({}) }),
    );
  };

  const runBenchmark = (ev: React.FormEvent) => {
    ev.preventDefault();
    let parsedCases: any;
    try {
      parsedCases = JSON.parse(benchCases);
    } catch {
      setError('Benchmark test cases must be valid JSON.');
      return;
    }
    void run('benchmark', () =>
      apiRequest('/tool-intelligence/benchmarks', {
        method: 'POST',
        body: JSON.stringify({ canonical_id: canonicalId, test_cases: parsedCases, runs: 1 }),
      }),
    );
  };

  const recommend = () => {
    void run('selection_recommend', async () => {
      const res = await apiRequest('/tool-intelligence/selection/recommend', {
        method: 'POST',
        body: JSON.stringify({ canonical_id: canonicalId }),
      });
      setRecommendation(res);
      return res;
    });
  };

  const activate = (toolId: string) => {
    void run('selection_activate', () =>
      apiRequest('/tool-intelligence/selection/activate', {
        method: 'POST',
        body: JSON.stringify({ tool_id: toolId, reason: 'dashboard_operator', approve_high_risk: true }),
      }),
    );
  };

  const rollback = () => {
    void run('selection_rollback', () =>
      apiRequest('/tool-intelligence/selection/rollback', {
        method: 'POST',
        body: JSON.stringify({ canonical_id: canonicalId, reason: 'dashboard_operator' }),
      }),
    );
  };

  const scanDedup = () => {
    void run('dedup_scan', () =>
      apiRequest('/tool-intelligence/dedup/scan', {
        method: 'POST',
        body: JSON.stringify({ canonical_id: canonicalId, persist: true }),
      }),
    );
  };

  const processEvents = () => {
    void run('events_process', () =>
      apiRequest('/tool-intelligence/events/process', { method: 'POST', body: JSON.stringify({ limit: 200 }) }),
    );
  };

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      {busy && <div className="alert">Running {busy}...</div>}

      <div className="card">
        <h3>Autonomous Tool Intelligence</h3>
        <p className="muted">
          Detect capability gaps, generate or delegate tools, independently verify them in the sandbox, harvest with
          provenance, deduplicate, benchmark with a hard security gate, and explicitly activate or roll back versions.
        </p>
        {summary && (
          <>
            <div className="grid-4">
              <div className="card" style={{ margin: 0 }}><div className="muted">Verified / Approved</div><div className="metric-value">{summary.tools.verified_or_approved}</div></div>
              <div className="card" style={{ margin: 0 }}><div className="muted">Active &amp; Enabled</div><div className="metric-value">{summary.tools.active_enabled}</div></div>
              <div className="card" style={{ margin: 0 }}><div className="muted">Generation Tasks</div><div className="metric-value">{summary.generation.tasks_total}</div></div>
              <div className="card" style={{ margin: 0 }}><div className="muted">Verification Runs</div><div className="metric-value">{summary.verification.runs_total}</div></div>
            </div>
            <div className="row" style={{ marginTop: 12, flexWrap: 'wrap' }}>
              <span className="badge ok">auto_activate: {String(summary.policies.auto_activate)}</span>
              <span className="badge info">harvest_is_trust: {String(summary.policies.harvest_is_trust)}</span>
              <span className="badge info">security_hard_gate: {String(summary.policies.security_hard_gate)}</span>
              <span className="badge info">best_is_not_merely_fastest: {String(summary.policies.best_is_not_merely_fastest)}</span>
              <span className="badge info">provider_keys: {String(summary.policies.provider_keys_configured)}</span>
            </div>
          </>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Capability Detection &amp; Autonomous Generation</h3>
          <form onSubmit={generate}>
            <div className="grid-2">
              <div className="field">
                <label htmlFor="ti-cap">Capability</label>
                <input id="ti-cap" className="input" value={capability} onChange={(e) => setCapability(e.target.value)} required />
              </div>
              <div className="field">
                <label htmlFor="ti-cat">Category</label>
                <select id="ti-cat" className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
                  {TOOL_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
            </div>
            <div className="field">
              <label htmlFor="ti-obj">Objective</label>
              <input id="ti-obj" className="input" value={objective} onChange={(e) => setObjective(e.target.value)} />
            </div>
            <div className="row">
              <button className="btn" type="button" onClick={detect} disabled={Boolean(busy)}>Detect Gap</button>
              <button className="btn btn-primary" type="submit" disabled={Boolean(busy)}>Generate &amp; Verify</button>
            </div>
          </form>
          <p className="muted" style={{ marginTop: 8 }}>
            Generated candidates are registered only after independent sandbox verification and are never auto-activated.
          </p>
          <h4>Recent Generation Tasks</h4>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Capability</th><th>Status</th><th>Attempts</th><th>Result Tool</th></tr></thead>
              <tbody>
                {tasks.slice(0, 8).map((t: any) => (
                  <tr key={t.id}>
                    <td>{t.capability}</td>
                    <td><span className="badge info">{t.status}</span></td>
                    <td>{t.attempts_count}</td>
                    <td className="muted">{t.result_tool_id || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <h3>Agent Delegation (NEXUS_TOOL_DELEGATION_V1)</h3>
          <form onSubmit={createDelegation}>
            <div className="field">
              <label htmlFor="ti-del-cap">Delegated Capability</label>
              <input id="ti-del-cap" className="input" value={delegationCapability} onChange={(e) => setDelegationCapability(e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="ti-del-obj">Objective</label>
              <input id="ti-del-obj" className="input" value={delegationObjective} onChange={(e) => setDelegationObjective(e.target.value)} />
            </div>
            <button className="btn btn-primary" type="submit" disabled={Boolean(busy)}>Create Delegation</button>
          </form>
          <h4>Delegations</h4>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Capability</th><th>Status</th><th>Attempts</th><th>Action</th></tr></thead>
              <tbody>
                {delegations.slice(0, 8).map((d: any) => (
                  <tr key={d.id}>
                    <td>{d.capability}<div className="muted">{d.canonical_id}</div></td>
                    <td><span className={`badge ${d.status === 'verified' ? 'ok' : d.status === 'rejected' ? 'warn' : 'info'}`}>{d.status}</span></td>
                    <td>{d.attempts}/{d.max_attempts}</td>
                    <td>
                      {d.status !== 'verified' && d.status !== 'cancelled' && (
                        <button className="btn" onClick={() => simulateDelegation(d.id)} disabled={Boolean(busy)}>Simulate Agent</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Benchmark, Selection &amp; Rollback</h3>
          <div className="field">
            <label htmlFor="ti-canonical">Canonical Capability ID</label>
            <input id="ti-canonical" className="input" value={canonicalId} onChange={(e) => setCanonicalId(e.target.value)} />
          </div>
          <form onSubmit={runBenchmark}>
            <div className="field">
              <label htmlFor="ti-cases">Independent Benchmark Test Cases (JSON)</label>
              <textarea id="ti-cases" className="textarea" style={{ minHeight: 120 }} value={benchCases} onChange={(e) => setBenchCases(e.target.value)} />
            </div>
            <div className="row">
              <button className="btn btn-primary" type="submit" disabled={Boolean(busy)}>Run Benchmark</button>
              <button className="btn" type="button" onClick={recommend} disabled={Boolean(busy)}>Recommend</button>
              <button className="btn" type="button" onClick={rollback} disabled={Boolean(busy)}>Rollback</button>
            </div>
          </form>
          {recommendation && (
            <div style={{ marginTop: 12 }}>
              <h4>Selection Recommendation</h4>
              <div className="muted">Recommended: {recommendation.recommended_tool_id || 'none'} (auto_activated: {String(recommendation.auto_activated)})</div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Candidate</th><th>Trust</th><th>Eligible</th><th>Action</th></tr></thead>
                  <tbody>
                    {(recommendation.candidates || []).map((c: any) => (
                      <tr key={c.tool_id}>
                        <td>{c.name}<div className="muted">v{c.version} · {c.lifecycle_status}</div></td>
                        <td>{c.trust_status}</td>
                        <td>{c.eligible ? 'yes' : 'no'}</td>
                        <td>
                          <button className="btn" onClick={() => activate(c.tool_id)} disabled={Boolean(busy) || !c.eligible}>
                            Activate
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          <h4>Recent Benchmarks</h4>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Canonical</th><th>Status</th><th>Winner</th></tr></thead>
              <tbody>
                {benchmarks.slice(0, 6).map((b: any) => (
                  <tr key={b.id}>
                    <td>{b.canonical_id}</td>
                    <td>{b.status}</td>
                    <td className="muted">{b.winner_tool_id || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <h3>Deduplication &amp; Platform Events</h3>
          <div className="row" style={{ marginBottom: 10 }}>
            <button className="btn" onClick={scanDedup} disabled={Boolean(busy)}>Scan Duplicates</button>
            <button className="btn" onClick={processEvents} disabled={Boolean(busy)}>Process Event Outbox</button>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Pair</th><th>Classification</th><th>Score</th></tr></thead>
              <tbody>
                {relationships.slice(0, 8).map((r: any) => (
                  <tr key={r.id}>
                    <td>{r.tool_a_name} ↔ {r.tool_b_name}</td>
                    <td><span className="badge info">{r.classification}</span></td>
                    <td>{Number(r.similarity_score || 0).toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h4>Recent Verification Runs</h4>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Suite</th><th>Status</th><th>Score</th><th>Risk</th></tr></thead>
              <tbody>
                {verifications.slice(0, 6).map((v: any) => (
                  <tr key={v.id}>
                    <td>{v.suite_name}</td>
                    <td><span className={`badge ${v.passed ? 'ok' : 'warn'}`}>{v.status}</span></td>
                    <td>{Number(v.score || 0).toFixed(2)}</td>
                    <td>{v.risk_level}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h4>Harvest Events &amp; Outbox</h4>
          <div className="muted" style={{ marginBottom: 6 }}>
            {harvestEvents.length} harvest events · {events.length} platform events
          </div>
        </div>
      </div>

      {output && (
        <div className="card">
          <h3>Last Result: {output.action}</h3>
          <pre className="pre-json">{JSON.stringify(output.result, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
