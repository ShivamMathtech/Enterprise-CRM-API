# Architecture

## Style

This project is a modular monolith. Domain modules share one transactional database while remaining separated by API boundaries:

- Identity and access
- Organizations and teams
- CRM core
- Sales pipeline and revenue
- Engagement and campaigns
- Reporting and audit

This design is appropriate for an early enterprise product because it keeps transactions simple while preserving a migration path to services.

## Request flow

1. FastAPI validates the request with Pydantic.
2. JWT middleware resolves the authenticated user.
3. `X-Organization-ID` resolves an active membership.
4. Role dependencies enforce organization permissions.
5. SQLAlchemy performs tenant-scoped reads and writes.
6. Business services validate ownership, pipeline state and quote totals.
7. An audit event is recorded in the same transaction.

## Data isolation

Every CRM domain table contains `organization_id`. Routes never accept unscoped ORM objects. The `organization_context` dependency and `get_org_entity` helper enforce tenant isolation.

## Scaling path

- Add PostgreSQL read replicas for analytics.
- Move reporting to a warehouse through change-data capture.
- Add OpenSearch for high-volume account/contact search.
- Use Redis for distributed rate limiting and caching.
- Publish audit/outbox events to Kafka when integrations grow.
- Split campaign delivery, notifications and analytics into workers.
