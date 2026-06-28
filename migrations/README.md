# Migrations

This folder is reserved for Alembic migration files.

After installing Flask-Migrate, initialize the migration environment with:

```bash
flask db init
```

Then create the first revision with:

```bash
flask db migrate -m "initial schema"
```

And apply it with:

```bash
flask db upgrade
```