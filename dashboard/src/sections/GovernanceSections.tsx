import { useEffect, useState } from 'react';
import { apiRequest } from '../api';

export function SecurityCenterSection() {
  const [posture, setPosture] = useState<any>(null);
  const [scanCode, setScanCode] = useState('import os\nos.system("id")\n');
  const [scanOut, setScanOut] = useState<any>(null);
  const [error, setError] = useState('');

  const load = () => apiRequest('/security/posture').then(setPosture).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, []);

  const scan = async () => {
    setError('');
    try {
      setScanOut(await apiRequest('/security/scan', { method: 'POST', body: JSON.stringify({ python_code: scanCode }) }));
    } catch (e: any) { setError(e.message); }
  };

  const toggleStop = async (stop: boolean) => {
    setError('');
    try {
      await apiRequest('/security/emergency-stop', { method: 'POST', body: JSON.stringify({ stop, reason: 'dashboard_operator' }) });
      await load();
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <h3>Security Posture & Emergency Stop</h3>
        {error && <div className="alert alert-error">{error}</div>}
        {posture && (
          <div className="grid-4" style={{ gridTemplateColumns: '1fr 1fr' }}>
            <div className="card" style={{ margin: 0 }}><div className="muted">Blocked Events</div><div className="metric-value">{posture.summary.blocked_events_total}</div></div>
            <div className="card" style={{ margin: 0 }}><div className="muted">Quarantined Tools</div><div className="metric-value">{posture.summary.quarantined_tools}</div></div>
          </div>
        )}
        <div className="row" style={{ marginTop: 14 }}>
          <button className="btn btn-danger" onClick={() => toggleStop(true)}>Trigger Emergency Stop</button>
          <button className="btn" onClick={() => toggleStop(false)}>Resume Runtime</button>
        </div>
        <h4 style={{ marginTop: 16 }}>Recent Security Events</h4>
        {posture && posture.events.length === 0 ? <div className="muted">No security events recorded.</div> : (
          <pre className="pre-json">{JSON.stringify(posture?.events || [], null, 2)}</pre>
        )}
      </div>

      <div className="card">
        <h3>Static Code & Secret Scanner</h3>
        <textarea className="textarea" value={scanCode} onChange={(e) => setScanCode(e.target.value)} />
        <button className="btn btn-primary" style={{ marginTop: 10 }} onClick={scan}>Scan Payload</button>
        {scanOut && <pre className="pre-json" style={{ marginTop: 12 }}>{JSON.stringify(scanOut, null, 2)}</pre>}
      </div>
    </div>
  );
}

export function VerificationLabSection() {
  const [data, setData] = useState<any>({ runs: [], tool_tests: [] });
  const [tools, setTools] = useState<any[]>([]);
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState('');

  const load = () =>
    Promise.all([apiRequest('/evaluations'), apiRequest('/tools?page_size=50')])
      .then(([ev, t]) => { setData(ev); setTools(t.items || []); })
      .catch((e) => setError(e.message));

  useEffect(() => { void load(); }, []);

  const verifyMath = async () => {
    setError('');
    const calc = tools.find((t) => t.full_name === 'nexus.math.calculator');
    if (!calc) return;
    try {
      const res = await apiRequest(`/tools/${calc.id}/verify`, {
        method: 'POST',
        body: JSON.stringify({
          suite_name: 'math_regression_check',
          test_cases: [
            { input: { expression: '2 + 2 * 5' }, expect_equals: { result: 12.0 } },
            { input: { expression: 'sqrt(81)' }, expect_equals: { result: 9.0 } },
          ],
        }),
      });
      setOut(res);
      await load();
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="card">
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <h3 style={{ margin: 0 }}>Testing & Verification Lab</h3>
        <button className="btn btn-primary" onClick={verifyMath}>Run Calculator Verification Suite</button>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {out && <pre className="pre-json" style={{ marginBottom: 14 }}>{JSON.stringify(out, null, 2)}</pre>}
      <h4>Evaluation Runs ({data.runs.length})</h4>
      {data.runs.length === 0 ? <div className="muted">No evaluation runs recorded yet.</div> : <pre className="pre-json">{JSON.stringify(data.runs, null, 2)}</pre>}
    </div>
  );
}

export function AnalyticsSection() {
  const [data, setData] = useState<any>(null);
  const [sim, setSim] = useState<any>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    apiRequest('/analytics').then(setData).catch((e) => setError(e.message));
  }, []);

  const runSim = () =>
    apiRequest('/simulations/monte-carlo', {
      method: 'POST',
      body: JSON.stringify({ scenario_name: 'Capacity Growth Projection', base_value: 100, drift_mean: 0.04, volatility: 0.08, steps: 12, trials: 500, seed: 42 }),
    }).then(setSim).catch((e) => setError(e.message));

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      {data && (
        <div className="grid-4">
          <div className="card"><div className="muted">p50 Latency</div><div className="metric-value">{data.performance.p50_latency_ms} ms</div></div>
          <div className="card"><div className="muted">p95 Latency</div><div className="metric-value">{data.performance.p95_latency_ms} ms</div></div>
          <div className="card"><div className="muted">Error Rate</div><div className="metric-value">{(data.performance.error_rate * 100).toFixed(1)}%</div></div>
          <div className="card"><div className="muted">Benchmark Metadata Rows</div><div className="metric-value">{data.benchmark_records}</div></div>
        </div>
      )}
      <div className="card">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h3 style={{ margin: 0 }}>Monte Carlo Simulation</h3>
          <button className="btn btn-primary" onClick={runSim}>Run Reproducible Simulation (seed=42)</button>
        </div>
        {sim && <pre className="pre-json" style={{ marginTop: 12 }}>{JSON.stringify(sim, null, 2)}</pre>}
      </div>
      {data && (
        <div className="card">
          <h3>Category Distribution (25 Categories)</h3>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Category</th><th>Live Tools</th></tr></thead>
              <tbody>
                {data.categories_live.map((c: any) => (
                  <tr key={c.category}><td><code>{c.category}</code></td><td>{c.count}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

export function AdminSection() {
  const [audit, setAudit] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [approvals, setApprovals] = useState<any[]>([]);
  const [improvements, setImprovements] = useState<any[]>([]);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  const load = () =>
    Promise.all([
      apiRequest('/audit?limit=30'),
      apiRequest('/admin/jobs'),
      apiRequest('/approvals'),
      apiRequest('/improvements'),
    ])
      .then(([a, j, ap, im]) => {
        setAudit(a.items || []);
        setJobs(j.items || []);
        setApprovals(ap.items || []);
        setImprovements(im.items || []);
      })
      .catch((e) => setError(e.message));

  useEffect(() => { void load(); }, []);

  const triggerBackup = async () => {
    setError('');
    try {
      const res = await apiRequest('/admin/jobs/backup', { method: 'POST' });
      setMsg(`Backup triggered: ${JSON.stringify(res.inline_snapshot)}`);
      await load();
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      {msg && <div className="alert alert-ok">{msg}</div>}
      <div className="card">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h3 style={{ margin: 0 }}>Administration, Backups & Governance</h3>
          <button className="btn btn-primary" onClick={triggerBackup}>Snapshot Database Backup</button>
        </div>
      </div>
      <div className="grid-2">
        <div className="card"><h4>Pending / Recent Approvals ({approvals.length})</h4><pre className="pre-json">{JSON.stringify(approvals, null, 2)}</pre></div>
        <div className="card"><h4>Self-Improvement Proposals ({improvements.length})</h4><pre className="pre-json">{JSON.stringify(improvements, null, 2)}</pre></div>
      </div>
      <div className="grid-2">
        <div className="card"><h4>Background Jobs ({jobs.length})</h4><pre className="pre-json">{JSON.stringify(jobs, null, 2)}</pre></div>
        <div className="card"><h4>Audit Trail ({audit.length})</h4><pre className="pre-json">{JSON.stringify(audit, null, 2)}</pre></div>
      </div>
    </div>
  );
}
