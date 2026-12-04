# Architecture and design decisions

- **Source boundary:** 1C exports CSV UTF-8; demo generator provides the same schema.
- **Raw layer:** archive source deliveries and checksums in production.
- **Validation:** schema, dates, numeric parsing, operation type/sign checks, duplicate source keys and referential integrity.
- **Transform:** signed returns are retained; net demand and financial metrics include their effect.
- **Storage:** SQLAlchemy URL selects SQLite (local default) or PostgreSQL.
- **Serving:** Streamlit reads persisted tables; SQL examples document a star-schema target.
- **Reliability:** deterministic synthetic data, pytest and GitHub Actions.

## Production gaps
Add a staging schema, merge/upsert strategy, extraction watermark, batch ID, audit log, schema migrations, secret management, observability and PostgreSQL integration CI before production use.
