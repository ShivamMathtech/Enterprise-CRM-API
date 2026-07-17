from datetime import datetime, timezone, timedelta, date
from decimal import Decimal
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, case
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.entities import *
from app.core.deps import require_org_roles, OrgContext
from app.schemas.common import AuditOut

router = APIRouter(prefix="/reports", tags=["Analytics & Audit"])
REPORT_ROLES = (OrgRole.org_admin, OrgRole.sales_manager, OrgRole.marketing_manager, OrgRole.auditor, OrgRole.viewer)


@router.get("/dashboard", response_model=dict)
def dashboard(db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*REPORT_ROLES))):
    org = ctx.organization.id
    counts = {
        "accounts": db.scalar(select(func.count(Account.id)).where(Account.organization_id == org)) or 0,
        "contacts": db.scalar(select(func.count(Contact.id)).where(Contact.organization_id == org)) or 0,
        "open_leads": db.scalar(select(func.count(Lead.id)).where(Lead.organization_id == org, Lead.status.notin_([LeadStatus.converted, LeadStatus.unqualified]))) or 0,
        "open_opportunities": db.scalar(select(func.count(Opportunity.id)).where(Opportunity.organization_id == org, Opportunity.status == OpportunityStatus.open)) or 0,
        "overdue_tasks": db.scalar(select(func.count(Task.id)).where(Task.organization_id == org, Task.due_at < datetime.now(timezone.utc), Task.status.notin_([TaskStatus.done, TaskStatus.cancelled]))) or 0,
    }
    pipeline_value = db.scalar(select(func.coalesce(func.sum(Opportunity.amount), 0)).where(Opportunity.organization_id == org, Opportunity.status == OpportunityStatus.open)) or Decimal("0")
    weighted = db.scalar(select(func.coalesce(func.sum(Opportunity.amount * Opportunity.probability / 100), 0)).where(Opportunity.organization_id == org, Opportunity.status == OpportunityStatus.open)) or Decimal("0")
    won_value = db.scalar(select(func.coalesce(func.sum(Opportunity.amount), 0)).where(Opportunity.organization_id == org, Opportunity.status == OpportunityStatus.won)) or Decimal("0")
    return {**counts, "pipeline_value": str(pipeline_value), "weighted_forecast": str(weighted), "won_revenue": str(won_value)}


@router.get("/sales-funnel", response_model=list[dict])
def sales_funnel(pipeline_id: str | None = None, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*REPORT_ROLES))):
    stmt = (
        select(PipelineStage.id, PipelineStage.name, PipelineStage.position, func.count(Opportunity.id), func.coalesce(func.sum(Opportunity.amount), 0))
        .join(Pipeline, Pipeline.id == PipelineStage.pipeline_id)
        .outerjoin(Opportunity, Opportunity.stage_id == PipelineStage.id)
        .where(Pipeline.organization_id == ctx.organization.id)
        .group_by(PipelineStage.id, PipelineStage.name, PipelineStage.position)
        .order_by(PipelineStage.position)
    )
    if pipeline_id:
        stmt = stmt.where(Pipeline.id == pipeline_id)
    return [{"stage_id": row[0], "stage": row[1], "position": row[2], "opportunity_count": row[3], "amount": str(row[4])} for row in db.execute(stmt).all()]


@router.get("/forecast", response_model=list[dict])
def forecast(
    close_from: date | None = None,
    close_to: date | None = None,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(*REPORT_ROLES)),
):
    stmt = select(Opportunity.owner_id, func.count(Opportunity.id), func.coalesce(func.sum(Opportunity.amount), 0), func.coalesce(func.sum(Opportunity.amount * Opportunity.probability / 100), 0)).where(Opportunity.organization_id == ctx.organization.id, Opportunity.status == OpportunityStatus.open)
    if close_from:
        stmt = stmt.where(Opportunity.close_date >= close_from)
    if close_to:
        stmt = stmt.where(Opportunity.close_date <= close_to)
    stmt = stmt.group_by(Opportunity.owner_id)
    return [{"owner_id": row[0], "opportunities": row[1], "pipeline_amount": str(row[2]), "weighted_amount": str(row[3])} for row in db.execute(stmt).all()]


@router.get("/lead-sources", response_model=list[dict])
def lead_sources(db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*REPORT_ROLES))):
    rows = db.execute(
        select(Lead.source, func.count(Lead.id), func.sum(case((Lead.status == LeadStatus.converted, 1), else_=0)))
        .where(Lead.organization_id == ctx.organization.id)
        .group_by(Lead.source)
        .order_by(func.count(Lead.id).desc())
    ).all()
    return [{"source": row[0] or "unknown", "leads": row[1], "converted": row[2] or 0} for row in rows]


@router.get("/activity-summary", response_model=list[dict])
def activity_summary(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*REPORT_ROLES))):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(
        select(Activity.activity_type, func.count(Activity.id))
        .where(Activity.organization_id == ctx.organization.id, Activity.created_at >= since)
        .group_by(Activity.activity_type)
    ).all()
    return [{"activity_type": row[0].value, "count": row[1]} for row in rows]


@router.get("/campaign-performance", response_model=list[dict])
def campaign_performance(db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*REPORT_ROLES))):
    campaigns = db.scalars(select(Campaign).where(Campaign.organization_id == ctx.organization.id).order_by(Campaign.created_at.desc())).all()
    result = []
    for campaign in campaigns:
        rows = db.execute(select(CampaignMember.status, func.count(CampaignMember.id)).where(CampaignMember.campaign_id == campaign.id).group_by(CampaignMember.status)).all()
        metrics = {status.value: count for status, count in rows}
        total = sum(metrics.values())
        result.append({"campaign_id": campaign.id, "name": campaign.name, "status": campaign.status.value, "members": total, "metrics": metrics})
    return result


@router.get("/audit-logs", response_model=list[AuditOut])
def audit_logs(
    action: str | None = None,
    entity_type: str | None = None,
    actor_id: str | None = None,
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.auditor)),
):
    stmt = select(AuditLog).where(AuditLog.organization_id == ctx.organization.id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    return db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(limit)).all()
