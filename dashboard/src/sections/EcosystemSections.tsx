import { useEffect, useState } from 'react';
import { apiRequest, TOOL_CATEGORIES } from '../api';

export function ToolRegistrySection() {
  const [data, setData] = useState<any>({ total: 0, items: [] });
  const [q, setQ] = useState('');
  const [category, setCategory] = useState('');
  const [execResult, setExecResult] = useState<any>(null);
  const [error, setError] = useState('');

  const load = (query = q, cat = category) => {
    const params = new URLSearchParams({ q: query, page_size: '50' });
    if (cat) params.set('category', cat);
    apiRequest(`/tools?${params.toString()}`).then(setData).catch((e) => setError(e.message));
  };

  useEffect(() => { void load('', ''); }, []);

  const quickRun = async (tool: any) => {
    setError('');
    const sample: Record<string, any> = {};
    if (tool.full_name === 'nexus.math.calculator') sample.expression = 'sqrt(144) + 8 * 2';
    else if (tool.full_name === 'nexus.data.stats_summary') sample.values = [10, 20, 30, 40, 50];
    else if (tool.full_name === 'nexus.text.text_metrics') sample.text = 'NEXUS TOOLX enables verified AI capabilities.';
    else if (tool.full_name === 'nexus.security.digest_hash') sample.content = 'nexus-toolx';
    else if (tool.full_name === 'nexus.research.citation_format') sample.title = 'MCP Protocol Spec';
    try {
      const res = await apiRequest(`/tools/${tool.id}/execute`, {
        method: 'POST',
        body: JSON.stringify({ params: sample }),
      });
      setExecResult({ tool: tool.full_name, ...res });
      await load();
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="card">
      <h3>Tool Registry ({data.total} discoverable tools)</h3>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="row" style={{ marginBottom: 14 }}>
        <input className="input" style={{ flex: 1, minWidth: 200 }} placeholder="Search tools..." value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="select" style={{ width: 220 }} value={category} onChange={(e) => { setCategory(e.target.value); void load(q, e.target.value); }}>
          <option value="">All 25 categories</option>
          {TOOL_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <button className="btn btn-primary" onClick={() => load(q, category)}>Search</button>
      </div>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Tool</th><th>Registry</th><th>Category</th><th>Trust</th><th>Usage</th><th>Action</th></tr></thead>
          <tbody>
            {data.items.map((t: any) => (
              <tr key={t.id}>
                <td><strong>{t.full_name}</strong><div className="muted">{t.description}</div></td>
                <td><span className="badge info">{t.registry === 'global' ? 'Global' : t.registry_scope}</span></td>
                <td className="muted">{t.category}</td>
                <td><span className={`badge ${t.trust_status === 'APPROVED' ? 'ok' : t.trust_status === 'UNTRUSTED' ? 'warn' : 'info'}`}>{t.trust_status}</span></td>
                <td>{t.usage_count}</td>
                <td><button className="btn" onClick={() => quickRun(t)}>Execute</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {execResult && <pre className="pre-json" style={{ marginTop: 14 }}>{JSON.stringify(execResult, null, 2)}</pre>}
    </div>
  );
}

export function ToolFactorySection() {
  const [namespace, setNamespace] = useState('custom.utils');
  const [name, setName] = useState('word_freq_top');
  const [description, setDescription] = useState('Compute top word frequencies safely inside sandbox');
  const [category, setCategory] = useState('file_processing');
  const [code, setCode] = useState('import collections\nimport re\n\ndef run(params: dict) -> dict:\n    words = re.findall(r"[a-z]+", str(params.get("text", "")).lower())\n    return {"top": collections.Counter(words).most_common(5)}\n');
  const [sample, setSample] = useState('{"text": "nexus toolx builds nexus verified tools"}');
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState('');

  const create = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError('');
    setOut(null);
    try {
      const smoke = JSON.parse(sample || '{}');
      const res = await apiRequest('/tools/factory', {
        method: 'POST',
        body: JSON.stringify({
          namespace, name, description, category, source_code: code, smoke_test_input: smoke, force_create: true,
        }),
      });
      setOut(res);
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="card">
      <h3>AI Tool Factory (Static Analysis + Sandbox Smoke Test)</h3>
      {error && <div className="alert alert-error">{error}</div>}
      <form onSubmit={create}>
        <div className="grid-2">
          <div className="field"><label htmlFor="f-ns">Namespace</label><input id="f-ns" className="input" value={namespace} onChange={(e) => setNamespace(e.target.value)} required /></div>
          <div className="field"><label htmlFor="f-name">Tool Name</label><input id="f-name" className="input" value={name} onChange={(e) => setName(e.target.value)} required /></div>
        </div>
        <div className="grid-2">
          <div className="field"><label htmlFor="f-desc">Description</label><input id="f-desc" className="input" value={description} onChange={(e) => setDescription(e.target.value)} required /></div>
          <div className="field"><label htmlFor="f-cat">Category</label><select id="f-cat" className="select" value={category} onChange={(e) => setCategory(e.target.value)}>{TOOL_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
        </div>
        <div className="field"><label htmlFor="f-code">Python Source (<code>def run(params: dict) -&gt; dict</code>)</label><textarea id="f-code" className="textarea" style={{ minHeight: 150 }} value={code} onChange={(e) => setCode(e.target.value)} /></div>
        <div className="field"><label htmlFor="f-sample">Smoke Test Input JSON</label><input id="f-sample" className="input" value={sample} onChange={(e) => setSample(e.target.value)} /></div>
        <button className="btn btn-primary" type="submit">Analyze, Sandbox-Test & Register Tool</button>
      </form>
      {out && <pre className="pre-json" style={{ marginTop: 14 }}>{JSON.stringify(out, null, 2)}</pre>}
    </div>
  );
}

export function AgentImportSection() {
  const [manifest, setManifest] = useState(JSON.stringify({
    namespace: 'agent.imported',
    name: 'reverse_text',
    description: 'Reverse an input string safely',
    category: 'custom_ai_tools',
    source_code: 'def run(params: dict) -> dict:\n    s = str(params.get("text", ""))\n    return {"reversed": s[::-1]}\n',
    sample_input: { text: 'nexus' },
  }, null, 2));
  const [history, setHistory] = useState<any[]>([]);
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState('');

  const load = () => apiRequest('/tools/imports').then((r) => setHistory(r.items || [])).catch(() => undefined);
  useEffect(() => { void load(); }, []);

  const submit = async () => {
    setError('');
    try {
      const res = await apiRequest('/tools/import', {
        method: 'POST',
        body: JSON.stringify({ manifest: JSON.parse(manifest), run_smoke_test: true }),
      });
      setOut(res);
      await load();
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <h3>Agent Import Center</h3>
        {error && <div className="alert alert-error">{error}</div>}
        <textarea className="textarea" style={{ minHeight: 220 }} value={manifest} onChange={(e) => setManifest(e.target.value)} />
        <button className="btn btn-primary" style={{ marginTop: 10 }} onClick={submit}>Validate & Import Tool</button>
        {out && <pre className="pre-json" style={{ marginTop: 12 }}>{JSON.stringify(out, null, 2)}</pre>}
      </div>
      <div className="card">
        <h3>Import History ({history.length})</h3>
        {history.length === 0 ? <div className="muted">No imports yet.</div> : <pre className="pre-json">{JSON.stringify(history, null, 2)}</pre>}
      </div>
    </div>
  );
}

export function FederationSection() {
  const [conns, setConns] = useState<any[]>([]);
  const [name, setName] = useState('');
  const [transport, setTransport] = useState('streamable-http');
  const [endpoint, setEndpoint] = useState('https://example.com/mcp');
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState('');

  const load = () => apiRequest('/federation/connections').then((r) => setConns(r.items || [])).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, []);

  const add = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError('');
    try {
      await apiRequest('/federation/connections', {
        method: 'POST',
        body: JSON.stringify({ name, transport, endpoint }),
      });
      setName('');
      await load();
    } catch (e: any) { setError(e.message); }
  };

  const discover = async (id: string) => {
    setError('');
    try {
      const res = await apiRequest(`/federation/connections/${id}/discover`, { method: 'POST' });
      setOut(res);
      await load();
    } catch (e: any) { setError(e.message); }
  };

  const healthCheck = async (id: string) => {
    setError('');
    try {
      const res = await apiRequest(`/federation/connections/${id}/health`, { method: 'POST' });
      setOut(res);
      await load();
    } catch (e: any) { setError(e.message); }
  };

  const healthClass = (status: string) =>
    status === 'healthy' ? 'ok' : status === 'registered' || status === 'unknown' ? 'warn' : status === 'revoked' || status === 'unreachable' ? 'bad' : 'info';

  return (
    <div className="grid-2">
      <div className="card">
        <h3>Register External MCP Server</h3>
        {error && <div className="alert alert-error">{error}</div>}
        <form onSubmit={add}>
          <div className="field"><label htmlFor="fed-name">Connection Name</label><input id="fed-name" className="input" value={name} onChange={(e) => setName(e.target.value)} required /></div>
          <div className="field"><label htmlFor="fed-tr">Transport</label><select id="fed-tr" className="select" value={transport} onChange={(e) => setTransport(e.target.value)}><option value="streamable-http">streamable-http</option><option value="stdio">stdio</option></select></div>
          <div className="field"><label htmlFor="fed-ep">Endpoint / Command</label><input id="fed-ep" className="input" value={endpoint} onChange={(e) => setEndpoint(e.target.value)} required /></div>
          <button className="btn btn-primary" type="submit">Add MCP Connection</button>
        </form>
      </div>
      <div className="card">
        <h3>Federated Connections ({conns.length})</h3>
        {conns.length === 0 ? <div className="muted">No external MCP servers registered.</div> : (
          <table>
            <thead><tr><th>Name</th><th>Transport</th><th>Health</th><th>Action</th></tr></thead>
            <tbody>
              {conns.map((c) => (
                <tr key={c.id}>
                  <td><strong>{c.name}</strong><div className="muted">{c.endpoint}</div></td>
                  <td>{c.transport}</td>
                  <td><span className={`badge ${healthClass(c.health_status)}`}>{c.health_status}</span></td>
                  <td>
                    <div className="row">
                      <button className="btn" onClick={() => discover(c.id)}>Discover</button>
                      <button className="btn" onClick={() => healthCheck(c.id)}>Health Check</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {out && <pre className="pre-json" style={{ marginTop: 12 }}>{JSON.stringify(out, null, 2)}</pre>}
      </div>
    </div>
  );
}

export function ReverseEngineeringSection() {
  const [objective, setObjective] = useState('Authorized OpenAPI compatibility analysis');
  const [headerHex, setHeaderHex] = useState('89504e470d0a1a0a');
  const [pySource, setPySource] = useState('class SampleClient:\n    def fetch_items(self):\n        return []\n');
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState('');

  const idFormat = async () => {
    setError('');
    try {
      setOut(await apiRequest('/reverse-engineering/format', { method: 'POST', body: JSON.stringify({ header_hex: headerHex, objective }) }));
    } catch (e: any) { setError(e.message); }
  };

  const inspectPy = async () => {
    setError('');
    try {
      setOut(await apiRequest('/reverse-engineering/python', { method: 'POST', body: JSON.stringify({ source_code: pySource, objective }) }));
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="card">
      <h3>Authorized Reverse Engineering Lab</h3>
      <p className="muted">Legitimate format, interface, and OpenAPI analysis only. Bypass, DRM circumvention, and credential theft are strictly blocked and logged.</p>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="field"><label htmlFor="re-obj">Authorization Objective</label><input id="re-obj" className="input" value={objective} onChange={(e) => setObjective(e.target.value)} /></div>
      <div className="grid-2">
        <div>
          <div className="field"><label htmlFor="re-hex">Magic Bytes (Hex)</label><input id="re-hex" className="input" value={headerHex} onChange={(e) => setHeaderHex(e.target.value)} /></div>
          <button className="btn" onClick={idFormat}>Identify Format</button>
        </div>
        <div>
          <div className="field"><label htmlFor="re-py">Python Interface Source</label><textarea id="re-py" className="textarea" value={pySource} onChange={(e) => setPySource(e.target.value)} /></div>
          <button className="btn btn-primary" onClick={inspectPy}>Inspect Interface AST</button>
        </div>
      </div>
      {out && <pre className="pre-json" style={{ marginTop: 14 }}>{JSON.stringify(out, null, 2)}</pre>}
    </div>
  );
}

export function WorkflowStudioSection() {
  const [workflows, setWorkflows] = useState<any[]>([]);
  const [tools, setTools] = useState<any[]>([]);
  const [name, setName] = useState('calc_and_hash');
  const [error, setError] = useState('');
  const [out, setOut] = useState<any>(null);

  const load = () =>
    Promise.all([apiRequest('/workflows'), apiRequest('/tools?page_size=50')])
      .then(([w, t]) => {
        setWorkflows(w.items || []);
        setTools(t.items || []);
      })
      .catch((e) => setError(e.message));

  useEffect(() => { void load(); }, []);

  const createDemo = async () => {
    setError('');
    const textTool = tools.find((t) => t.full_name === 'nexus.text.text_metrics');
    const hashTool = tools.find((t) => t.full_name === 'nexus.security.digest_hash');
    if (!textTool || !hashTool) {
      setError('Required native tools not found.');
      return;
    }
    try {
      const res = await apiRequest('/workflows', {
        method: 'POST',
        body: JSON.stringify({
          name,
          description: 'Analyze text metrics and hash the input content.',
          steps: [
            { id: 's1', tool_id: textTool.id, input_mapping: { text: '$input.text' } },
            { id: 's2', tool_id: hashTool.id, depends_on: ['s1'], input_mapping: { content: '$input.text' } },
          ],
        }),
      });
      setOut(res);
      await load();
    } catch (e: any) { setError(e.message); }
  };

  const runWf = async (id: string) => {
    setError('');
    try {
      setOut(await apiRequest(`/workflows/${id}/execute`, {
        method: 'POST',
        body: JSON.stringify({ input_payload: { text: 'NEXUS TOOLX workflow composition verified' } }),
      }));
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="card">
      <h3>Workflow Studio (DAG Tool Composition)</h3>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="row" style={{ marginBottom: 14 }}>
        <input className="input" style={{ maxWidth: 260 }} value={name} onChange={(e) => setName(e.target.value)} />
        <button className="btn btn-primary" onClick={createDemo}>Create 2-Step Verified DAG</button>
      </div>
      {workflows.length === 0 ? <div className="muted">No workflows created yet.</div> : (
        <table>
          <thead><tr><th>Name</th><th>Validation</th><th>Steps</th><th>Action</th></tr></thead>
          <tbody>
            {workflows.map((w) => (
              <tr key={w.id}>
                <td><strong>{w.name}</strong></td>
                <td><span className="badge ok">{w.validation_status}</span></td>
                <td>{(w.graph_json?.steps || []).length}</td>
                <td><button className="btn" onClick={() => runWf(w.id)}>Run DAG</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {out && <pre className="pre-json" style={{ marginTop: 14 }}>{JSON.stringify(out, null, 2)}</pre>}
    </div>
  );
}
