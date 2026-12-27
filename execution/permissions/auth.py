"""Argon2 password hashing, JWT issuance/verification, and API key management."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.errors import AuthenticationError, AuthorizationError, ConflictError, NotFoundError
from core.types import AutonomyLevel, Principal, UserRole, utc_now
from execution.permissions.audit import record_audit, record_security_event
from execution.permissions.rbac import default_scopes_for_role
from storage.models import Agent, ApiKey, Project, Tenant, User, UserSession

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise AuthenticationError("Password must be at least 8 characters.")
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def hash_api_key(raw_key: str) -> str:
    secret = get_settings().jwt_secret.encode("utf-8")
    return hmac.new(secret, raw_key.encode("utf-8"), hashlib.sha256).hexdigest()


def create_access_token(principal: Principal, *, expires_minutes: int | None = None) -> str:
    settings = get_settings()
    ttl = expires_minutes or settings.jwt_expire_minutes
    now = utc_now()
    payload: dict[str, Any] = {
        "sub": principal.actor_id,
        "actor_type": principal.actor_type,
        "tenant_id": principal.tenant_id,
        "role": principal.role.value,
        "email": principal.email,
        "project_id": principal.project_id,
        "scopes": principal.scopes,
        "autonomy_level": principal.autonomy_level.value,
        "sid": principal.session_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
        "iss": "nexus-toolx",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> Principal:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer="nexus-toolx",
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or expired authentication token.") from exc

    return Principal(
        actor_id=str(payload["sub"]),
        actor_type=str(payload.get("actor_type", "user")),
        tenant_id=str(payload["tenant_id"]),
        role=UserRole(payload.get("role", UserRole.MEMBER.value)),
        email=str(payload.get("email", "")),
        project_id=payload.get("project_id"),
        scopes=list(payload.get("scopes", [])),
        autonomy_level=AutonomyLevel(payload.get("autonomy_level", settings.default_autonomy_level)),
        session_id=payload.get("sid"),
    )


def ensure_default_tenant_and_bootstrap_admin(db: Session) -> Tenant:
    """Create the default tenant (and optional bootstrap admin only if env vars are supplied)."""
    settings = get_settings()
    tenant = db.scalar(select(Tenant).where(Tenant.slug == settings.bootstrap_tenant_slug))
    if tenant is None:
        tenant = Tenant(
            slug=settings.bootstrap_tenant_slug,
            name="Default Workspace",
            default_autonomy=settings.default_autonomy_level,
        )
        db.add(tenant)
        db.flush()

    project = db.scalar(select(Project).where(Project.tenant_id == tenant.id, Project.slug == "core"))
    if project is None:
        project = Project(
            tenant_id=tenant.id,
            slug="core",
            name="Core Intelligence Project",
            description="Default workspace project for NEXUS TOOLX capabilities.",
            autonomy_level=settings.default_autonomy_level,
        )
        db.add(project)
        db.flush()

    if settings.bootstrap_admin_email and settings.bootstrap_admin_password:
        existing = db.scalar(
            select(User).where(
                User.tenant_id == tenant.id,
                User.email == settings.bootstrap_admin_email.lower(),
            )
        )
        if existing is None:
            admin = User(
                tenant_id=tenant.id,
                email=settings.bootstrap_admin_email.lower(),
                display_name="Workspace Admin",
                password_hash=hash_password(settings.bootstrap_admin_password),
                role=UserRole.ADMIN.value,
            )
            db.add(admin)
            db.flush()
            record_audit(
                db,
                tenant_id=tenant.id,
                actor_id="system",
                actor_type="system",
                action="admin.bootstrap",
                resource_type="user",
                resource_id=admin.id,
            )
    return tenant


def register_user(
    db: Session,
    *,
    tenant_slug: str,
    email: str,
    display_name: str,
    password: str,
    role: UserRole = UserRole.MEMBER,
) -> tuple[User, Tenant]:
    norm_email = email.strip().lower()
    settings = get_settings()
    tenant = db.scalar(select(Tenant).where(Tenant.slug == tenant_slug.strip().lower()))
    if tenant is None:
        if settings.is_production and not settings.allow_tenant_self_signup:
            raise AuthorizationError("New tenant self-registration is disabled in this deployment.")
        tenant = Tenant(slug=tenant_slug.strip().lower(), name=f"{tenant_slug} Workspace")
        db.add(tenant)
        db.flush()

    existing = db.scalar(select(User).where(User.tenant_id == tenant.id, User.email == norm_email))
    if existing is not None:
        raise ConflictError(f"User '{norm_email}' already exists in tenant '{tenant.slug}'.")

    # First user in a brand-new tenant becomes admin if no admin exists yet.
    has_any_user = db.scalar(select(User.id).where(User.tenant_id == tenant.id).limit(1)) is not None
    if has_any_user and role in {UserRole.ADMIN, UserRole.OPERATOR}:
        # Public self-registration must never mint privileged roles in an existing tenant.
        raise AuthorizationError("Self-registration cannot assign admin or operator roles.")
    assigned_role = role if has_any_user else UserRole.ADMIN

    user = User(
        tenant_id=tenant.id,
        email=norm_email,
        display_name=display_name.strip() or norm_email.split("@")[0],
        password_hash=hash_password(password),
        role=assigned_role.value,
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        tenant_id=tenant.id,
        actor_id=user.id,
        action="user.register",
        resource_type="user",
        resource_id=user.id,
        details={"role": assigned_role.value},
    )
    return user, tenant


def authenticate_user(db: Session, *, tenant_slug: str, email: str, password: str) -> tuple[str, Principal]:
    tenant = db.scalar(select(Tenant).where(Tenant.slug == tenant_slug.strip().lower()))
    if tenant is None:
        raise AuthenticationError("Invalid tenant or credentials.")
    user = db.scalar(select(User).where(User.tenant_id == tenant.id, User.email == email.strip().lower()))
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        record_security_event(
            db,
            tenant_id=tenant.id,
            severity="medium",
            event_type="auth_failure",
            actor_id=email.strip().lower(),
            target="login",
            blocked=True,
            message="Failed login attempt.",
        )
        raise AuthenticationError("Invalid tenant or credentials.")

    role = UserRole(user.role)
    scopes = default_scopes_for_role(role)
    autonomy = AutonomyLevel(tenant.default_autonomy)
    session = UserSession(
        tenant_id=tenant.id,
        user_id=user.id,
        transport="http",
        autonomy_level=autonomy.value,
        scopes=scopes,
    )
    db.add(session)
    db.flush()
    principal = Principal(
        actor_id=user.id,
        actor_type="user",
        tenant_id=tenant.id,
        role=role,
        email=user.email,
        scopes=scopes,
        autonomy_level=autonomy,
        session_id=session.id,
    )
    token = create_access_token(principal)
    record_audit(
        db,
        tenant_id=tenant.id,
        actor_id=user.id,
        action="user.login",
        resource_type="session",
        resource_id=session.id,
    )
    return token, principal


def create_api_key(
    db: Session,
    *,
    principal: Principal,
    name: str,
    scopes: list[str] | None = None,
    agent_id: str | None = None,
    expires_days: int | None = None,
) -> tuple[str, ApiKey]:
    raw_key = f"nx_{secrets.token_urlsafe(32)}"
    prefix = raw_key[:12]
    granted_scopes = scopes if scopes is not None else list(principal.scopes)
    # Prevent privilege escalation: non-admins cannot mint scopes they don't possess.
    if principal.role != UserRole.ADMIN:
        for sc in granted_scopes:
            if not principal.has_scope(sc):
                raise AuthenticationError(f"Cannot grant scope '{sc}' not held by caller.")

    expires_at = utc_now() + timedelta(days=expires_days) if expires_days else None
    record = ApiKey(
        tenant_id=principal.tenant_id,
        user_id=principal.actor_id if principal.actor_type == "user" else None,
        agent_id=agent_id,
        name=name,
        key_prefix=prefix,
        key_hash=hash_api_key(raw_key),
        scopes=granted_scopes,
        expires_at=expires_at,
    )
    db.add(record)
    db.flush()
    record_audit(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.actor_id,
        action="api_key.create",
        resource_type="api_key",
        resource_id=record.id,
        details={"prefix": prefix, "agent_id": agent_id, "scopes": granted_scopes},
    )
    return raw_key, record


def authenticate_api_key(db: Session, raw_key: str) -> Principal:
    digest = hash_api_key(raw_key)
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == digest))
    if key is None or key.is_revoked:
        raise AuthenticationError("Invalid or revoked API key.")
    if key.expires_at is not None:
        expires_at = key.expires_at
        if expires_at.tzinfo is None:
            # SQLite returns naive datetimes; stored values are UTC.
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at < utc_now():
            raise AuthenticationError("API key has expired.")
    key.last_used_at = utc_now()

    actor_type = "agent" if key.agent_id else "user"
    actor_id = key.agent_id or key.user_id or key.id
    role = UserRole.MEMBER
    autonomy = AutonomyLevel.L2
    project_id = None
    if key.agent_id:
        agent = db.get(Agent, key.agent_id)
        if agent is not None:
            agent.last_seen_at = utc_now()
            autonomy = AutonomyLevel(agent.autonomy_level)
            project_id = agent.project_id
    elif key.user_id:
        user = db.get(User, key.user_id)
        if user is not None:
            role = UserRole(user.role)

    return Principal(
        actor_id=actor_id,
        actor_type=actor_type,
        tenant_id=key.tenant_id,
        role=role,
        project_id=project_id,
        scopes=list(key.scopes),
        autonomy_level=autonomy,
    )


def revoke_api_key(db: Session, *, principal: Principal, key_id: str) -> ApiKey:
    """Revoke an API key. Admins may revoke any key in their tenant; others only their own."""
    key = db.get(ApiKey, key_id)
    if key is None:
        raise NotFoundError(f"API key '{key_id}' not found.")
    if key.tenant_id != principal.tenant_id:
        raise AuthorizationError("Cross-tenant access denied.")
    if principal.role != UserRole.ADMIN and key.user_id != principal.actor_id and key.agent_id != principal.actor_id:
        raise AuthorizationError("You can revoke only your own API keys.")
    if not key.is_revoked:
        key.is_revoked = True
        record_audit(
            db,
            tenant_id=principal.tenant_id,
            actor_id=principal.actor_id,
            action="api_key.revoke",
            resource_type="api_key",
            resource_id=key.id,
            details={"prefix": key.key_prefix},
        )
        db.flush()
    return key
