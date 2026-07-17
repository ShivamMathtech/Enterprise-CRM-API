from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, or_, func
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas.common import *
from app.models.entities import *
from app.core.deps import require_org_roles, OrgContext
from app.services import audit, get_org_entity, ensure_user_member

router = APIRouter(tags=["Activities, Tasks & Campaigns"])
READ_ROLES = tuple(OrgRole)
SALES_WRITE = (OrgRole.org_admin, OrgRole.sales_manager, OrgRole.sales_rep, OrgRole.support_agent)
MARKETING_WRITE = (OrgRole.org_admin, OrgRole.marketing_manager)


def _validate_related(db: Session, org_id: str, related_type: str, related_id: str):
    models = {
        "account": Account,
        "contact": Contact,
        "lead": Lead,
        "opportunity": Opportunity,
        "campaign": Campaign,
    }
    model = models.get(related_type)
    if not model:
        raise HTTPException(422, "Unsupported related_type")
    return get_org_entity(db, model, related_id, org_id)


@router.post("/activities", response_model=ActivityOut, status_code=201)
def create_activity(data: ActivityCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE, OrgRole.marketing_manager))):
    _validate_related(db, ctx.organization.id, data.related_type, data.related_id)
    try:
        activity_type = ActivityType(data.activity_type)
    except ValueError:
        raise HTTPException(422, "Invalid activity type")
    activity = Activity(
        organization_id=ctx.organization.id,
        activity_type=activity_type,
        subject=data.subject,
        body=data.body,
        scheduled_at=data.scheduled_at,
        completed_at=data.completed_at,
        user_id=ctx.user.id,
        related_type=data.related_type,
        related_id=data.related_id,
    )
    db.add(activity)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "activity", activity.id)
    db.commit()
    db.refresh(activity)
    return activity


@router.get("/activities", response_model=list[ActivityOut])
def list_activities(
    related_type: str | None = None,
    related_id: str | None = None,
    user_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(*READ_ROLES)),
):
    stmt = select(Activity).where(Activity.organization_id == ctx.organization.id)
    if related_type:
        stmt = stmt.where(Activity.related_type == related_type)
    if related_id:
        stmt = stmt.where(Activity.related_id == related_id)
    if user_id:
        stmt = stmt.where(Activity.user_id == user_id)
    return db.scalars(stmt.order_by(Activity.created_at.desc()).limit(limit)).all()


@router.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(data: TaskCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE, OrgRole.marketing_manager))):
    if data.related_type and data.related_id:
        _validate_related(db, ctx.organization.id, data.related_type, data.related_id)
    if bool(data.related_type) != bool(data.related_id):
        raise HTTPException(422, "related_type and related_id must be supplied together")
    assigned_to = data.assigned_to or ctx.user.id
    ensure_user_member(db, ctx.organization.id, assigned_to)
    try:
        priority = Priority(data.priority)
    except ValueError:
        raise HTTPException(422, "Invalid priority")
    task = Task(
        organization_id=ctx.organization.id,
        title=data.title,
        description=data.description,
        due_at=data.due_at,
        priority=priority,
        assigned_to=assigned_to,
        created_by=ctx.user.id,
        related_type=data.related_type,
        related_id=data.related_id,
    )
    db.add(task)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "task", task.id)
    db.commit()
    db.refresh(task)
    return task


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    assigned_to: str | None = None,
    status: str | None = None,
    overdue: bool = False,
    db: Session = Depends(get_db),
    ctx: OrgContext = Depends(require_org_roles(*READ_ROLES)),
):
    stmt = select(Task).where(Task.organization_id == ctx.organization.id)
    if assigned_to:
        stmt = stmt.where(Task.assigned_to == assigned_to)
    if status:
        try:
            stmt = stmt.where(Task.status == TaskStatus(status))
        except ValueError:
            raise HTTPException(422, "Invalid task status")
    if overdue:
        stmt = stmt.where(Task.due_at < datetime.now(timezone.utc), Task.status.notin_([TaskStatus.done, TaskStatus.cancelled]))
    return db.scalars(stmt.order_by(Task.due_at.asc().nullslast(), Task.created_at.desc())).all()


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: str, data: TaskUpdate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE, OrgRole.marketing_manager))):
    task = get_org_entity(db, Task, task_id, ctx.organization.id)
    if ctx.role in (OrgRole.sales_rep, OrgRole.support_agent) and task.assigned_to != ctx.user.id and task.created_by != ctx.user.id:
        raise HTTPException(403, "You can only update tasks assigned to or created by you")
    values = data.model_dump(exclude_unset=True)
    if values.get("priority"):
        try:
            values["priority"] = Priority(values["priority"])
        except ValueError:
            raise HTTPException(422, "Invalid priority")
    if values.get("status"):
        try:
            values["status"] = TaskStatus(values["status"])
        except ValueError:
            raise HTTPException(422, "Invalid task status")
    if values.get("assigned_to"):
        ensure_user_member(db, ctx.organization.id, values["assigned_to"])
    for key, value in values.items():
        setattr(task, key, value)
    if task.status == TaskStatus.done and not task.completed_at:
        task.completed_at = datetime.now(timezone.utc)
    if task.status != TaskStatus.done:
        task.completed_at = None
    audit(db, ctx.organization.id, ctx.user.id, "update", "task", task.id, data.model_dump(exclude_unset=True))
    db.commit()
    db.refresh(task)
    return task


@router.post("/tasks/{task_id}/complete", response_model=TaskOut)
def complete_task(task_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE, OrgRole.marketing_manager))):
    task = get_org_entity(db, Task, task_id, ctx.organization.id)
    if ctx.role in (OrgRole.sales_rep, OrgRole.support_agent) and task.assigned_to != ctx.user.id:
        raise HTTPException(403, "You can only complete tasks assigned to you")
    task.status = TaskStatus.done
    task.completed_at = datetime.now(timezone.utc)
    audit(db, ctx.organization.id, ctx.user.id, "complete", "task", task.id)
    db.commit()
    db.refresh(task)
    return task


@router.post("/notes", response_model=NoteOut, status_code=201)
def create_note(data: NoteCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE, OrgRole.marketing_manager))):
    _validate_related(db, ctx.organization.id, data.related_type, data.related_id)
    note = Note(organization_id=ctx.organization.id, created_by=ctx.user.id, **data.model_dump())
    db.add(note)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "note", note.id)
    db.commit()
    db.refresh(note)
    return note


@router.get("/notes", response_model=list[NoteOut])
def list_notes(related_type: str, related_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    _validate_related(db, ctx.organization.id, related_type, related_id)
    return db.scalars(
        select(Note).where(Note.organization_id == ctx.organization.id, Note.related_type == related_type, Note.related_id == related_id).order_by(Note.is_pinned.desc(), Note.created_at.desc())
    ).all()


@router.delete("/notes/{note_id}", response_model=Message)
def delete_note(note_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE, OrgRole.marketing_manager))):
    note = get_org_entity(db, Note, note_id, ctx.organization.id)
    if note.created_by != ctx.user.id and ctx.role not in (OrgRole.org_admin, OrgRole.sales_manager):
        raise HTTPException(403, "Only the author or a manager can delete this note")
    db.delete(note)
    audit(db, ctx.organization.id, ctx.user.id, "delete", "note", note.id)
    db.commit()
    return Message(message="Note deleted")


@router.post("/tags", response_model=TagOut, status_code=201)
def create_tag(data: TagCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(OrgRole.org_admin, OrgRole.sales_manager, OrgRole.marketing_manager))):
    if db.scalar(select(Tag).where(Tag.organization_id == ctx.organization.id, Tag.name == data.name)):
        raise HTTPException(409, "Tag name already exists")
    tag = Tag(organization_id=ctx.organization.id, **data.model_dump())
    db.add(tag)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "tag", tag.id)
    db.commit()
    db.refresh(tag)
    return tag


@router.get("/tags", response_model=list[TagOut])
def list_tags(db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    return db.scalars(select(Tag).where(Tag.organization_id == ctx.organization.id).order_by(Tag.name)).all()


@router.post("/tags/{tag_id}/attach", response_model=Message)
def attach_tag(tag_id: str, data: EntityTagIn, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE, OrgRole.marketing_manager))):
    tag = get_org_entity(db, Tag, tag_id, ctx.organization.id)
    _validate_related(db, ctx.organization.id, data.entity_type, data.entity_id)
    if db.scalar(select(EntityTag).where(EntityTag.tag_id == tag.id, EntityTag.entity_type == data.entity_type, EntityTag.entity_id == data.entity_id)):
        raise HTTPException(409, "Tag is already attached")
    db.add(EntityTag(organization_id=ctx.organization.id, tag_id=tag.id, **data.model_dump()))
    audit(db, ctx.organization.id, ctx.user.id, "attach", "tag", tag.id, data.model_dump())
    db.commit()
    return Message(message="Tag attached")


@router.delete("/tags/{tag_id}/detach", response_model=Message)
def detach_tag(tag_id: str, entity_type: str, entity_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*SALES_WRITE, OrgRole.marketing_manager))):
    row = db.scalar(select(EntityTag).where(EntityTag.organization_id == ctx.organization.id, EntityTag.tag_id == tag_id, EntityTag.entity_type == entity_type, EntityTag.entity_id == entity_id))
    if not row:
        raise HTTPException(404, "Tag attachment not found")
    db.delete(row)
    audit(db, ctx.organization.id, ctx.user.id, "detach", "tag", tag_id, {"entity_type": entity_type, "entity_id": entity_id})
    db.commit()
    return Message(message="Tag detached")


@router.post("/campaigns", response_model=CampaignOut, status_code=201)
def create_campaign(data: CampaignCreate, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*MARKETING_WRITE))):
    owner_id = data.owner_id or ctx.user.id
    ensure_user_member(db, ctx.organization.id, owner_id)
    campaign = Campaign(organization_id=ctx.organization.id, **data.model_dump(exclude={"owner_id"}), owner_id=owner_id)
    db.add(campaign)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "create", "campaign", campaign.id)
    db.commit()
    db.refresh(campaign)
    return campaign


@router.get("/campaigns", response_model=list[CampaignOut])
def list_campaigns(status: str | None = None, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    stmt = select(Campaign).where(Campaign.organization_id == ctx.organization.id)
    if status:
        try:
            stmt = stmt.where(Campaign.status == CampaignStatus(status))
        except ValueError:
            raise HTTPException(422, "Invalid campaign status")
    return db.scalars(stmt.order_by(Campaign.created_at.desc())).all()


@router.post("/campaigns/{campaign_id}/members", response_model=CampaignMemberOut, status_code=201)
def add_campaign_member(campaign_id: str, data: CampaignMemberIn, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*MARKETING_WRITE))):
    campaign = get_org_entity(db, Campaign, campaign_id, ctx.organization.id)
    if data.contact_id:
        contact = get_org_entity(db, Contact, data.contact_id, ctx.organization.id)
        if contact.opted_out:
            raise HTTPException(422, "Contact has opted out of marketing communication")
    if data.lead_id:
        get_org_entity(db, Lead, data.lead_id, ctx.organization.id)
    existing_stmt = select(CampaignMember).where(CampaignMember.campaign_id == campaign.id)
    existing_stmt = existing_stmt.where(CampaignMember.contact_id == data.contact_id) if data.contact_id else existing_stmt.where(CampaignMember.lead_id == data.lead_id)
    if db.scalar(existing_stmt):
        raise HTTPException(409, "Campaign member already exists")
    member = CampaignMember(campaign_id=campaign.id, **data.model_dump())
    db.add(member)
    db.flush()
    audit(db, ctx.organization.id, ctx.user.id, "add_member", "campaign", campaign.id, data.model_dump())
    db.commit()
    db.refresh(member)
    return member


@router.get("/campaigns/{campaign_id}/members", response_model=list[CampaignMemberOut])
def list_campaign_members(campaign_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*READ_ROLES))):
    campaign = get_org_entity(db, Campaign, campaign_id, ctx.organization.id)
    return db.scalars(select(CampaignMember).where(CampaignMember.campaign_id == campaign.id)).all()


@router.post("/campaigns/{campaign_id}/launch", response_model=CampaignOut)
def launch_campaign(campaign_id: str, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*MARKETING_WRITE))):
    campaign = get_org_entity(db, Campaign, campaign_id, ctx.organization.id)
    if campaign.status not in (CampaignStatus.draft, CampaignStatus.scheduled):
        raise HTTPException(409, "Only draft or scheduled campaigns can be launched")
    count = db.scalar(select(func.count(CampaignMember.id)).where(CampaignMember.campaign_id == campaign.id)) or 0
    if count == 0:
        raise HTTPException(409, "Add at least one campaign member before launching")
    campaign.status = CampaignStatus.running
    campaign.start_at = campaign.start_at or datetime.now(timezone.utc)
    members = db.scalars(select(CampaignMember).where(CampaignMember.campaign_id == campaign.id, CampaignMember.status == CampaignMemberStatus.queued)).all()
    now = datetime.now(timezone.utc)
    for member in members:
        member.status = CampaignMemberStatus.sent
        member.sent_at = now
    audit(db, ctx.organization.id, ctx.user.id, "launch", "campaign", campaign.id, {"members": count})
    db.commit()
    db.refresh(campaign)
    return campaign


@router.post("/campaigns/{campaign_id}/members/{member_id}/status", response_model=CampaignMemberOut)
def update_campaign_member_status(campaign_id: str, member_id: str, data: CampaignMemberStatusIn, db: Session = Depends(get_db), ctx: OrgContext = Depends(require_org_roles(*MARKETING_WRITE))):
    campaign = get_org_entity(db, Campaign, campaign_id, ctx.organization.id)
    member = db.get(CampaignMember, member_id)
    if not member or member.campaign_id != campaign.id:
        raise HTTPException(404, "Campaign member not found")
    try:
        status = CampaignMemberStatus(data.status)
    except ValueError:
        raise HTTPException(422, "Invalid campaign member status")
    member.status = status
    now = datetime.now(timezone.utc)
    if status == CampaignMemberStatus.opened:
        member.opened_at = now
    elif status == CampaignMemberStatus.clicked:
        member.clicked_at = now
    elif status == CampaignMemberStatus.responded:
        member.responded_at = now
    audit(db, ctx.organization.id, ctx.user.id, "member_status", "campaign", campaign.id, {"member_id": member.id, "status": status.value})
    db.commit()
    db.refresh(member)
    return member
