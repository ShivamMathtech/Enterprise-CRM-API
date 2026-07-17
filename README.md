# Enterprise CRM API

A production-oriented, multi-tenant Customer Relationship Management backend built with FastAPI, SQLAlchemy 2, PostgreSQL, Redis/Celery, Alembic and Pydantic 2.
![image](image.png)

## Major capabilities

- Multi-tenant organizations and organization-scoped RBAC
- Secure JWT access tokens and rotating refresh-token families
- Account lockout and refresh-token reuse detection
- Accounts, contacts, leads and lead conversion
- Custom sales pipelines and probability-based stages
- Opportunities, forecasting and closed-won/lost controls
- Activities, tasks, notes and tags
- Products and tax-aware quotations
- Marketing campaigns and engagement tracking
- Dashboards, funnel, forecast, source and activity reports
- Immutable audit trail
- PostgreSQL/SQLite, Docker Compose, Celery, CI, OpenAPI and Postman

## Roles

- `org_admin`
- `sales_manager`
- `sales_rep`
- `marketing_manager`
- `support_agent`
- `auditor`
- `viewer`
- Platform-level `super_admin`

## Local setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

For a simple local database, use:

```env
DATABASE_URL=sqlite:///./crm.db
REDIS_URL=
TRUSTED_HOSTS=localhost,127.0.0.1,testserver
```

Run:

```powershell
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload
```

Swagger: `http://127.0.0.1:8000/docs`

## Tenant header

Most CRM endpoints require the active tenant ID:

```http
X-Organization-ID: <organization-uuid>
Authorization: Bearer <access-token>
```

## Docker

```bash
cp .env.example .env
docker compose up --build
```

## Tests and generated contracts

```bash
pytest -q
python -m scripts.export_openapi
python -m scripts.export_postman
```

## Demo accounts

All seeded users use `Password@123`.

| Responsibility             | Email                       |
| -------------------------- | --------------------------- |
| Platform administrator     | `admin@crm.example.com`     |
| Organization administrator | `owner@crm.example.com`     |
| Sales manager              | `manager@crm.example.com`   |
| Sales representative       | `sales@crm.example.com`     |
| Marketing manager          | `marketing@crm.example.com` |
| Support agent              | `support@crm.example.com`   |
| Auditor                    | `auditor@crm.example.com`   |
| Viewer                     | `viewer@crm.example.com`    |

The seed command prints the organization ID required by tenant-scoped requests.

## Production notes

Before real production use, connect a managed PostgreSQL instance, managed Redis, an email provider, centralized logging, secrets management, backups, SSO/OIDC, rate limiting and monitoring. Review `SECURITY.md` and `ARCHITECTURE.md`.
