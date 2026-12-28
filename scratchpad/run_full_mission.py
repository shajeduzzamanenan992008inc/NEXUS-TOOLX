import os, json
from pathlib import Path
db_path='D:/FTP/NEXUS-TOOLX/scratchpad/mission29.db'
os.environ.update(DATABASE_URL=f'sqlite:///{db_path}',JWT_SECRET='test-secret-key-at-least-32-chars-long-nexus!',ENCRYPTION_KEY='test-encryption-key-for-fernet-isolation-1234',OPENAI_API_KEY='',ANTHROPIC_API_KEY='',GEMINI_API_KEY='')
from core.config import reset_settings_cache
from storage.database import dispose_db, init_db, session_scope
reset_settings_cache(); dispose_db(); init_db()
from execution.permissions.auth import ensure_default_tenant_and_bootstrap_admin, register_user
from registry.metadata.re_tools import seed_re_tools
from engines.reverse_engineering.catalog import provider_inventory
from engines.autonomous.providers import ProviderCoordinator
max_tasks=int(os.environ.get('MAX_TASKS','50'))
with session_scope() as db:
    tenant=ensure_default_tenant_and_bootstrap_admin(db)
    from models.capability_profiles.defaults import seed_default_providers
    seed_default_providers(db,tenant.id)
    user,_=register_user(db,tenant_slug=tenant.slug,email='admin@example.com',display_name='admin',password='StrongPass123!',role=__import__('core.types',fromlist=['UserRole']).UserRole.ADMIN)
    seed_re_tools(db,tenant.id)
    from core.types import Principal, UserRole, AutonomyLevel
    principal=Principal(actor_id=user.id,actor_type='user',tenant_id=tenant.id,role=UserRole.ADMIN,scopes=['*'],autonomy_level=AutonomyLevel.L4,email=user.email)
    from engines.autonomous.missions import autonomous_mission_service
    from storage.models import AutonomousMission
    mission=db.query(AutonomousMission).filter(AutonomousMission.mission_type=='rea_temporary_recovery').order_by(AutonomousMission.created_at.desc()).first()
    if mission is None:
        mission=autonomous_mission_service.create_mission(db,principal=principal,mission_type='rea_temporary_recovery',objective='Process 296 REA temporary tools')
        db.commit()
    mission_id=mission.id
    print('mission',mission_id,'total',mission.total_tasks,'before',mission.completed_tasks,flush=True)
    mission=autonomous_mission_service.run_mission(db,principal=principal,mission_id=mission_id,resume=True,max_tasks=max_tasks)
    print('status',mission.status,'completed',mission.completed_tasks,'failed',mission.failed_tasks,'blocked',mission.blocked_tasks,flush=True)
    from collections import Counter
    tasks=autonomous_mission_service.list_tasks(db,principal=principal,mission_id=mission_id,limit=10000)
    print('classifications',dict(Counter(t['classification'] for t in tasks)),flush=True)
    from storage.models import AgentDelegation
    print('delegations',db.query(AgentDelegation).filter(AgentDelegation.tenant_id==tenant.id).count(),flush=True)
    print('tasks_total',len(tasks),flush=True)
    out={'mission_id':mission_id,'mission_status':mission.status,'completed':mission.completed_tasks,'failed':mission.failed_tasks,'blocked':mission.blocked_tasks,'classifications':dict(Counter(t['classification'] for t in tasks)),'delegations':db.query(AgentDelegation).filter(AgentDelegation.tenant_id==tenant.id).count(),'provider_inventory':provider_inventory(),'model_providers':ProviderCoordinator().inventory(db,tenant_id=tenant.id)}
    Path('D:/FTP/NEXUS-TOOLX/scratchpad/mission29_summary.json').write_text(json.dumps(out,indent=2,default=str))
dispose_db()
