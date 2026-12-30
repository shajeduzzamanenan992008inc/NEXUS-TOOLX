import asyncio
from integrations.mcp_server import NexusTokenVerifier
from core.config import get_settings
from storage.database import init_db, session_scope
from storage.models import Tenant, User, Agent, ApiKey
from execution.permissions.auth import create_api_key, authenticate_api_key, register_user
from execution.permissions.rbac import validate_agent_identity
from core.types import Principal, UserRole, AutonomyLevel
import json
import os
import traceback

# Initialize with test database
tmp_dir = os.path.join(os.getcwd(), 'test_tmp_mcp12')
os.makedirs(tmp_dir, exist_ok=True)

db_path = os.path.join(tmp_dir, 'test12.db')
os.environ['DATABASE_URL'] = f'sqlite:///{db_path}'
os.environ['JWT_SECRET'] = 'test-secret-key-at-least-32-chars-long-nexus!'
os.environ['ENCRYPTION_KEY'] = 'test-encryption-key-for-fernet-isolation-1234'
os.environ['MCP_HTTP_REQUIRE_AUTH'] = 'true'
os.environ['APP_ENV'] = 'development'

import importlib
import core.config
importlib.reload(core.config)
settings = core.config.get_settings()

init_db()

with session_scope() as db:
    # Register user A (tenant A)
    user_a, tenant_a = register_user(
        db,
        tenant_slug='m33-mcp-a',
        email='admin@m33-mcp-a.example',
        display_name='admin@m33-mcp-a.example',
        password='StrongPass123!',
        role=UserRole.ADMIN,
    )

    from core.types import UserRole
    from execution.permissions.rbac import default_scopes_for_role

    principal_a = Principal(
        actor_id=user_a.id,
        actor_type='user',
        tenant_id=tenant_a.id,
        role=UserRole.ADMIN,
        email=user_a.email,
        scopes=default_scopes_for_role(UserRole.ADMIN),
        autonomy_level=AutonomyLevel.L3,
    )

    # Create agent - this is the key part!
    agent_a = Agent(
        tenant_id=tenant_a.id,
        name='m33-mcp-agent-a',
        agent_type='custom',
        platform='mcp',
        role_summary='Mission 3.3 MCP tenant A test agent',
        autonomy_level='L3',
        scopes=default_scopes_for_role(UserRole.ADMIN),
        status='active',  # Note: status is set to 'active'
    )
    db.add(agent_a)
    db.flush()

    # Now create API key with agent_id
    valid_a, _ = create_api_key(
        db,
        principal=principal_a,
        name='m33-valid-a',
        agent_id=agent_a.id,  # Pass the agent ID
        scopes=['*'],
    )

    print(f'Valid A token: {valid_a}')

    # Now test authenticate_api_key directly
    principal = authenticate_api_key(db, valid_a)
    print(f'Principal from authenticate_api_key: actor_id={principal.actor_id}, actor_type={principal.actor_type}, tenant_id={principal.tenant_id}')
    print(f'Principal role: {principal.role}')
    print(f'Principal scopes: {principal.scopes}')
    print(f'Principal autonomy_level: {principal.autonomy_level}')
    
    # Now test _agent_identity_check
    try:
        validate_agent_identity(db, agent_a, principal)
        print('_agent_identity_check: PASSED')
    except Exception as e:
        print(f'_agent_identity_check FAILED: {type(e).__name__}: {e}')
        traceback.print_exc()

    # Now test _validate_active_principal (from mcp_server)
    from integrations.mcp_server import _validate_active_principal
    try:
        _validate_active_principal(db, principal)
        print('_validate_active_principal: PASSED')
    except Exception as e:
        print(f'_validate_active_principal FAILED: {type(e).__name__}: {e}')
        traceback.print_exc()
