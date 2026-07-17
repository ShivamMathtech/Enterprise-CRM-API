from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas.common import *
from app.models.entities import User, RefreshToken, PlatformRole, Organization, Membership, OrgRole
from app.core.security import *
from app.core.deps import current_user, require_platform_admin
from app.services import audit, create_default_pipeline

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _issue_tokens(db: Session, user: User):
    access = create_access_token(user.id, user.platform_role.value)
    refresh, payload = create_refresh_token(user.id)
    expires_at = payload["exp"] if isinstance(payload["exp"], datetime) else datetime.fromtimestamp(payload["exp"], timezone.utc)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=token_hash(refresh),
            family_id=payload["family"],
            expires_at=expires_at,
        )
    )
    return TokenOut(access_token=access, refresh_token=refresh)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = data.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Email already exists")
    if db.scalar(select(Organization).where(Organization.slug == data.organization_slug)):
        raise HTTPException(409, "Organization slug already exists")
    user = User(email=email, full_name=data.full_name, password_hash=hash_password(data.password))
    org = Organization(name=data.organization_name, slug=data.organization_slug, industry=data.industry)
    db.add_all([user, org])
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role=OrgRole.org_admin, invited_by=user.id))
    create_default_pipeline(db, org.id)
    result = _issue_tokens(db, user)
    audit(db, org.id, user.id, "register", "organization", org.id)
    db.commit()
    return result


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    now = datetime.now(timezone.utc)
    if not user or not verify_password(data.password, user.password_hash):
        if user:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= 5:
                user.locked_until = now + timedelta(minutes=15)
            db.commit()
        raise HTTPException(401, "Invalid credentials")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")
    user.failed_login_attempts = 0
    user.locked_until = None
    result = _issue_tokens(db, user)
    audit(db, None, user.id, "login", "user", user.id)
    db.commit()
    return result


@router.post("/refresh", response_model=TokenOut)
def refresh(data: RefreshIn, db: Session = Depends(get_db)):
    try:
        payload = decode_token(data.refresh_token)
        if payload.get("type") != "refresh":
            raise ValueError
    except Exception:
        raise HTTPException(401, "Invalid refresh token")
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash(data.refresh_token)))
    if not row or row.revoked_at:
        family = payload.get("family")
        if family:
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == family, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=datetime.now(timezone.utc))
            )
            db.commit()
        raise HTTPException(401, "Refresh token reuse detected")
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Inactive account")
    new_refresh, new_payload = create_refresh_token(user.id, row.family_id)
    row.revoked_at = datetime.now(timezone.utc)
    row.replaced_by_hash = token_hash(new_refresh)
    expires_at = new_payload["exp"] if isinstance(new_payload["exp"], datetime) else datetime.fromtimestamp(new_payload["exp"], timezone.utc)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=token_hash(new_refresh),
            family_id=row.family_id,
            expires_at=expires_at,
        )
    )
    db.commit()
    return TokenOut(access_token=create_access_token(user.id, user.platform_role.value), refresh_token=new_refresh)


@router.post("/logout", response_model=Message)
def logout(data: RefreshIn, db: Session = Depends(get_db)):
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash(data.refresh_token)))
    if row and not row.revoked_at:
        row.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return Message(message="Logged out")


@router.post("/logout-all", response_model=Message)
def logout_all(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    db.commit()
    return Message(message="All sessions revoked")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    data: UserCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_platform_admin),
):
    if db.scalar(select(User).where(User.email == data.email.lower())):
        raise HTTPException(409, "Email already exists")
    try:
        role = PlatformRole(data.platform_role)
    except ValueError:
        raise HTTPException(422, "Invalid platform role")
    user = User(
        email=data.email.lower(),
        full_name=data.full_name,
        password_hash=hash_password(data.password),
        platform_role=role,
    )
    db.add(user)
    db.flush()
    audit(db, None, admin.id, "create_user", "user", user.id, {"platform_role": role.value})
    db.commit()
    db.refresh(user)
    return user


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), admin: User = Depends(require_platform_admin)):
    return db.scalars(select(User).order_by(User.created_at.desc())).all()
