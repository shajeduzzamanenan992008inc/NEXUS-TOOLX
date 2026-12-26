import { useEffect, useState } from 'react';
import { apiRequest, TOOL_CATEGORIES } from '../api';

export function UserDashboardSection() {
  const [section, setSection] = useState<'overview' | 'import' | 'mcp' | 'agents' | 'library' | 'activity' | 'permissions' | 'settings' | 'chatbot'>('overview');
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState('');
  const [chatMessage, setChatMessage] = useState('');
  const [chatResponse, setChatResponse] = useState<string | null>(null);
  const [chatHistory, setChatHistory] = useState<Array<{role: string, content: string}>>([]);
  const [isThinking, setIsThinking] = useState(false);

  // Load initial data
  useEffect(() => {
    Promise.all([
      apiRequest('/overview'),
      apiRequest('/mcp/connections'),
      apiRequest('/tools?page_size=50'),
    ]).then(([ov, mcp, tools]) => {
      setData({ overview: ov, mcp: mcp, tools: tools.items || [] });
    }).catch((e) => setError(e.message));
  }, []);

  const switchSection = (sec: string) => setSection(sec);

  // Chatbot functionality
  const sendChat = async () => {
    if (!chatMessage.trim()) return;
    setIsThinking(true);
    setChatHistory((prev) => [...prev, {role: 'user', content: chatMessage}]);
    setChatMessage('');

    try {
      const res = await apiRequest('/chatbot', {
        method: 'POST',
        body: JSON.stringify({ message: chatMessage }),
      });
      setChatResponse(res.response);
      setChatHistory((prev) => [...prev, {role: 'assistant', content: res.response}]);
    } catch (e: any) {
      setChatHistory((prev) => [...prev, {role: 'assistant', content: `Error: ${e.message}`}]);
    } finally {
      setIsThinking(false);
    }
  };

  const renderOverview = () => {
    if (!data?.overview) return <div className="card muted">Loading overview...</div>;
    const d = data.overview;
    return (
      <div>
        <h3>Workspace Overview</h3>
        <div className="grid-4">
          <div className="card">
            <div className="muted">Tools Total</div>
            <div className="metric-value">{d.capabilities?.tools_total || 0}</div>
          </div>
          <div className="card">
            <div className="muted">Tools Approved</div>
            <div className="metric-value">{d.capabilities?.tools_approved || 0}</div>
          </div>
          <div className="card">
            <div className="muted">AI Providers</div>
            <div className="metric-value">{d.capabilities?.ai_providers?.length || 0}</div>
          </div>
          <div className="card">
            <div className="muted">Active Agents</div>
            <div className="metric-value">{d.capabilities?.agents || 0}</div>
          </div>
        </div>
      </div>
    );
  };

  const renderImport = () => {
    return (
      <div>
        <h3>Personal Tool Import</h3>
        <p>Users can import supported tools and packages using:</p>
        <ul>
          <li>JSON</li>
          <li>ZIP</li>
          <li>Supported MCP packages</li>
          <li>Authorized supported MCP sources</li>
          <li>Other verified import formats already supported by the architecture</li>
        </ul>
        <p>{/* Import form would go here */}</p>
        <p className="muted">Import progress and status will appear here.</p>

        <p style={{ marginTop: 12, fontSize: 12, color: '#666' }}>
          Permission-based import policy:<br/>
          • Permission Available = Direct Import<br/>
          • Permission Missing = Ask User<br/>
          • User Approves = Import<br/>
          • User Rejects = Skip<br/>
          • Never silently import without authorization
        </p>
      </div>
    );
  };

  const renderMCP = () => {
    if (!data?.mcp) return <div className="card muted">Loading MCP connections...</div>;
    return (
      <div>
        <h3>My MCP Connection</h3>
        <div className="grid-2">
          <div className="card">
            <div className="muted">Connection Status</div>
            <div className="metric-value">{data.mcp.status || 'disconnected'}</div>
          </div>
          <div className="card">
            <div className="muted">Endpoint</div>
            <div className="metric-value">{data.mcp.endpoint || 'not configured'}</div>
          </div>
        </div>
        <p className="muted">Configure your personal MCP endpoint and authentication here.</p>
      </div>
    );
  };

  const renderAgents = () => {
    return (
      <div>
        <h3>AI Agent Connections</h3>
        <p>Support compatible MCP clients including Claude, Cursor, VS Code, and other compatible AI applications.</p>
        <p className="muted">Connection instructions and configuration will appear here.</p>
      </div>
    );
  };

  const renderLibrary = () => {
    if (!data?.tools) return <div className="card muted">Loading global tool library...</div>;
    return (
      <div>
        <h3>Global Tool Library</h3>
        <div className="row" style={{ marginBottom: 14 }}>
          <input className="input" style={{ flex: 1, minWidth: 200 }} placeholder="Search tools..." />
          <select className="select">
            <option value="">All categories</option>
            {TOOL_CATEGORIES.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <button className="btn btn-primary" style={{ marginLeft: 8 }}>Search</button>
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Tool</th><th>Scope</th><th>Category</th><th>Trust</th></tr></thead>
            <tbody>
              {data.tools.map((t: any) => (
                <tr key={t.id}>
                  <td><strong>{t.full_name}</strong><div className="muted">{t.description}</div></td>
                  <td><span className="badge info">{t.registry_scope}</span></td>
                  <td className="muted">{t.category}</td>
                  <td><span className={`badge ${t.trust_status === 'APPROVED' ? 'ok' : t.trust_status === 'UNTRUSTED' ? 'warn' : 'info'}`}>{t.trust_status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted">Users can search, browse categories, discover capabilities, and view documentation of global tools.</p>
      </div>
    );
  };

  const renderActivity = () => {
    return (
      <div>
        <h3>Tool Activity and History</h3>
        <p>Tool activity and history will appear here.</p>
      </div>
    );
  };

  const renderPermissions = () => {
    return (
      <div>
        <h3>Permissions and Authorization</h3>
        <p>Permission-based import policy: Direct Import = Permission Available; Missing = Ask User.</p>
        <p>User Approves = Import. User Rejects = Skip. Never silently import without authorization.</p>
      </div>
    );
  };

  const renderSettings = () => {
    return (
      <div>
        <h3>Account and Workspace Settings</h3>
        <p>Account and workspace settings will appear here.</p>
      </div>
    );
  };

  const renderChatbot = () => {
    return (
      <div>
        <h3>NEXUS TOOLX Built-in AI Chatbot</h3>
        <p className="muted">Informational Q&A assistant for MCP configuration and questions.</p>
        <div style={{ marginTop: 12, padding: 12, background: '#f0f4f8', borderRadius: 6 }}>
          <div className="row" style={{ marginBottom: 8 }}>
            <input
              className="input"
              placeholder="Ask about MCP, tools, configuration..."
              value={chatMessage}
              onChange={(e) => setChatMessage(e.target.value)}
              style={{ flex: 1, marginRight: 8 }}
            />
            <button className="btn" onClick={sendChat} disabled={isThinking}>
              {isThinking ? 'Sending...' : 'Send'}
            </button>
          </div>
          {isThinking && <div className="muted">Thinking...</div>}
          {chatHistory.length > 0 && (
            <div style={{ marginTop: 12, maxHeight: 200, overflow: 'auto' }}>
              {chatHistory.map((msg, i) => (
                <div key={i} style={{ padding: 4, borderRadius: 4, marginBottom: 4, background: msg.role === 'user' ? '#e3f2fd' : '#f9f9f9' }}>
                  <strong>{msg.role}:</strong> {msg.content}
                </div>
              ))}
            </div>
          )}
        </div>
        <p className="muted" style={{ marginTop: 8, fontSize: 12 }}>
          <strong>Responsibilities:</strong> Answer MCP-related questions, explain how MCP works, explain MCP servers and clients, explain tool concepts and schemas, help users configure MCP connections, guide users through supported AI client setup, explain authentication and endpoint configuration, help troubleshoot basic MCP connection issues, explain Global Tool documentation, provide step-by-step usage instructions.<br/>
          <strong>Prohibited:</strong> Test tools, execute imported tools, create tools, generate executable implementations, perform security scans, perform functional tests, perform benchmarks, import tools automatically, publish tools, operate the Global Registry, run autonomous platform workflows, invoke Admin AI Provider orchestration, modify platform infrastructure, manage AI Providers, perform administrative operations.
        </p>
        <p className="muted" style={{ marginTop: 4, fontSize: 12 }}>
          <strong>Credit Isolation:</strong> The User Chatbot must NEVER consume the Admin's configured AI Provider API credits. A separately provisioned local/included model is used. Admin-only AI Providers must never become accessible through User Chatbot requests.
        </p>
      </div>
    );
  };

  // Render based on current section
  const sections: any = {
    overview: renderOverview,
    import: renderImport,
    mcp: renderMCP,
    agents: renderAgents,
    library: renderLibrary,
    activity: renderActivity,
    permissions: renderPermissions,
    settings: renderSettings,
    chatbot: renderChatbot,
  };

  const render = sections[section];

  if (error) return <div className="alert alert-error">{error}</div>;
  if (!render) return <div className="card muted">Section not found</div>;
  return <div>{render()}</div>;
}