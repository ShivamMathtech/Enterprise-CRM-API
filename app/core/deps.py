from dataclasses import dataclass
from datetime import datetime, timezone
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.core.security import decode_token
from app.models.entities import User, Membership, PlatformRole, OrgRole, Organization

bearer = HTTPBearer(auto_error=False)


def current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials:
        raise HTTPException(401, "Authentication required")
    try:
        payload = decode_token(credentials.credentials)
        if payload.get("type") != "access":
            raise ValueError
    except Exception:
        raise HTTPException(401, "Invalid or expired token")
    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(401, "Inactive account")
    if user.locked_until and user.locked_until > datetime.now(timezone.utc):
        raise HTTPException(423, "Account locked")
    return user


def require_platform_admin(user: User = Depends(current_user)) -> User:
    if user.platform_role != PlatformRole.super_admin:
        raise HTTPException(403, "Platform administrator permission required")
    return user


@dataclass
class OrgContext:
    organization: Organization
    user: User
    membership: Membership | None

    @property
    def role(self) -> OrgRole:
        if self.user.platform_role == PlatformRole.super_admin:
            return OrgRole.org_admin
        assert self.membership is not None
        return self.membership.role


def organization_context(
    x_organization_id: str | None = Header(default=None, alias="X-Organization-ID"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> OrgContext:
    if not x_organization_id:
        raise HTTPException(400, "X-Organization-ID header is required")
    org = db.get(Organization, x_organization_id)
    if not org or not org.is_active:
        raise HTTPException(404, "Organization not found")
    if user.platform_role == PlatformRole.super_admin:
        return OrgContext(org, user, None)
    membership = db.scalar(
        select(Membership).where(
            Membership.organization_id == org.id,
            Membership.user_id == user.id,
            Membership.is_active.is_(True),
        )
    )
    if not membership:
        raise HTTPException(403, "You are not an active member of this organization")
    return OrgContext(org, user, membership)


def require_org_roles(*roles: OrgRole):
    def dep(ctx: OrgContext = Depends(organization_context)) -> OrgContext:
        if ctx.role not in roles:
            raise HTTPException(403, "Insufficient organization permission")
        return ctx
    return dep
