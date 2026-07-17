from tests.conftest import login


def headers(access_token, org_id):
    return {"Authorization": f"Bearer {access_token}", "X-Organization-ID": org_id}


def test_enterprise_crm_lifecycle(client):
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@test.example.com",
            "full_name": "Owner",
            "password": "Password@123",
            "organization_name": "Test CRM",
            "organization_slug": "test-crm",
            "industry": "Technology",
        },
    )
    assert registered.status_code == 201, registered.text
    tokens = registered.json()
    orgs = client.get("/api/v1/organizations", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert orgs.status_code == 200, orgs.text
    org_id = orgs.json()[0]["id"]
    admin_headers = headers(tokens["access_token"], org_id)

    member = client.post(
        f"/api/v1/organizations/{org_id}/members",
        headers=admin_headers,
        json={"email": "sales@test.example.com", "full_name": "Sales Rep", "password": "Password@123", "role": "sales_rep"},
    )
    assert member.status_code == 201, member.text
    sales_user_id = member.json()["user_id"]
    sales_tokens = login(client, "sales@test.example.com")
    sales_headers = headers(sales_tokens["access_token"], org_id)

    account = client.post("/api/v1/accounts", headers=sales_headers, json={"name": "Acme Corp", "industry": "Software", "owner_id": sales_user_id, "annual_revenue": "5000000"})
    assert account.status_code == 201, account.text
    account_id = account.json()["id"]

    contact = client.post("/api/v1/contacts", headers=sales_headers, json={"account_id": account_id, "first_name": "Aarav", "last_name": "Sharma", "email": "aarav@acme.example.com", "owner_id": sales_user_id, "source": "website"})
    assert contact.status_code == 201, contact.text
    contact_id = contact.json()["id"]

    lead = client.post("/api/v1/leads", headers=sales_headers, json={"first_name": "Neha", "last_name": "Verma", "company": "Nova Labs", "email": "neha@nova.example.com", "source": "webinar", "estimated_value": "250000", "owner_id": sales_user_id})
    assert lead.status_code == 201, lead.text
    lead_id = lead.json()["id"]

    pipelines = client.get("/api/v1/pipelines", headers=sales_headers)
    assert pipelines.status_code == 200
    pipeline_id = pipelines.json()[0]["id"]
    stages = client.get(f"/api/v1/pipelines/{pipeline_id}/stages", headers=sales_headers)
    assert stages.status_code == 200
    stage_rows = stages.json()

    converted = client.post(
        f"/api/v1/leads/{lead_id}/convert",
        headers=sales_headers,
        json={"create_account": True, "create_opportunity": True, "amount": "250000", "pipeline_id": pipeline_id, "stage_id": stage_rows[0]["id"]},
    )
    assert converted.status_code == 200, converted.text
    opportunity_id = converted.json()["opportunity_id"]

    moved = client.post(f"/api/v1/opportunities/{opportunity_id}/move", headers=sales_headers, json={"stage_id": stage_rows[-2]["id"]})
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "won"

    product = client.post("/api/v1/products", headers=admin_headers, json={"sku": "CRM-001", "name": "CRM Enterprise Plan", "unit_price": "100000", "tax_rate": "18", "is_active": True})
    assert product.status_code == 201, product.text

    quote = client.post(
        "/api/v1/quotes",
        headers=sales_headers,
        json={
            "account_id": account_id,
            "contact_id": contact_id,
            "currency": "INR",
            "items": [{"product_id": product.json()["id"], "description": "CRM Enterprise Plan", "quantity": "2", "unit_price": "100000", "discount_percent": "10", "tax_rate": "18"}],
        },
    )
    assert quote.status_code == 201, quote.text
    assert quote.json()["total_amount"] == "212400.00"
    quote_id = quote.json()["id"]
    assert client.post(f"/api/v1/quotes/{quote_id}/status", headers=sales_headers, json={"status": "sent"}).status_code == 200
    assert client.post(f"/api/v1/quotes/{quote_id}/status", headers=sales_headers, json={"status": "accepted"}).status_code == 200

    activity = client.post("/api/v1/activities", headers=sales_headers, json={"activity_type": "meeting", "subject": "Discovery call", "related_type": "account", "related_id": account_id})
    assert activity.status_code == 201, activity.text
    task = client.post("/api/v1/tasks", headers=sales_headers, json={"title": "Send proposal", "priority": "high", "assigned_to": sales_user_id, "related_type": "account", "related_id": account_id})
    assert task.status_code == 201, task.text
    assert client.post(f"/api/v1/tasks/{task.json()['id']}/complete", headers=sales_headers).status_code == 200
    note = client.post("/api/v1/notes", headers=sales_headers, json={"body": "Customer prefers annual billing", "related_type": "account", "related_id": account_id, "is_pinned": True})
    assert note.status_code == 201, note.text

    tag = client.post("/api/v1/tags", headers=admin_headers, json={"name": "Enterprise", "color": "#2563eb"})
    assert tag.status_code == 201, tag.text
    assert client.post(f"/api/v1/tags/{tag.json()['id']}/attach", headers=sales_headers, json={"entity_type": "account", "entity_id": account_id}).status_code == 200

    marketing = client.post(
        f"/api/v1/organizations/{org_id}/members",
        headers=admin_headers,
        json={"email": "marketing@test.example.com", "full_name": "Marketing", "password": "Password@123", "role": "marketing_manager"},
    )
    assert marketing.status_code == 201, marketing.text
    marketing_tokens = login(client, "marketing@test.example.com")
    marketing_headers = headers(marketing_tokens["access_token"], org_id)
    campaign = client.post("/api/v1/campaigns", headers=marketing_headers, json={"name": "Enterprise Launch", "channel": "email", "budget": "50000"})
    assert campaign.status_code == 201, campaign.text
    campaign_id = campaign.json()["id"]
    campaign_member = client.post(f"/api/v1/campaigns/{campaign_id}/members", headers=marketing_headers, json={"contact_id": contact_id})
    assert campaign_member.status_code == 201, campaign_member.text
    assert client.post(f"/api/v1/campaigns/{campaign_id}/launch", headers=marketing_headers).status_code == 200
    assert client.post(f"/api/v1/campaigns/{campaign_id}/members/{campaign_member.json()['id']}/status", headers=marketing_headers, json={"status": "opened"}).status_code == 200

    dashboard = client.get("/api/v1/reports/dashboard", headers=admin_headers)
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["accounts"] >= 2
    assert client.get("/api/v1/reports/sales-funnel", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/reports/campaign-performance", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/reports/audit-logs", headers=admin_headers).status_code == 200


def test_refresh_rotation_and_reuse_detection(client):
    register = client.post(
        "/api/v1/auth/register",
        json={"email": "rotation@test.example.com", "full_name": "Rotation", "password": "Password@123", "organization_name": "Rotation CRM", "organization_slug": "rotation-crm"},
    )
    assert register.status_code == 201
    first_refresh = register.json()["refresh_token"]
    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert rotated.status_code == 200, rotated.text
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert reused.status_code == 401
    family_revoked = client.post("/api/v1/auth/refresh", json={"refresh_token": rotated.json()["refresh_token"]})
    assert family_revoked.status_code == 401
