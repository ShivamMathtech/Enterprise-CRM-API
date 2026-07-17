from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas.common import *
from app.models.entities import *
from app.core.deps import require_org_roles, OrgContext
from app.services import audit, get_org_entity, ensure_user_member, move_opportunity, recalc_quote, number

router = APIRouter(tags=["Sales Pipeline & Revenue"])
READ_ROLES = tuple(OrgRole)
SALES_WRITE = (OrgRole.org_admin, OrgRole.sales_manager, OrgRole.sales_rep)
MANAGER_ROLES = (OrgRole.org_admin, OrgRole.sales_manager)


def _check_owner(ctx: OrgContext, owner_id: str | None):
    if ctx.role == OrgRole.sales_rep and owner_id not in (None, ctx.user.id):
        raise HTTPException(403, "Sales representatives can only modify their own opportunities")


@router.post("/pipelines", response_model=PipelineOut, status_code=201)
def create_pipeline(data: PipelineCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*MANAGER_ROLES))):
    if db.scalar(select(Pipeline).where(Pipeline.organization_id == ctx.organization.id, Pipeline.name == data.name)):
        raise HTTPException(409, "Pipeline name already exists")
    if data.is_default:
        for row in db.scalars(select(Pipeline).where(Pipeline.organization_id == ctx.organization.id, Pipeline.is_default.is_(True))).all():
            row.is_default = False
    pipeline = Pipeline(organization_id=ctx.organization.id, **data.model_dump())
    db.add(pipeline)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "pipeline", pipeline.id)
    db.commit()
    db.refresh(pipeline)
    return pipeline


@router.get("/pipelines", response_model=list[PipelineOut])
def list_pipelines(db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    return db.scalars(select(Pipeline).where(Pipeline.organization_id == ctx.organization.id).order_by(Pipeline.created_at)).all()


@router.delete("/pipelines/{pipeline_id}", response_model=Message)
def delete_pipeline(pipeline_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*MANAGER_ROLES))):
    pipeline = get_org_entity(db, Pipeline, pipeline_id, ctx.organization.id)
    if pipeline.is_default:
        raise HTTPException(409, "The default pipeline cannot be deleted")
    if db.scalar(select(func.count(Opportunity.id)).where(Opportunity.pipeline_id == pipeline.id)):
        raise HTTPException(409, "Pipeline contains opportunities")
    db.delete(pipeline)
    audit(db, ctx.organization.id, ctx.user.id, "delete", "pipeline", pipeline.id)
    db.commit()
    return Message(message="Pipeline deleted")


@router.post("/pipelines/{pipeline_id}/stages", response_model=StageOut, status_code=201)
def create_stage(pipeline_id: str, data: StageCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*MANAGER_ROLES))):
    pipeline = get_org_entity(db, Pipeline, pipeline_id, ctx.organization.id)
    if db.scalar(select(PipelineStage).where(PipelineStage.pipeline_id == pipeline.id, PipelineStage.name == data.name)):
        raise HTTPException(409, "Stage name already exists")
    stage = PipelineStage(pipeline_id=pipeline.id, **data.model_dump())
    db.add(stage)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "pipeline_stage", stage.id)
    db.commit()
    db.refresh(stage)
    return stage


@router.get("/pipelines/{pipeline_id}/stages", response_model=list[StageOut])
def list_stages(pipeline_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    pipeline = get_org_entity(db, Pipeline, pipeline_id, ctx.organization.id)
    return db.scalars(select(PipelineStage).where(PipelineStage.pipeline_id == pipeline.id).order_by(PipelineStage.position)).all()


@router.post("/opportunities", response_model=OpportunityOut, status_code=201)
def create_opportunity(data: OpportunityCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE))):
    account = get_org_entity(db, Account, data.account_id, ctx.organization.id)
    if data.primary_contact_id:
        contact = get_org_entity(db, Contact, data.primary_contact_id, ctx.organization.id)
        if contact.account_id and contact.account_id != account.id:
            raise HTTPException(422, "Primary contact belongs to another account")
    pipeline = get_org_entity(db, Pipeline, data.pipeline_id, ctx.organization.id)
    stage = db.get(PipelineStage, data.stage_id)
    if not stage or stage.pipeline_id != pipeline.id:
        raise HTTPException(422, "Invalid stage for pipeline")
    owner_id = data.owner_id or ctx.user.id
    ensure_user_member(db, ctx.organization.id, owner_id)
    opportunity = Opportunity(
        organization_id=ctx.organization.id,
        **data.model_dump(exclude={"owner_id"}),
        owner_id=owner_id,
        probability=stage.probability,
        status=OpportunityStatus.won if stage.is_closed_won else OpportunityStatus.lost if stage.is_closed_lost else OpportunityStatus.open,
    )
    db.add(opportunity)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "opportunity", opportunity.id)
    db.commit()
    db.refresh(opportunity)
    return opportunity


@router.get("/opportunities", response_model=list[OpportunityOut])
def list_opportunities(
    pipeline_id: str | None = None,
    stage_id: str | None = None,
    owner_id: str | None = None,
    status: str | None = None,
    close_from: date | None = None,
    close_to: date | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(*READ_ROLES)),
):
    stmt = select(Opportunity).where(Opportunity.organization_id == ctx.organization.id)
    if pipeline_id:
        stmt = stmt.where(Opportunity.pipeline_id == pipeline_id)
    if stage_id:
        stmt = stmt.where(Opportunity.stage_id == stage_id)
    if owner_id:
        stmt = stmt.where(Opportunity.owner_id == owner_id)
    if status:
        try:
            stmt = stmt.where(Opportunity.status == OpportunityStatus(status))
        except ValueError:
            raise HTTPException(422, "Invalid opportunity status")
    if close_from:
        stmt = stmt.where(Opportunity.close_date >= close_from)
    if close_to:
        stmt = stmt.where(Opportunity.close_date <= close_to)
    return db.scalars(stmt.order_by(Opportunity.updated_at.desc()).limit(limit)).all()


@router.get("/opportunities/{opportunity_id}", response_model=OpportunityOut)
def get_opportunity(opportunity_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    return get_org_entity(db, Opportunity, opportunity_id, ctx.organization.id)


@router.patch("/opportunities/{opportunity_id}", response_model=OpportunityOut)
def update_opportunity(opportunity_id: str, data: OpportunityUpdate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE))):
    opportunity = get_org_entity(db, Opportunity, opportunity_id, ctx.organization.id)
    _check_owner(ctx, opportunity.owner_id)
    values = data.model_dump(exclude_unset=True)
    if values.get("account_id"):
        get_org_entity(db, Account, values["account_id"], ctx.organization.id)
    if values.get("primary_contact_id"):
        get_org_entity(db, Contact, values["primary_contact_id"], ctx.organization.id)
    if values.get("owner_id"):
        ensure_user_member(db, ctx.organization.id, values["owner_id"])
    for key, value in values.items():
        setattr(opportunity, key, value)
    audit(db, ctx.organization.id, ctx.user.id, "update", "opportunity", opportunity.id, values)
    db.commit()
    db.refresh(opportunity)
    return opportunity


@router.post("/opportunities/{opportunity_id}/move", response_model=OpportunityOut)
def move_opportunity_endpoint(opportunity_id: str, data: OpportunityMove, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE))):
    opportunity = get_org_entity(db, Opportunity, opportunity_id, ctx.organization.id)
    _check_owner(ctx, opportunity.owner_id)
    stage = db.get(PipelineStage, data.stage_id)
    if not stage:
        raise HTTPException(404, "Pipeline stage not found")
    move_opportunity(db, opportunity, stage, data.lost_reason)
    audit(db, ctx.organization.id, ctx.user.id, "move_stage", "opportunity", opportunity.id, {"stage_id": stage.id, "status": opportunity.status.value})
    db.commit()
    db.refresh(opportunity)
    return opportunity


@router.delete("/opportunities/{opportunity_id}", response_model=Message)
def delete_opportunity(opportunity_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*MANAGER_ROLES))):
    opportunity = get_org_entity(db, Opportunity, opportunity_id, ctx.organization.id)
    if opportunity.status != OpportunityStatus.open:
        raise HTTPException(409, "Closed opportunities are retained for reporting")
    db.delete(opportunity)
    audit(db, ctx.organization.id, ctx.user.id, "delete", "opportunity", opportunity.id)
    db.commit()
    return Message(message="Opportunity deleted")


@router.post("/products", response_model=ProductOut, status_code=201)
def create_product(data: ProductCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.sales_manager))):
    if db.scalar(select(Product).where(Product.organization_id == ctx.organization.id, Product.sku == data.sku)):
        raise HTTPException(409, "Product SKU already exists")
    product = Product(organization_id=ctx.organization.id, **data.model_dump())
    db.add(product)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "product", product.id)
    db.commit()
    db.refresh(product)
    return product


@router.get("/products", response_model=list[ProductOut])
def list_products(active_only: bool = True, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    stmt = select(Product).where(Product.organization_id == ctx.organization.id)
    if active_only:
        stmt = stmt.where(Product.is_active.is_(True))
    return db.scalars(stmt.order_by(Product.name)).all()


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(product_id: str, data: ProductCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.sales_manager))):
    product = get_org_entity(db, Product, product_id, ctx.organization.id)
    duplicate = db.scalar(select(Product).where(Product.organization_id == ctx.organization.id, Product.sku == data.sku, Product.id != product.id))
    if duplicate:
        raise HTTPException(409, "Product SKU already exists")
    for key, value in data.model_dump().items():
        setattr(product, key, value)
    audit(db, ctx.organization.id, ctx.user.id, "update", "product", product.id)
    db.commit()
    db.refresh(product)
    return product


@router.post("/quotes", response_model=QuoteOut, status_code=201)
def create_quote(data: QuoteCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE))):
    account = get_org_entity(db, Account, data.account_id, ctx.organization.id)
    if data.contact_id:
        get_org_entity(db, Contact, data.contact_id, ctx.organization.id)
    if data.opportunity_id:
        opportunity = get_org_entity(db, Opportunity, data.opportunity_id, ctx.organization.id)
        _check_owner(ctx, opportunity.owner_id)
        if opportunity.account_id != account.id:
            raise HTTPException(422, "Quote account does not match opportunity account")
    quote = Quote(
        organization_id=ctx.organization.id,
        quote_number=number("QTE"),
        account_id=data.account_id,
        contact_id=data.contact_id,
        opportunity_id=data.opportunity_id,
        valid_until=data.valid_until,
        currency=data.currency.upper(),
        notes=data.notes,
        created_by=ctx.user.id,
    )
    db.add(quote)
    db.flush()
    for row in data.items:
        if row.product_id:
            product = get_org_entity(db, Product, row.product_id, ctx.organization.id)
            if not product.is_active:
                raise HTTPException(422, "Inactive products cannot be quoted")
        db.add(QuoteItem(quote_id=quote.id, **row.model_dump()))
    db.flush()
    recalc_quote(db, quote)
    audit(db, ctx.organization.id, ctx.user.id, "create", "quote", quote.id, {"quote_number": quote.quote_number})
    db.commit()
    db.refresh(quote)
    return quote


@router.get("/quotes", response_model=list[QuoteOut])
def list_quotes(status: str | None = None, opportunity_id: str | None = None, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    stmt = select(Quote).where(Quote.organization_id == ctx.organization.id)
    if status:
        try:
            stmt = stmt.where(Quote.status == QuoteStatus(status))
        except ValueError:
            raise HTTPException(422, "Invalid quote status")
    if opportunity_id:
        stmt = stmt.where(Quote.opportunity_id == opportunity_id)
    return db.scalars(stmt.order_by(Quote.created_at.desc())).all()


@router.get("/quotes/{quote_id}", response_model=dict)
def get_quote(quote_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    quote = get_org_entity(db, Quote, quote_id, ctx.organization.id)
    items = db.scalars(select(QuoteItem).where(QuoteItem.quote_id == quote.id)).all()
    return {
        "quote": QuoteOut.model_validate(quote).model_dump(mode="json"),
        "items": [
            {
                "id": item.id,
                "product_id": item.product_id,
                "description": item.description,
                "quantity": str(item.quantity),
                "unit_price": str(item.unit_price),
                "discount_percent": str(item.discount_percent),
                "tax_rate": str(item.tax_rate),
                "line_total": str(item.line_total),
            }
            for item in items
        ],
    }


@router.post("/quotes/{quote_id}/status", response_model=QuoteOut)
def update_quote_status(quote_id: str, data: QuoteStatusUpdate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE))):
    quote = get_org_entity(db, Quote, quote_id, ctx.organization.id)
    try:
        new_status = QuoteStatus(data.status)
    except ValueError:
        raise HTTPException(422, "Invalid quote status")
    allowed = {
        QuoteStatus.draft: {QuoteStatus.sent},
        QuoteStatus.sent: {QuoteStatus.accepted, QuoteStatus.rejected, QuoteStatus.expired},
    }
    if new_status != quote.status and new_status not in allowed.get(quote.status, set()):
        raise HTTPException(409, f"Cannot transition quote from {quote.status.value} to {new_status.value}")
    quote.status = new_status
    audit(db, ctx.organization.id, ctx.user.id, "status", "quote", quote.id, {"status": new_status.value})
    db.commit()
    db.refresh(quote)
    return quote
