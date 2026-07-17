from __future__ import annotations
import secrets
from datetime import datetime, timezone
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.models.entities import *


def audit(
    db: Session,
    organization_id: str | None,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    details: dict | None = None,
):
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details or {},
        )
    )


def number(prefix: str) -> str:
    return f"{prefix}-{datetime.now(timezone.utc):%Y%m%d}-{secrets.token_hex(3).upper()}"


def get_org_entity(db: Session, model, entity_id: str, organization_id: str):
    obj = db.get(model, entity_id)
    if not obj or getattr(obj, "organization_id", None) != organization_id:
        raise HTTPException(404, f"{model.__name__} not found")
    return obj


def ensure_user_member(db: Session, organization_id: str, user_id: str):
    row = db.scalar(
        select(Membership).where(
            Membership.organization_id == organization_id,
            Membership.user_id == user_id,
            Membership.is_active.is_(True),
        )
    )
    if not row:
        raise HTTPException(422, "Assigned user is not an active organization member")
    return row


def create_default_pipeline(db: Session, organization_id: str) -> Pipeline:
    pipeline = Pipeline(organization_id=organization_id, name="Default Sales Pipeline", is_default=True)
    db.add(pipeline)
    db.flush()
    stages = [
        ("Qualification", 10, False, False),
        ("Discovery", 30, False, False),
        ("Proposal", 60, False, False),
        ("Negotiation", 80, False, False),
        ("Closed Won", 100, True, False),
        ("Closed Lost", 0, False, True),
    ]
    for position, (name, probability, won, lost) in enumerate(stages):
        db.add(
            PipelineStage(
                pipeline_id=pipeline.id,
                name=name,
                position=position,
                probability=probability,
                is_closed_won=won,
                is_closed_lost=lost,
            )
        )
    db.flush()
    return pipeline


def recalc_quote(db: Session, quote: Quote):
    items = db.scalars(select(QuoteItem).where(QuoteItem.quote_id == quote.id)).all()
    subtotal = Decimal("0")
    discount = Decimal("0")
    tax = Decimal("0")
    for item in items:
        gross = Decimal(item.quantity) * Decimal(item.unit_price)
        item_discount = gross * Decimal(item.discount_percent) / Decimal("100")
        taxable = gross - item_discount
        item_tax = taxable * Decimal(item.tax_rate) / Decimal("100")
        item.line_total = taxable + item_tax
        subtotal += gross
        discount += item_discount
        tax += item_tax
    quote.subtotal = subtotal
    quote.discount_amount = discount
    quote.tax_amount = tax
    quote.total_amount = subtotal - discount + tax


def move_opportunity(db: Session, opportunity: Opportunity, stage: PipelineStage, lost_reason: str | None = None):
    if stage.pipeline_id != opportunity.pipeline_id:
        raise HTTPException(422, "Stage does not belong to the opportunity pipeline")
    opportunity.stage_id = stage.id
    opportunity.probability = stage.probability
    if stage.is_closed_won:
        opportunity.status = OpportunityStatus.won
        opportunity.probability = 100
        opportunity.lost_reason = None
    elif stage.is_closed_lost:
        if not lost_reason:
            raise HTTPException(422, "lost_reason is required for a closed-lost stage")
        opportunity.status = OpportunityStatus.lost
        opportunity.probability = 0
        opportunity.lost_reason = lost_reason
    else:
        opportunity.status = OpportunityStatus.open
        opportunity.lost_reason = None


def convert_lead(db: Session, lead: Lead, data, actor_id: str):
    if lead.status == LeadStatus.converted:
        raise HTTPException(409, "Lead has already been converted")
    org_id = lead.organization_id
    account = None
    if data.existing_account_id:
        account = get_org_entity(db, Account, data.existing_account_id, org_id)
    elif data.create_account:
        account_name = data.account_name or lead.company or f"{lead.first_name} {lead.last_name}"
        existing = db.scalar(select(Account).where(Account.organization_id == org_id, Account.name == account_name))
        account = existing or Account(
            organization_id=org_id,
            name=account_name,
            owner_id=lead.owner_id or actor_id,
            status="prospect",
        )
        if not existing:
            db.add(account)
            db.flush()
    contact = None
    if lead.email:
        contact = db.scalar(select(Contact).where(Contact.organization_id == org_id, Contact.email == lead.email.lower()))
    if not contact:
        contact = Contact(
            organization_id=org_id,
            account_id=account.id if account else None,
            first_name=lead.first_name,
            last_name=lead.last_name,
            email=lead.email.lower() if lead.email else None,
            phone=lead.phone,
            source=lead.source,
            owner_id=lead.owner_id or actor_id,
        )
        db.add(contact)
        db.flush()
    opportunity = None
    if data.create_opportunity:
        pipeline = None
        if data.pipeline_id:
            pipeline = get_org_entity(db, Pipeline, data.pipeline_id, org_id)
        else:
            pipeline = db.scalar(select(Pipeline).where(Pipeline.organization_id == org_id, Pipeline.is_default.is_(True)))
        if not pipeline:
            pipeline = create_default_pipeline(db, org_id)
        stage = db.get(PipelineStage, data.stage_id) if data.stage_id else db.scalar(
            select(PipelineStage).where(PipelineStage.pipeline_id == pipeline.id).order_by(PipelineStage.position)
        )
        if not stage or stage.pipeline_id != pipeline.id:
            raise HTTPException(422, "Invalid pipeline stage")
        if not account:
            raise HTTPException(422, "An account is required to create an opportunity")
        opportunity = Opportunity(
            organization_id=org_id,
            account_id=account.id,
            primary_contact_id=contact.id,
            pipeline_id=pipeline.id,
            stage_id=stage.id,
            name=data.opportunity_name or f"{account.name} Opportunity",
            amount=data.amount if data.amount is not None else (lead.estimated_value or Decimal("0")),
            close_date=data.close_date,
            probability=stage.probability,
            owner_id=lead.owner_id or actor_id,
        )
        db.add(opportunity)
        db.flush()
    lead.status = LeadStatus.converted
    lead.converted_account_id = account.id if account else None
    lead.converted_contact_id = contact.id
    lead.converted_opportunity_id = opportunity.id if opportunity else None
    return account, contact, opportunity
