from datetime import datetime, date
from decimal import Decimal
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    message: str


class Page(BaseModel):
    items: list[Any]
    total: int
    page: int
    size: int


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshIn(BaseModel):
    refresh_token: str


class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=10, max_length=128)
    organization_name: str = Field(min_length=2, max_length=180)
    organization_slug: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$")
    industry: str | None = None


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=10, max_length=128)
    platform_role: str = "user"


class UserOut(ORM):
    id: str
    email: EmailStr
    full_name: str
    platform_role: str
    is_active: bool
    created_at: datetime


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    slug: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$")
    industry: str | None = None
    website: str | None = None
    currency: str = Field(default="INR", min_length=3, max_length=3)
    timezone: str = "Asia/Kolkata"


class OrganizationUpdate(BaseModel):
    name: str | None = None
    industry: str | None = None
    website: str | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    timezone: str | None = None
    is_active: bool | None = None


class OrganizationOut(ORM):
    id: str
    name: str
    slug: str
    industry: str | None
    website: str | None
    currency: str
    timezone: str
    is_active: bool
    created_at: datetime


class MemberCreate(BaseModel):
    email: EmailStr
    full_name: str | None = None
    password: str | None = Field(default=None, min_length=10, max_length=128)
    role: str = "viewer"


class MemberRoleUpdate(BaseModel):
    role: str
    is_active: bool | None = None


class MembershipOut(ORM):
    id: str
    organization_id: str
    user_id: str
    role: str
    is_active: bool
    created_at: datetime


class TeamCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    manager_id: str | None = None


class TeamOut(ORM):
    id: str
    organization_id: str
    name: str
    manager_id: str | None
    created_at: datetime


class TeamMemberIn(BaseModel):
    user_id: str


class AccountCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    industry: str | None = None
    website: str | None = None
    phone: str | None = None
    email: EmailStr | None = None
    owner_id: str | None = None
    parent_account_id: str | None = None
    annual_revenue: Decimal | None = Field(default=None, ge=0)
    employee_count: int | None = Field(default=None, ge=0)
    billing_address: str | None = None
    status: str = "prospect"


class AccountUpdate(BaseModel):
    name: str | None = None
    industry: str | None = None
    website: str | None = None
    phone: str | None = None
    email: EmailStr | None = None
    owner_id: str | None = None
    parent_account_id: str | None = None
    annual_revenue: Decimal | None = Field(default=None, ge=0)
    employee_count: int | None = Field(default=None, ge=0)
    billing_address: str | None = None
    status: str | None = None


class AccountOut(ORM):
    id: str
    organization_id: str
    name: str
    industry: str | None
    website: str | None
    phone: str | None
    email: str | None
    owner_id: str | None
    parent_account_id: str | None
    annual_revenue: Decimal | None
    employee_count: int | None
    billing_address: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class ContactCreate(BaseModel):
    account_id: str | None = None
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: EmailStr | None = None
    phone: str | None = None
    job_title: str | None = None
    source: str | None = None
    owner_id: str | None = None
    opted_out: bool = False


class ContactUpdate(BaseModel):
    account_id: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    job_title: str | None = None
    source: str | None = None
    owner_id: str | None = None
    opted_out: bool | None = None


class ContactOut(ORM):
    id: str
    organization_id: str
    account_id: str | None
    first_name: str
    last_name: str
    email: str | None
    phone: str | None
    job_title: str | None
    source: str | None
    owner_id: str | None
    opted_out: bool
    created_at: datetime
    updated_at: datetime


class LeadCreate(BaseModel):
    first_name: str
    last_name: str
    company: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    source: str | None = None
    status: str = "new"
    rating: str | None = None
    owner_id: str | None = None
    estimated_value: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None


class LeadUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    company: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    source: str | None = None
    status: str | None = None
    rating: str | None = None
    owner_id: str | None = None
    estimated_value: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None


class LeadOut(ORM):
    id: str
    organization_id: str
    first_name: str
    last_name: str
    company: str | None
    email: str | None
    phone: str | None
    source: str | None
    status: str
    rating: str | None
    owner_id: str | None
    estimated_value: Decimal | None
    notes: str | None
    converted_account_id: str | None
    converted_contact_id: str | None
    converted_opportunity_id: str | None
    created_at: datetime
    updated_at: datetime


class LeadConvertIn(BaseModel):
    create_account: bool = True
    account_name: str | None = None
    existing_account_id: str | None = None
    create_opportunity: bool = True
    opportunity_name: str | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    close_date: date | None = None
    pipeline_id: str | None = None
    stage_id: str | None = None


class PipelineCreate(BaseModel):
    name: str
    is_default: bool = False


class PipelineOut(ORM):
    id: str
    organization_id: str
    name: str
    is_default: bool
    created_at: datetime


class StageCreate(BaseModel):
    name: str
    position: int = Field(ge=0)
    probability: int = Field(default=0, ge=0, le=100)
    is_closed_won: bool = False
    is_closed_lost: bool = False

    @model_validator(mode="after")
    def validate_closed(self):
        if self.is_closed_won and self.is_closed_lost:
            raise ValueError("A stage cannot be both closed-won and closed-lost")
        return self


class StageOut(ORM):
    id: str
    pipeline_id: str
    name: str
    position: int
    probability: int
    is_closed_won: bool
    is_closed_lost: bool


class OpportunityCreate(BaseModel):
    account_id: str
    primary_contact_id: str | None = None
    pipeline_id: str
    stage_id: str
    name: str
    amount: Decimal = Field(default=0, ge=0)
    close_date: date | None = None
    owner_id: str | None = None


class OpportunityUpdate(BaseModel):
    account_id: str | None = None
    primary_contact_id: str | None = None
    name: str | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    close_date: date | None = None
    owner_id: str | None = None
    lost_reason: str | None = None


class OpportunityMove(BaseModel):
    stage_id: str
    lost_reason: str | None = None


class OpportunityOut(ORM):
    id: str
    organization_id: str
    account_id: str
    primary_contact_id: str | None
    pipeline_id: str
    stage_id: str
    name: str
    amount: Decimal
    close_date: date | None
    probability: int
    status: str
    owner_id: str | None
    lost_reason: str | None
    created_at: datetime
    updated_at: datetime


class ActivityCreate(BaseModel):
    activity_type: str
    subject: str
    body: str | None = None
    scheduled_at: datetime | None = None
    completed_at: datetime | None = None
    related_type: str
    related_id: str


class ActivityOut(ORM):
    id: str
    organization_id: str
    activity_type: str
    subject: str
    body: str | None
    scheduled_at: datetime | None
    completed_at: datetime | None
    user_id: str
    related_type: str
    related_id: str
    created_at: datetime


class TaskCreate(BaseModel):
    title: str
    description: str | None = None
    due_at: datetime | None = None
    priority: str = "medium"
    assigned_to: str | None = None
    related_type: str | None = None
    related_id: str | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    due_at: datetime | None = None
    priority: str | None = None
    status: str | None = None
    assigned_to: str | None = None


class TaskOut(ORM):
    id: str
    organization_id: str
    title: str
    description: str | None
    due_at: datetime | None
    priority: str
    status: str
    assigned_to: str | None
    created_by: str
    related_type: str | None
    related_id: str | None
    created_at: datetime
    completed_at: datetime | None


class NoteCreate(BaseModel):
    body: str = Field(min_length=1)
    related_type: str
    related_id: str
    is_pinned: bool = False


class NoteOut(ORM):
    id: str
    organization_id: str
    body: str
    created_by: str
    related_type: str
    related_id: str
    is_pinned: bool
    created_at: datetime


class ProductCreate(BaseModel):
    sku: str
    name: str
    description: str | None = None
    unit_price: Decimal = Field(ge=0)
    tax_rate: Decimal = Field(default=0, ge=0, le=100)
    is_active: bool = True


class ProductOut(ORM):
    id: str
    organization_id: str
    sku: str
    name: str
    description: str | None
    unit_price: Decimal
    tax_rate: Decimal
    is_active: bool
    created_at: datetime


class QuoteItemIn(BaseModel):
    product_id: str | None = None
    description: str
    quantity: Decimal = Field(default=1, gt=0)
    unit_price: Decimal = Field(ge=0)
    discount_percent: Decimal = Field(default=0, ge=0, le=100)
    tax_rate: Decimal = Field(default=0, ge=0, le=100)


class QuoteCreate(BaseModel):
    account_id: str
    contact_id: str | None = None
    opportunity_id: str | None = None
    valid_until: date | None = None
    currency: str = Field(default="INR", min_length=3, max_length=3)
    notes: str | None = None
    items: list[QuoteItemIn] = Field(min_length=1)


class QuoteStatusUpdate(BaseModel):
    status: str


class QuoteOut(ORM):
    id: str
    organization_id: str
    quote_number: str
    account_id: str
    contact_id: str | None
    opportunity_id: str | None
    status: str
    valid_until: date | None
    currency: str
    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    notes: str | None
    created_by: str
    created_at: datetime


class CampaignCreate(BaseModel):
    name: str
    channel: str = "email"
    budget: Decimal = Field(default=0, ge=0)
    start_at: datetime | None = None
    end_at: datetime | None = None
    owner_id: str | None = None


class CampaignOut(ORM):
    id: str
    organization_id: str
    name: str
    channel: str
    status: str
    budget: Decimal
    start_at: datetime | None
    end_at: datetime | None
    owner_id: str | None
    created_at: datetime


class CampaignMemberIn(BaseModel):
    contact_id: str | None = None
    lead_id: str | None = None

    @model_validator(mode="after")
    def exactly_one(self):
        if bool(self.contact_id) == bool(self.lead_id):
            raise ValueError("Provide exactly one of contact_id or lead_id")
        return self


class CampaignMemberStatusIn(BaseModel):
    status: str


class CampaignMemberOut(ORM):
    id: str
    campaign_id: str
    contact_id: str | None
    lead_id: str | None
    status: str
    sent_at: datetime | None
    opened_at: datetime | None
    clicked_at: datetime | None
    responded_at: datetime | None


class TagCreate(BaseModel):
    name: str
    color: str = "#64748b"


class TagOut(ORM):
    id: str
    organization_id: str
    name: str
    color: str


class EntityTagIn(BaseModel):
    entity_type: str
    entity_id: str


class AuditOut(ORM):
    id: str
    organization_id: str | None
    actor_id: str | None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict | None
    created_at: datetime
