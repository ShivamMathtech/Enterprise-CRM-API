from decimal import Decimal
from sqlalchemy import select
from app.database import SessionLocal
from app.core.security import hash_password
from app.models.entities import *
from app.services import create_default_pipeline

PASSWORD = "Password@123"


def main():
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.email == "admin@crm.example.com")):
            print("Seed data already exists")
            return
        users = {
            "admin": User(email="admin@crm.example.com", full_name="CRM Administrator", password_hash=hash_password(PASSWORD), platform_role=PlatformRole.super_admin),
            "org_admin": User(email="owner@crm.example.com", full_name="Organization Owner", password_hash=hash_password(PASSWORD)),
            "manager": User(email="manager@crm.example.com", full_name="Sales Manager", password_hash=hash_password(PASSWORD)),
            "sales": User(email="sales@crm.example.com", full_name="Sales Representative", password_hash=hash_password(PASSWORD)),
            "marketing": User(email="marketing@crm.example.com", full_name="Marketing Manager", password_hash=hash_password(PASSWORD)),
            "support": User(email="support@crm.example.com", full_name="Support Agent", password_hash=hash_password(PASSWORD)),
            "auditor": User(email="auditor@crm.example.com", full_name="CRM Auditor", password_hash=hash_password(PASSWORD)),
            "viewer": User(email="viewer@crm.example.com", full_name="Read Only Viewer", password_hash=hash_password(PASSWORD)),
        }
        db.add_all(users.values())
        org = Organization(name="MathTech CRM Demo", slug="mathtech-crm-demo", industry="Software", website="https://example.com")
        db.add(org)
        db.flush()
        roles = {
            "org_admin": OrgRole.org_admin,
            "manager": OrgRole.sales_manager,
            "sales": OrgRole.sales_rep,
            "marketing": OrgRole.marketing_manager,
            "support": OrgRole.support_agent,
            "auditor": OrgRole.auditor,
            "viewer": OrgRole.viewer,
        }
        for key, role in roles.items():
            db.add(Membership(organization_id=org.id, user_id=users[key].id, role=role, invited_by=users["org_admin"].id))
        pipeline = create_default_pipeline(db, org.id)
        stages = db.scalars(select(PipelineStage).where(PipelineStage.pipeline_id == pipeline.id).order_by(PipelineStage.position)).all()
        account = Account(organization_id=org.id, name="Acme Technologies", industry="Technology", website="https://acme.example.com", owner_id=users["sales"].id, annual_revenue=Decimal("25000000"), status="customer")
        db.add(account)
        db.flush()
        contact = Contact(organization_id=org.id, account_id=account.id, first_name="Aarav", last_name="Sharma", email="aarav@acme.example.com", job_title="CTO", owner_id=users["sales"].id, source="referral")
        product = Product(organization_id=org.id, sku="CRM-ENT-001", name="Enterprise CRM Subscription", unit_price=Decimal("120000"), tax_rate=Decimal("18"))
        opportunity = Opportunity(organization_id=org.id, account_id=account.id, name="Acme Annual CRM Contract", pipeline_id=pipeline.id, stage_id=stages[2].id, amount=Decimal("120000"), probability=stages[2].probability, owner_id=users["sales"].id)
        db.add_all([contact, product, opportunity])
        db.commit()
        print(f"Seed complete. Organization ID: {org.id}")
        print(f"All accounts use password: {PASSWORD}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
