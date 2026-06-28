# CareerExposureNetwork
IT391 python project
Render website hosting
Flask Backend communication
Postgres database
argon2 password encryption
SQLAlchemy
Flask-Migrate / Alembic
Docker
SMTPlib emails
datetime audit log

## Database Setup Outline

- `config.py` for environment-based database URLs
- `extensions.py` for shared Flask-SQLAlchemy and Flask-Migrate objects
- `db_manager.py` for initialization, connection checks, and table helpers
- `models.py` for ORM table definitions
- `migrations/` for Alembic revision files

## Initial Tables

- `users`
- `verification_records`
- `organization_profiles`
- `professional_profiles`

## Database Notes

- SQLite is the default local development database.
- PostgreSQL is the production target.
- Alembic is used so schema changes are tracked as versioned migration files instead of being recreated manually.