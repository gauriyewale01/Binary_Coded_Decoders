# AEGIS — AWS integration plan (Winter Hack 2026)

This ZIP runs in **demo mode** by default. The AWS services below are the intended production integrations; demo mode does not contact AWS.

## Services

1. **Amazon Cognito** — sign-up/sign-in, email/phone verification, MFA, and JWT identity claims. Store approved department, department role, and organization identifiers as trusted custom claims/groups. Do not trust a role submitted by the browser.
2. **Amazon S3** — store identity/authorization documents and incident media in private buckets. The frontend must request a short-lived pre-signed upload URL from the backend. Never embed AWS access keys or secret keys in a Vite `.env` file.
3. **Amazon Location Service** — provide managed map tiles/styles and geocoding/routing for incident and relief-centre maps. Configure the MapLibre style URL only after creating an appropriately restricted API key.
4. **Amazon SNS** — backend-triggered SMS/email notifications for verification decisions and emergency status updates. Do not send messages directly from the browser using AWS credentials.
5. **AWS Lambda + API Gateway** — backend endpoints for registration, approval/rejection, role assignment, audit events, and pre-signed S3 uploads. Each endpoint must verify Cognito JWT claims and enforce the hierarchy server-side.
6. **Amazon DynamoDB or Amazon RDS** — persist users, organization/team hierarchy, verification requests, approval history, and audit logs. Choose one database based on the final backend design.

## Approval rules

- Department Head → approved by authorized Admin.
- Team Head / Coordinator / Representative → approved by the Department Head.
- Team Member / Staff / Personnel → approved by the Team Head / Coordinator / Representative.
- Admin levels → approved by the authority directly above them.

The local demo stores sample accounts and requests in browser localStorage. This is only a UI/workflow prototype, not production authentication or authorization. Production approvals must be enforced by the API and recorded with reviewer identity, timestamp, decision, and audit trail.

## Configure demo

Copy `.env.example` to `.env` and keep `VITE_DATA_MODE=demo` and `VITE_AUTH_MODE=demo` for local testing.
