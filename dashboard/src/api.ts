const TOKEN_KEY = 'nexus_toolx_token';

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export async function apiRequest<T = any>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const resp = await fetch(`/api/v1${path}`, {
    ...options,
    headers,
  });
  const text = await resp.text();
  const data = text ? JSON.parse(text) : null;
  if (!resp.ok) {
    const msg = data?.message || data?.detail || `Request failed (${resp.status})`;
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
  }
  return data as T;
}

export const TOOL_CATEGORIES = [
  'ai_and_ml',
  'llm_operations',
  'agent_development',
  'software_engineering',
  'github_and_git',
  'web_development',
  'databases',
  'cloud_infrastructure',
  'devops',
  'defensive_cybersecurity',
  'authorized_reverse_engineering',
  'api_integrations',
  'data_science',
  'mathematics',
  'scientific_research',
  'file_processing',
  'image_processing',
  'audio_and_speech',
  'video_processing',
  'business_automation',
  'productivity',
  'iot_and_hardware',
  'robotics',
  'testing_and_qa',
  'custom_ai_tools',
] as const;

export const MEMORY_CATEGORIES = [
  'working',
  'episodic',
  'semantic',
  'procedural',
  'project',
  'agent',
  'tool',
  'research',
] as const;
