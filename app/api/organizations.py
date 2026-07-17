from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas.common import *
from app.models.entities import *
from app.core.security import hash_password
from app.core.deps import current_user, organization_context, require_org_roles, OrgContext
from app.services import audit, create_default_pipeline, ensure_user_member

router = APIRouter(prefix="/organizations", tags=["Organizations & Teams"])


@router.post("", response_model=OrganizationOut, status_code=201)
def create_organization(data: OrganizationCreate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if db.scalar(select(Organization).where(Organization.slug == data.slug)):
        raise HTTPException(409, "Organization slug already exists")
    org = Organization(**data.model_dump())
    db.add(org)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role=OrgRole.org_admin, invited_by=user.id))
    create_default_pipeline(db, org.id)
    audit(db, org.id, user.id, "create", "organization", org.id)
    db.commit()
    db.refresh(org)
    return org


@router.get("", response_model=list[OrganizationOut])
def list_organizations(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.platform_role == PlatformRole.super_admin:
        return db.scalars(select(Organization).order_by(Organization.created_at.desc())).all()
    return db.scalars(
        select(Organization)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id, Membership.is_active.is_(True))
        .order_by(Organization.name)
    ).all()


@router.get("/{organization_id}", response_model=OrganizationOut)
def get_organization(organization_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    org = db.get(Organization, organization_id)
    if not org:
        raise HTTPException(404, "Organization not found")
    if user.platform_role != PlatformRole.super_admin:
        membership = db.scalar(select(Membership).where(Membership.organization_id == organization_id, Membership.user_id == user.id, Membership.is_active.is_(True)))
        if not membership:
            raise HTTPException(403, "Organization access denied")
    return org


@router.patch("/{organization_id}", response_model=OrganizationOut)
def update_organization(
    organization_id: str,
    data: OrganizationUpdate,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin)),
):
    if ctx.organization.id != organization_id:
        raise HTTPException(400, "Header organization must match path organization")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(ctx.organization, key, value)
    audit(db, organization_id, ctx.user.id, "update", "organization", organization_id, data.model_dump(exclude_unset=True))
    db.commit()
    db.refresh(ctx.organization)
    return ctx.organization


@router.post("/{organization_id}/members", response_model=MembershipOut, status_code=201)
def add_member(
    organization_id: str,
    data: MemberCreate,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin)),
):
    if ctx.organization.id != organization_id:
        raise HTTPException(400, "Header organization must match path organization")
    try:
        role = OrgRole(data.role)
    except ValueError:
        raise HTTPException(422, "Invalid organization role")
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if not user:
        if not data.password or not data.full_name:
            raise HTTPException(422, "full_name and password are required for a new user")
        user = User(email=data.email.lower(), full_name=data.full_name, password_hash=hash_password(data.password))
        db.add(user)
        db.flush()
    existing = db.scalar(select(Membership).where(Membership.organization_id == organization_id, Membership.user_id == user.id))
    if existing:
        raise HTTPException(409, "User is already a member")
    membership = Membership(organization_id=organization_id, user_id=user.id, role=role, invited_by=ctx.user.id)
    db.add(membership)
    audit(db, organization_id, ctx.user.id, "add_member", "membership", membership.id, {"user_id": user.id, "role": role.value})
    db.commit()
    db.refresh(membership)
    return membership


@router.get("/{organization_id}/members", response_model=list[MembershipOut])
def list_members(
    organization_id: str,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(organization_context),
):
    if ctx.organization.id != organization_id:
        raise HTTPException(400, "Header organization must match path organization")
    return db.scalars(select(Membership).where(Membership.organization_id == organization_id).order_by(Membership.created_at)).all()


@router.patch("/{organization_id}/members/{user_id}", response_model=MembershipOut)
def update_member(
    organization_id: str,
    user_id: str,
    data: MemberRoleUpdate,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin)),
):
    if ctx.organization.id != organization_id:
        raise HTTPException(400, "Header organization must match path organization")
    membership = db.scalar(select(Membership).where(Membership.organization_id == organization_id, Membership.user_id == user_id))
    if not membership:
        raise HTTPException(404, "Membership not found")
    try:
        membership.role = OrgRole(data.role)
    except ValueError:
        raise HTTPException(422, "Invalid organization role")
    if data.is_active is not None:
        membership.is_active = data.is_active
    audit(db, organization_id, ctx.user.id, "update_member", "membership", membership.id, data.model_dump(exclude_unset=True))
    db.commit()
    db.refresh(membership)
    return membership


@router.delete("/{organization_id}/members/{user_id}", response_model=Message)
def remove_member(
    organization_id: str,
    user_id: str,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin)),
):
    if ctx.organization.id != organization_id:
        raise HTTPException(400, "Header organization must match path organization")
    if user_id == ctx.user.id:
        raise HTTPException(409, "Organization administrators cannot remove themselves")
    membership = db.scalar(select(Membership).where(Membership.organization_id == organization_id, Membership.user_id == user_id))
    if not membership:
        raise HTTPException(404, "Membership not found")
    db.delete(membership)
    audit(db, organization_id, ctx.user.id, "remove_member", "membership", membership.id, {"user_id": user_id})
    db.commit()
    return Message(message="Member removed")


@router.post("/{organization_id}/teams", response_model=TeamOut, status_code=201)
def create_team(
    organization_id: str,
    data: TeamCreate,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.sales_manager)),
):
    if ctx.organization.id != organization_id:
        raise HTTPException(400, "Header organization must match path organization")
    if data.manager_id:
        ensure_user_member(db, organization_id, data.manager_id)
    if db.scalar(select(Team).where(Team.organization_id == organization_id, Team.name == data.name)):
        raise HTTPException(409, "Team name already exists")
    team = Team(organization_id=organization_id, **data.model_dump())
    db.add(team)
    db.flush()
    audit(db, organization_id, ctx.user.id, "create", "team", team.id)
    db.commit()
    db.refresh(team)
    return team


@router.get("/{organization_id}/teams", response_model=list[TeamOut])
def list_teams(
    organization_id: str,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(organization_context),
):
    if ctx.organization.id != organization_id:
        raise HTTPException(400, "Header organization must match path organization")
    return db.scalars(select(Team).where(Team.organization_id == organization_id).order_by(Team.name)).all()


@router.post("/{organization_id}/teams/{team_id}/members", response_model=Message)
def add_team_member(
    organization_id: str,
    team_id: str,
    data: TeamMemberIn,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.sales_manager)),
):
    if ctx.organization.id != organization_id:
        raise HTTPException(400, "Header organization must match path organization")
    team = db.get(Team, team_id)
    if not team or team.organization_id != organization_id:
        raise HTTPException(404, "Team not found")
    ensure_user_member(db, organization_id, data.user_id)
    if db.scalar(select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == data.user_id)):
        raise HTTPException(409, "User is already in the team")
    db.add(TeamMember(team_id=team_id, user_id=data.user_id))
    audit(db, organization_id, ctx.user.id, "add_team_member", "team", team_id, {"user_id": data.user_id})
    db.commit()
    return Message(message="Team member added")
