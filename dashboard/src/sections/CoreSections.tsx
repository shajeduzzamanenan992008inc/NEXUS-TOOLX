import { useEffect, useState } from 'react';
import { apiRequest, MEMORY_CATEGORIES } from '../api';

export function OverviewSection() {
  const [data, setData] = useState<any>(null);
  const [engines, setEngines] = useState<any[]>([]);
  const [diag, setDiag] = useState<any>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const load = () => {
    setLoading(true);
    setError('');
    Promise.all([apiRequest('/overview'), apiRequest('/engines'), apiRequest('/diagnostics')])
      .then(([ov, eng, d]) => {
        setData(ov);
        setEngines(eng.items || []);
        setDiag(d);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  if (error) return <div className="alert alert-error">{error}</div>;
  if (!data) return <div className="card muted">Loading live workspace telemetry...</div>;

  const overall = diag?.overall || 'unknown';
  const statusClass = (status: string) =>
    status === 'healthy' || status === 'loaded'
      ? 'ok'
      : status === 'degraded' || status === 'not_tested' || status === 'deterministic_fallback'
        ? 'warn'
        : status === 'unconfigured' || status === 'unknown'
          ? 'info'
          : 'bad';
  const componentLabels: Record<string, string> = {
    database: 'Database',
    cache: 'Cache',
    mcp_server_builtin: 'NEXUS MCP Server',
    mcp_external_connections: 'External MCP Connections',
    ai_providers: 'AI Providers',
    tools: 'Tool Execution Runtime',
    agents: 'Agent Runtime',
    workflows: 'Workflows',
    background_jobs: 'Background Jobs',
    security: 'Security Controls',
  };

  return (
    <div>
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <span className="muted">Live runtime status from /api/v1/diagnostics</span>
        <button className="btn" onClick={load} disabled={loading}>{loading ? 'Refreshing...' : 'Refresh Status'}</button>
      </div>
      <div className="grid-4">
        <div className="card">
          <div className="muted">Intelligence Engines</div>
          <div className="metric-value">{data.engines_count}</div>
          <span className={`badge ${statusClass(overall)}`}>
            {diag ? `Runtime ${overall}` : 'Status unknown'}
          </span>
          <div className="muted" style={{ marginTop: 4 }}>
            {engines.filter((e) => e.runtime_status === 'loaded').length}/{engines.length} modules loaded
          </div>
        </div>
        <div className="card">
          <div className="muted">Registered Tools (Live)</div>
          <div className="metric-value">{data.capabilities.tools_total}</div>
          <div className="muted">{data.capabilities.tools_approved} approved</div>
        </div>
        <div className="card">
          <div className="muted">Tool Executions</div>
          <div className="metric-value">{data.capabilities.executions_sampled}</div>
          <div className="muted">
            Success rate:{' '}
            {data.capabilities.execution_success_rate === null
              ? 'No runs yet'
              : `${(data.capabilities.execution_success_rate * 100).toFixed(1)}%`}
          </div>
        </div>
        <div className="card">
          <div className="muted">Blocked Security Events</div>
          <div className="metric-value">{data.security.blocked_events_total}</div>
          <span className={`badge ${data.runtime.emergency_stopped ? 'bad' : 'ok'}`}>
            {data.runtime.emergency_stopped ? 'EMERGENCY STOP' : 'Runtime Active'}
          </span>
        </div>
      </div>

      {diag && (
        <div className="card">
          <h3>System Diagnostics (real checks)</h3>
          <div className="grid-2">
            {Object.entries(diag.components || {}).filter(([key]) => componentLabels[key]).map(([key, value]: any) => (
              <div key={key} className="card" style={{ margin: 0, padding: 12 }}>
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <strong>{componentLabels[key]}</strong>
                  <span className={`badge ${statusClass(value.status)}`}>{value.status}</span>
                </div>
                {key === 'mcp_server_builtin' && (
                  <div className="muted">{value.tools_count} tools · {value.resources_count} resources</div>
                )}
                {key === 'ai_providers' && (
                  <div className="muted">{value.live_models} verified healthy · {value.providers?.length || 0} configured profiles</div>
                )}
                {key === 'tools' && (
                  <div className="muted">{value.executable} executable / {value.total_visible} visible</div>
                )}
                {key === 'database' && <div className="muted">dialect: {value.dialect}</div>}
                {key === 'cache' && <div className="muted">backend: {value.backend}</div>}
              </div>
            ))}
          </div>
          {diag.warnings?.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <div className="muted">Warnings (honest limitations)</div>
              <ul className="muted">
                {diag.warnings.map((w: string) => <li key={w}>{w}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}

      <div className="card">
        <h3>30 Intelligence Engines</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Engine</th>
                <th>Layer</th>
                <th>Runtime Status</th>
                <th>Module</th>
              </tr>
            </thead>
            <tbody>
              {engines.map((e) => (
                <tr key={e.engine_id}>
                  <td>{e.engine_number}</td>
                  <td>
                    <strong>{e.name}</strong>
                    <div className="muted">{e.description}</div>
                  </td>
                  <td><span className="badge info">{e.layer}</span></td>
                  <td>
                    <span className={`badge ${statusClass(e.runtime_status)}`}>{e.runtime_status}</span>
                    {e.declared_status && <div className="muted">declared: {e.declared_status}</div>}
                  </td>
                  <td><code>{e.module_path}</code></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export function AgentCenterSection() {
  const [agents, setAgents] = useState<any[]>([]);
  const [compat, setCompat] = useState<Record<string, any>>({});
  const [name, setName] = useState('');
  const [platform, setPlatform] = useState('claude');
  const [autonomy, setAutonomy] = useState('L2');
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState('');

  const load = () =>
    Promise.all([apiRequest('/agents'), apiRequest('/agents/compatibility')])
      .then(([a, c]) => {
        setAgents(a.items || []);
        setCompat(c.platforms || {});
      })
      .catch((e) => setError(e.message));

  useEffect(() => {
    void load();
  }, []);

  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError('');
    setResult(null);
    try {
      const res = await apiRequest('/agents', {
        method: 'POST',
        body: JSON.stringify({
          name,
          agent_type: 'external',
          platform,
          autonomy_level: autonomy,
          issue_api_key: true,
        }),
      });
      setResult(res);
      setName('');
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <h3>Register External AI Agent</h3>
        {error && <div className="alert alert-error">{error}</div>}
        <form onSubmit={submit}>
          <div className="field">
            <label htmlFor="agent-name">Agent Name</label>
            <input id="agent-name" className="input" value={name} onChange={(e) => setName(e.target.value)} required placeholder="claude-researcher" />
          </div>
          <div className="field">
            <label htmlFor="agent-platform">Platform Adapter</label>
            <select id="agent-platform" className="select" value={platform} onChange={(e) => setPlatform(e.target.value)}>
              {Object.keys(compat).map((k) => (
                <option key={k} value={k}>{compat[k].display_name}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="agent-auto">Autonomy Level</label>
            <select id="agent-auto" className="select" value={autonomy} onChange={(e) => setAutonomy(e.target.value)}>
              {['L0', 'L1', 'L2', 'L3', 'L4', 'L5'].map((lv) => (
                <option key={lv} value={lv}>{lv}</option>
              ))}
            </select>
          </div>
          <button className="btn btn-primary" type="submit">Register Agent & Issue Scoped Key</button>
        </form>
        {result && (
          <div style={{ marginTop: 12 }}>
            <div className="alert alert-ok">Agent registered. Copy API key once; it is stored hashed.</div>
            <pre className="pre-json">{JSON.stringify(result, null, 2)}</pre>
          </div>
        )}
      </div>

      <div className="card">
        <h3>Connected Agents ({agents.length})</h3>
        {agents.length === 0 ? (
          <div className="muted">No external agents registered yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Platform</th><th>Autonomy</th><th>Status</th></tr></thead>
              <tbody>
                {agents.map((a) => (
                  <tr key={a.id}>
                    <td><strong>{a.name}</strong></td>
                    <td>{a.platform}</td>
                    <td><span className="badge info">{a.autonomy_level}</span></td>
                    <td><span className="badge ok">{a.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <h4 style={{ marginTop: 18 }}>MCP Platform Compatibility Matrix</h4>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Platform</th><th>Transport</th><th>list_changed</th><th>Refresh Strategy</th></tr></thead>
            <tbody>
              {Object.entries(compat).map(([k, p]) => (
                <tr key={k}>
                  <td>{p.display_name}</td>
                  <td><code>{p.preferred_transport}</code></td>
                  <td><span className={`badge ${p.supports_list_changed ? 'ok' : 'warn'}`}>{p.supports_list_changed ? 'Yes' : 'No'}</span></td>
                  <td className="muted">{p.refresh_strategy}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export function ModelCenterSection() {
  const [data, setData] = useState<any>(null);
  const [prompt, setPrompt] = useState('Analyze database indexing trade-offs for pgvector');
  const [invoke, setInvoke] = useState(false);
  const [routeOut, setRouteOut] = useState<any>(null);
  const [healthOut, setHealthOut] = useState<Record<string, any>>({});
  const [discovered, setDiscovered] = useState<Record<string, any>>({});
  const [error, setError] = useState('');

  const load = () => apiRequest('/models').then(setData).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  const checkHealth = async (id: string) => {
    setError('');
    try {
      const res = await apiRequest(`/models/${id}/health`, { method: 'POST' });
      setHealthOut((prev) => ({ ...prev, [id]: res }));
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  };

  const discoverModels = async (id: string) => {
    setError('');
    try {
      const res = await apiRequest(`/models/${id}/models`);
      setDiscovered((prev) => ({ ...prev, [id]: res }));
    } catch (e: any) {
      setError(e.message);
    }
  };

  const runRoute = async () => {
    setError('');
    try {
      const res = await apiRequest('/models/route', {
        method: 'POST',
        body: JSON.stringify({ prompt, task_type: 'reasoning', prefer_reasoning: true, invoke }),
      });
      setRouteOut(res);
    } catch (e: any) {
      setError(e.message);
    }
  };

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="card">
        <h3>Configured Model Providers</h3>
        {!data ? (
          <div className="muted">Loading providers...</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Type</th><th>API Key Env</th><th>Local</th><th>Configured</th><th>Health (recorded)</th><th>Actions</th></tr></thead>
              <tbody>
                {data.providers.map((p: any) => (
                  <tr key={p.id}>
                    <td><strong>{p.name}</strong></td>
                    <td><code>{p.provider_type}</code></td>
                    <td><code>{p.api_key_env || 'none'}</code></td>
                    <td>{p.is_local ? 'Yes' : 'No'}</td>
                    <td>
                      <span className={`badge ${p.provider_type === 'local_deterministic' ? 'warn' : p.configured ? 'ok' : 'warn'}`}>
                        {p.provider_type === 'local_deterministic' ? 'Deterministic (non-LLM)' : p.configured ? 'Configured' : 'Key Missing'}
                      </span>
                    </td>
                    <td><span className={`badge ${p.health_status === 'healthy' ? 'ok' : p.health_status === 'unconfigured' || p.health_status === 'unknown' ? 'info' : 'warn'}`}>{p.health_status}</span></td>
                    <td>
                      <div className="row">
                        <button className="btn" onClick={() => checkHealth(p.id)}>Health Check</button>
                        <button className="btn" onClick={() => discoverModels(p.id)}>Models</button>
                      </div>
                      {healthOut[p.id] && (
                        <div className="muted" style={{ marginTop: 4 }}>
                          {healthOut[p.id].health.status}: {healthOut[p.id].health.detail}
                        </div>
                      )}
                      {discovered[p.id] && (
                        <div className="muted" style={{ marginTop: 4 }}>
                          {discovered[p.id].status === 'ok' ? `${discovered[p.id].models.length} models: ${discovered[p.id].models.slice(0, 3).join(', ')}` : discovered[p.id].error}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <h3>Model Intelligence Router</h3>
        <div className="field">
          <label htmlFor="route-prompt">Task Prompt</label>
          <input id="route-prompt" className="input" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
        </div>
        <div className="row" style={{ marginBottom: 12 }}>
          <label className="row muted" style={{ cursor: 'pointer' }}>
            <input type="checkbox" checked={invoke} onChange={(e) => setInvoke(e.target.checked)} />
            Execute invocation against top configured adapter
          </label>
          <button className="btn btn-primary" onClick={runRoute}>Rank & Route Model</button>
        </div>
        {routeOut && <pre className="pre-json">{JSON.stringify(routeOut, null, 2)}</pre>}
      </div>
    </div>
  );
}

export function OrchestratorSection() {
  const [objective, setObjective] = useState('Design a secure multi-agent research workflow with evidence verification');
  const [out, setOut] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const run = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest('/orchestrate', {
        method: 'POST',
        body: JSON.stringify({ objective, max_agents: 5 }),
      });
      setOut(res);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="card">
      <h3>Central Cognitive Orchestrator</h3>
      <p className="muted">Unifies intent analysis, memory recall, tool recommendation, reasoning framing, planning, model routing, and bounded multi-agent review.</p>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="field">
        <label htmlFor="orch-obj">Objective</label>
        <textarea id="orch-obj" className="textarea" value={objective} onChange={(e) => setObjective(e.target.value)} />
      </div>
      <button className="btn btn-primary" onClick={run} disabled={loading}>
        {loading ? 'Orchestrating...' : 'Run Cognitive Orchestrator'}
      </button>
      {out && <pre className="pre-json" style={{ marginTop: 14 }}>{JSON.stringify(out, null, 2)}</pre>}
    </div>
  );
}

export function MultiAgentSection() {
  const [specialists, setSpecialists] = useState<any[]>([]);
  const [objective, setObjective] = useState('Audit security and architecture of our API gateway');
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    apiRequest('/agents/specialists').then((r) => setSpecialists(r.items || [])).catch((e) => setError(e.message));
  }, []);

  const run = async () => {
    setError('');
    try {
      const res = await apiRequest('/multi-agent/run', {
        method: 'POST',
        body: JSON.stringify({ objective, max_depth: 3, max_iterations: 6 }),
      });
      setOut(res);
    } catch (e: any) {
      setError(e.message);
    }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <h3>13 Specialist Agents</h3>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Specialist</th><th>Focus</th></tr></thead>
            <tbody>
              {specialists.map((s) => (
                <tr key={s.role}><td><strong>{s.name}</strong><div className="muted"><code>{s.role}</code></div></td><td className="muted">{s.focus}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <div className="card">
        <h3>Run Bounded Collaboration</h3>
        {error && <div className="alert alert-error">{error}</div>}
        <div className="field">
          <label htmlFor="ma-obj">Task Objective</label>
          <textarea id="ma-obj" className="textarea" value={objective} onChange={(e) => setObjective(e.target.value)} />
        </div>
        <button className="btn btn-primary" onClick={run}>Execute Multi-Agent Team</button>
        {out && <pre className="pre-json" style={{ marginTop: 14 }}>{JSON.stringify(out, null, 2)}</pre>}
      </div>
    </div>
  );
}

export function MemorySection() {
  const [items, setItems] = useState<any[]>([]);
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('semantic');
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [error, setError] = useState('');
  const [ok, setOk] = useState('');

  const load = (q = query) =>
    apiRequest(`/memory?q=${encodeURIComponent(q)}`).then((r) => setItems(r.items || [])).catch((e) => setError(e.message));

  useEffect(() => {
    void load('');
  }, []);

  const add = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError('');
    setOk('');
    try {
      await apiRequest('/memory', {
        method: 'POST',
        body: JSON.stringify({ category, title, content, source: 'dashboard' }),
      });
      setTitle('');
      setContent('');
      setOk('Memory stored with version history.');
      await load('');
    } catch (e: any) {
      setError(e.message);
    }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <h3>Store Memory (Secret-Protected)</h3>
        {error && <div className="alert alert-error">{error}</div>}
        {ok && <div className="alert alert-ok">{ok}</div>}
        <form onSubmit={add}>
          <div className="field">
            <label htmlFor="mem-cat">Category</label>
            <select id="mem-cat" className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
              {MEMORY_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="mem-title">Title</label>
            <input id="mem-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} required />
          </div>
          <div className="field">
            <label htmlFor="mem-content">Content</label>
            <textarea id="mem-content" className="textarea" value={content} onChange={(e) => setContent(e.target.value)} required />
          </div>
          <button className="btn btn-primary" type="submit">Save Memory</button>
        </form>
      </div>

      <div className="card">
        <h3>Search Persistent Memory</h3>
        <div className="row" style={{ marginBottom: 12 }}>
          <input className="input" style={{ flex: 1 }} placeholder="Semantic/lexical query..." value={query} onChange={(e) => setQuery(e.target.value)} />
          <button className="btn" onClick={() => load(query)}>Search</button>
        </div>
        {items.length === 0 ? (
          <div className="muted">No memory records yet.</div>
        ) : (
          items.map((m) => (
            <div key={m.id} className="card" style={{ marginBottom: 10, padding: 12 }}>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <strong>{m.title}</strong>
                <span className="badge info">{m.category} v{m.version}</span>
              </div>
              <p className="muted" style={{ margin: '6px 0' }}>{m.content}</p>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

export function KnowledgeGraphSection() {
  const [graph, setGraph] = useState<{ nodes: any[]; edges: any[] }>({ nodes: [], edges: [] });
  const [entityType, setEntityType] = useState('concept');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [error, setError] = useState('');

  const load = () => apiRequest('/knowledge/graph').then(setGraph).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, []);

  const add = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError('');
    try {
      await apiRequest('/knowledge/entities', {
        method: 'POST',
        body: JSON.stringify({ entity_type: entityType, name, description, source: 'dashboard' }),
      });
      setName('');
      setDescription('');
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <h3>Upsert Entity</h3>
        {error && <div className="alert alert-error">{error}</div>}
        <form onSubmit={add}>
          <div className="field"><label htmlFor="kg-type">Type</label><input id="kg-type" className="input" value={entityType} onChange={(e) => setEntityType(e.target.value)} required /></div>
          <div className="field"><label htmlFor="kg-name">Name</label><input id="kg-name" className="input" value={name} onChange={(e) => setName(e.target.value)} required /></div>
          <div className="field"><label htmlFor="kg-desc">Description</label><textarea id="kg-desc" className="textarea" value={description} onChange={(e) => setDescription(e.target.value)} /></div>
          <button className="btn btn-primary" type="submit">Save Entity</button>
        </form>
      </div>
      <div className="card">
        <h3>Graph Snapshot ({graph.nodes.length} nodes / {graph.edges.length} edges)</h3>
        {graph.nodes.length === 0 ? <div className="muted">No entities yet.</div> : <pre className="pre-json">{JSON.stringify(graph, null, 2)}</pre>}
      </div>
    </div>
  );
}

export function ResearchSection() {
  const [sources, setSources] = useState<any[]>([]);
  const [title, setTitle] = useState('');
  const [url, setUrl] = useState('');
  const [excerpt, setExcerpt] = useState('');
  const [label, setLabel] = useState('evidence');
  const [synth, setSynth] = useState<any>(null);
  const [error, setError] = useState('');

  const load = () => apiRequest('/research/sources').then((r) => setSources(r.items || [])).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, []);

  const add = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError('');
    try {
      await apiRequest('/research/sources', {
        method: 'POST',
        body: JSON.stringify({ title, url, excerpt, epistemic_label: label, source_type: 'technical_doc' }),
      });
      setTitle(''); setUrl(''); setExcerpt('');
      await load();
    } catch (e: any) { setError(e.message); }
  };

  const runSynth = () => apiRequest('/research/synthesize').then(setSynth).catch((e) => setError(e.message));

  return (
    <div className="grid-2">
      <div className="card">
        <h3>Add Evidence Source</h3>
        {error && <div className="alert alert-error">{error}</div>}
        <form onSubmit={add}>
          <div className="field"><label htmlFor="res-title">Title</label><input id="res-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} required /></div>
          <div className="field"><label htmlFor="res-url">Source URL (optional)</label><input id="res-url" className="input" value={url} onChange={(e) => setUrl(e.target.value)} /></div>
          <div className="field">
            <label htmlFor="res-label">Epistemic Label</label>
            <select id="res-label" className="select" value={label} onChange={(e) => setLabel(e.target.value)}>
              {['fact', 'evidence', 'assumption', 'hypothesis', 'opinion', 'conclusion'].map((l) => <option key={l} value={l}>{l}</option>)}
            </select>
          </div>
          <div className="field"><label htmlFor="res-ex">Excerpt</label><textarea id="res-ex" className="textarea" value={excerpt} onChange={(e) => setExcerpt(e.target.value)} required /></div>
          <button className="btn btn-primary" type="submit">Add Source</button>
        </form>
      </div>
      <div className="card">
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
          <h3 style={{ margin: 0 }}>Sources ({sources.length})</h3>
          <button className="btn" onClick={runSynth}>Synthesize & Detect Contradictions</button>
        </div>
        {sources.length === 0 ? <div className="muted">No sources added yet.</div> : sources.map((s) => (
          <div key={s.id} className="card" style={{ padding: 12, marginBottom: 10 }}>
            <strong>{s.title}</strong>
            <div className="row" style={{ marginTop: 4 }}>
              <span className="badge info">{s.epistemic_label}</span>
              <span className="badge ok">cred: {s.credibility_score}</span>
            </div>
            <p className="muted" style={{ margin: '6px 0' }}>{s.excerpt}</p>
          </div>
        ))}
        {synth && <pre className="pre-json">{JSON.stringify(synth, null, 2)}</pre>}
      </div>
    </div>
  );
}
