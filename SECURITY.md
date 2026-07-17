# Security Guide

## Implemented controls

- Argon2 password hashing
- Short-lived JWT access tokens
- Rotating refresh tokens
- Refresh-token family revocation after reuse
- Account lockout after repeated invalid logins
- Multi-tenant membership checks
- Organization-level role authorization
- Ownership protection for sales representatives
- Trusted-host and CORS middleware
- Security response headers
- Request IDs
- Standard validation errors
- Audit logging

## Required production controls

- Store secrets in a cloud secret manager.
- Use TLS at the load balancer and database.
- Replace demonstration credentials immediately.
- Add email verification, MFA and SSO/OIDC.
- Use Redis-backed rate limits for login, refresh and exports.
- Add database encryption and field-level encryption for sensitive data.
- Implement retention, legal hold, consent and deletion policies.
- Use malware scanning for future file imports.
- Centralize logs and alert on suspicious token and export activity.
- Run dependency, container and SAST scans in CI.
- Back up PostgreSQL and test restoration regularly.

Never commit `.env`, access tokens or database credentials.
