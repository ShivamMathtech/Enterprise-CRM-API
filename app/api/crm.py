from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, or_, func
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas.common import *
from app.models.entities import *
from app.core.deps import organization_context, require_org_roles, OrgContext
from app.services import audit, get_org_entity, ensure_user_member, convert_lead

router = APIRouter(tags=["CRM Core"])
READ_ROLES = tuple(OrgRole)
WRITE_ROLES = (OrgRole.org_admin, OrgRole.sales_manager, OrgRole.sales_rep)


def _check_owner(ctx: OrgContext, owner_id: str | None):
    if ctx.role == OrgRole.sales_rep and owner_id not in (None, ctx.user.id):
        raise HTTPException(403, "Sales representatives can only modify records they own")


@router.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(data: AccountCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*WRITE_ROLES))):
    owner_id = data.owner_id or ctx.user.id
    ensure_user_member(db, ctx.organization.id, owner_id)
    if data.parent_account_id:
        get_org_entity(db, Account, data.parent_account_id, ctx.organization.id)
    if db.scalar(select(Account).where(Account.organization_id == ctx.organization.id, Account.name == data.name)):
        raise HTTPException(409, "Account name already exists")
    account = Account(organization_id=ctx.organization.id, **data.model_dump(exclude={"owner_id"}), owner_id=owner_id)
    db.add(account)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "account", account.id)
    db.commit()
    db.refresh(account)
    return account


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(
    q: str | None = None,
    industry: str | None = None,
    owner_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(*READ_ROLES)),
):
    stmt = select(Account).where(Account.organization_id == ctx.organization.id)
    if q:
        term = f"%{q}%"
        stmt = stmt.where(or_(Account.name.ilike(term), Account.email.ilike(term), Account.phone.ilike(term)))
    if industry:
        stmt = stmt.where(Account.industry == industry)
    if owner_id:
        stmt = stmt.where(Account.owner_id == owner_id)
    return db.scalars(stmt.order_by(Account.updated_at.desc()).limit(limit)).all()


@router.get("/accounts/{account_id}", response_model=AccountOut)
def get_account(account_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    return get_org_entity(db, Account, account_id, ctx.organization.id)


@router.patch("/accounts/{account_id}", response_model=AccountOut)
def update_account(account_id: str, data: AccountUpdate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*WRITE_ROLES))):
    account = get_org_entity(db, Account, account_id, ctx.organization.id)
    _check_owner(ctx, account.owner_id)
    values = data.model_dump(exclude_unset=True)
    if "owner_id" in values and values["owner_id"]:
        ensure_user_member(db, ctx.organization.id, values["owner_id"])
    if "parent_account_id" in values and values["parent_account_id"]:
        if values["parent_account_id"] == account.id:
            raise HTTPException(422, "Account cannot be its own parent")
        get_org_entity(db, Account, values["parent_account_id"], ctx.organization.id)
    for key, value in values.items():
        setattr(account, key, value)
    audit(db, ctx.organization.id, ctx.user.id, "update", "account", account.id, values)
    db.commit()
    db.refresh(account)
    return account


@router.delete("/accounts/{account_id}", response_model=Message)
def delete_account(account_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.sales_manager))):
    account = get_org_entity(db, Account, account_id, ctx.organization.id)
    if db.scalar(select(func.count(Contact.id)).where(Contact.account_id == account.id)):
        raise HTTPException(409, "Move or delete linked contacts before deleting this account")
    if db.scalar(select(func.count(Opportunity.id)).where(Opportunity.account_id == account.id)):
        raise HTTPException(409, "Account has linked opportunities")
    db.delete(account)
    audit(db, ctx.organization.id, ctx.user.id, "delete", "account", account.id)
    db.commit()
    return Message(message="Account deleted")


@router.post("/contacts", response_model=ContactOut, status_code=201)
def create_contact(data: ContactCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*WRITE_ROLES))):
    if data.account_id:
        get_org_entity(db, Account, data.account_id, ctx.organization.id)
    owner_id = data.owner_id or ctx.user.id
    ensure_user_member(db, ctx.organization.id, owner_id)
    email = data.email.lower() if data.email else None
    if email and db.scalar(select(Contact).where(Contact.organization_id == ctx.organization.id, Contact.email == email)):
        raise HTTPException(409, "Contact email already exists")
    contact = Contact(organization_id=ctx.organization.id, **data.model_dump(exclude={"email", "owner_id"}), email=email, owner_id=owner_id)
    db.add(contact)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "contact", contact.id)
    db.commit()
    db.refresh(contact)
    return contact


@router.get("/contacts", response_model=list[ContactOut])
def list_contacts(
    q: str | None = None,
    account_id: str | None = None,
    owner_id: str | None = None,
    source: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(*READ_ROLES)),
):
    stmt = select(Contact).where(Contact.organization_id == ctx.organization.id)
    if q:
        term = f"%{q}%"
        stmt = stmt.where(or_(Contact.first_name.ilike(term), Contact.last_name.ilike(term), Contact.email.ilike(term), Contact.phone.ilike(term)))
    if account_id:
        stmt = stmt.where(Contact.account_id == account_id)
    if owner_id:
        stmt = stmt.where(Contact.owner_id == owner_id)
    if source:
        stmt = stmt.where(Contact.source == source)
    return db.scalars(stmt.order_by(Contact.updated_at.desc()).limit(limit)).all()


@router.get("/contacts/{contact_id}", response_model=ContactOut)
def get_contact(contact_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    return get_org_entity(db, Contact, contact_id, ctx.organization.id)


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
def update_contact(contact_id: str, data: ContactUpdate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*WRITE_ROLES))):
    contact = get_org_entity(db, Contact, contact_id, ctx.organization.id)
    _check_owner(ctx, contact.owner_id)
    values = data.model_dump(exclude_unset=True)
    if values.get("account_id"):
        get_org_entity(db, Account, values["account_id"], ctx.organization.id)
    if values.get("owner_id"):
        ensure_user_member(db, ctx.organization.id, values["owner_id"])
    if values.get("email"):
        values["email"] = str(values["email"]).lower()
        duplicate = db.scalar(select(Contact).where(Contact.organization_id == ctx.organization.id, Contact.email == values["email"], Contact.id != contact.id))
        if duplicate:
            raise HTTPException(409, "Contact email already exists")
    for key, value in values.items():
        setattr(contact, key, value)
    audit(db, ctx.organization.id, ctx.user.id, "update", "contact", contact.id, values)
    db.commit()
    db.refresh(contact)
    return contact


@router.delete("/contacts/{contact_id}", response_model=Message)
def delete_contact(contact_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.sales_manager))):
    contact = get_org_entity(db, Contact, contact_id, ctx.organization.id)
    db.delete(contact)
    audit(db, ctx.organization.id, ctx.user.id, "delete", "contact", contact.id)
    db.commit()
    return Message(message="Contact deleted")


@router.post("/leads", response_model=LeadOut, status_code=201)
def create_lead(data: LeadCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*WRITE_ROLES, OrgRole.marketing_manager))):
    try:
        status = LeadStatus(data.status)
    except ValueError:
        raise HTTPException(422, "Invalid lead status")
    owner_id = data.owner_id or ctx.user.id
    ensure_user_member(db, ctx.organization.id, owner_id)
    lead = Lead(organization_id=ctx.organization.id, **data.model_dump(exclude={"status", "owner_id"}), status=status, owner_id=owner_id)
    db.add(lead)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "lead", lead.id)
    db.commit()
    db.refresh(lead)
    return lead


@router.get("/leads", response_model=list[LeadOut])
def list_leads(
    q: str | None = None,
    status: str | None = None,
    owner_id: str | None = None,
    source: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(*READ_ROLES)),
):
    stmt = select(Lead).where(Lead.organization_id == ctx.organization.id)
    if q:
        term = f"%{q}%"
        stmt = stmt.where(or_(Lead.first_name.ilike(term), Lead.last_name.ilike(term), Lead.company.ilike(term), Lead.email.ilike(term)))
    if status:
        try:
            stmt = stmt.where(Lead.status == LeadStatus(status))
        except ValueError:
            raise HTTPException(422, "Invalid lead status")
    if owner_id:
        stmt = stmt.where(Lead.owner_id == owner_id)
    if source:
        stmt = stmt.where(Lead.source == source)
    return db.scalars(stmt.order_by(Lead.updated_at.desc()).limit(limit)).all()


@router.get("/leads/{lead_id}", response_model=LeadOut)
def get_lead(lead_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    return get_org_entity(db, Lead, lead_id, ctx.organization.id)


@router.patch("/leads/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: str, data: LeadUpdate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*WRITE_ROLES, OrgRole.marketing_manager))):
    lead = get_org_entity(db, Lead, lead_id, ctx.organization.id)
    _check_owner(ctx, lead.owner_id)
    if lead.status == LeadStatus.converted:
        raise HTTPException(409, "Converted leads cannot be edited")
    values = data.model_dump(exclude_unset=True)
    if values.get("status"):
        try:
            values["status"] = LeadStatus(values["status"])
        except ValueError:
            raise HTTPException(422, "Invalid lead status")
    if values.get("owner_id"):
        ensure_user_member(db, ctx.organization.id, values["owner_id"])
    for key, value in values.items():
        setattr(lead, key, value)
    audit(db, ctx.organization.id, ctx.user.id, "update", "lead", lead.id, data.model_dump(exclude_unset=True))
    db.commit()
    db.refresh(lead)
    return lead


@router.post("/leads/{lead_id}/convert", response_model=dict)
def convert_lead_endpoint(lead_id: str, data: LeadConvertIn, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*WRITE_ROLES))):
    lead = get_org_entity(db, Lead, lead_id, ctx.organization.id)
    _check_owner(ctx, lead.owner_id)
    account, contact, opportunity = convert_lead(db, lead, data, ctx.user.id)
    audit(db, ctx.organization.id, ctx.user.id, "convert", "lead", lead.id, {"account_id": account.id if account else None, "contact_id": contact.id, "opportunity_id": opportunity.id if opportunity else None})
    db.commit()
    return {"lead_id": lead.id, "account_id": account.id if account else None, "contact_id": contact.id, "opportunity_id": opportunity.id if opportunity else None}


@router.delete("/leads/{lead_id}", response_model=Message)
def delete_lead(lead_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.sales_manager))):
    lead = get_org_entity(db, Lead, lead_id, ctx.organization.id)
    if lead.status == LeadStatus.converted:
        raise HTTPException(409, "Converted leads are retained for auditability")
    db.delete(lead)
    audit(db, ctx.organization.id, ctx.user.id, "delete", "lead", lead.id)
    db.commit()
    return Message(message="Lead deleted")
