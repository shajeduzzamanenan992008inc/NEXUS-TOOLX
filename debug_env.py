import os

# Delete all env vars first
for k in list(os.environ.keys()):
    del os.environ[k]

# Set minimal env
os.environ['DATABASE_URL'] = 'sqlite:///./data/test_m33_http.db'
os.environ['JWT_SECRET'] = 'test-secret-key-at-least-32-chars-long-nexus!'
os.environ['ENCRYPTION_KEY'] = 'test-encryption-key-for-fernet-isolation-1234'
os.environ['MCP_HTTP_REQUIRE_AUTH'] = 'true'
os.environ['APP_ENV'] = 'development'
os.environ['SANDBOX_WORK_DIR'] = './data/sandbox'
os.environ['OPENAI_API_KEY'] = ''
os.environ['ANTHROPIC_API_KEY'] = ''
os.environ['GEMINI_API_KEY'] = ''

# Explicitly set redis_url to empty to avoid default
os.environ['REDIS_URL'] = ''

import importlib
import core.config
importlib.reload(core.config)
s = core.config.get_settings()
print('redis_url:', repr(s.redis_url))
print('is_production:', s.is_production)
print('mcp_rate_limit_enabled:', s.mcp_rate_limit_enabled)
print('fallback_mode:', s.mcp_rate_limit_policy_file if hasattr(s, 'mcp_rate_limit_policy_file') else 'N/A')
