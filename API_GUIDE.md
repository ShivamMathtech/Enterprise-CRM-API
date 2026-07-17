# API Integration Guide

## Authentication

```http
POST /api/v1/auth/login
Content-Type: application/json

{"email":"sales@crm.example.com","password":"Password@123"}
```

Use the returned access token:

```http
Authorization: Bearer <access_token>
X-Organization-ID: <organization_id>
```

## Core workflow

1. Create or select an organization.
2. Add organization members and teams.
3. Create accounts and contacts.
4. Capture leads and assign owners.
5. Convert qualified leads into account/contact/opportunity records.
6. Move opportunities through pipeline stages.
7. Log activities, tasks and notes.
8. Create products and quotations.
9. Run marketing campaigns and track engagement.
10. Read dashboards, forecasts and audit logs.

## Important business rules

- All CRM data is tenant-scoped.
- A pipeline stage must belong to the opportunity pipeline.
- A closed-lost stage requires a lost reason.
- Converted leads are retained for traceability.
- Quote status transitions are controlled.
- Quote totals are calculated server-side.
- Opted-out contacts cannot be added to campaigns.
- Sales representatives cannot modify records owned by another representative.

The complete machine-readable contract is available in `openapi.json` and `postman_collection.json`.
