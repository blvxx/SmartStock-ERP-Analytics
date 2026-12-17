# Security Policy

## Scope

SmartStock ERP Analytics is a local engineering demo. It processes CSV exports and stores data in SQLite or PostgreSQL. It does not provide a production 1C connector or a hosted multi-tenant service.

## Protect data and credentials

- Use synthetic data for issues, tests and public demonstrations.
- Never commit production ERP exports, customer or employee data, taxpayer identifiers, database dumps, passwords, API keys or populated `.env` files.
- Keep `DATABASE_URL` and database credentials outside source control.
- Treat imported CSV files and archived raw payloads as untrusted input.
- Redact sensitive source fields from logs and issue attachments.

## Reporting a vulnerability

Please do not publish an exploitable vulnerability before the maintainer has had an opportunity to investigate it.

Use GitHub's private vulnerability reporting feature for this repository when it is available. Otherwise, contact the maintainer through the GitHub profile: https://github.com/blvxx.

Include the affected commit or file, impact, prerequisites, a minimal reproduction and a suggested mitigation where possible. Use synthetic data in the reproduction and redact all secrets and private records.

## Response expectations

This is a portfolio project maintained on a best-effort basis; no response-time SLA is promised. Reports will be assessed for reproducibility, impact and a safe remediation path.
