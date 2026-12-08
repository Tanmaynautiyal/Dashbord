# Developer Productivity Dashboard Backend

## Local development

```sh
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload
```

Fresh local SQLite databases initialize the schema and catalog automatically. Email is optional. With `RESEND_API_KEY` and `EMAIL_FROM` unset, administrators manage account creation and password resets in **Admin → Users**. To enable self-service registration and recovery, configure both Resend settings with a verified sender. The regression tests use mocked email. To create a local admin, use `python -m app.database.seed create-admin --email owner@example.com` after initialization. Use a generated `JWT_SECRET_KEY` if you need local sessions to persist across server restarts.

For PostgreSQL, run `python -m alembic upgrade head` before startup. For older local databases created by `create_all` without Alembic, follow the backup and schema verification steps in [the deployment guide](../RENDER_DEPLOY.md).

## Run tests

```sh
pip install pytest
python -m pytest -q
```

The suite uses temporary databases and mocked email delivery. See [the Render and Neon deployment guide](../RENDER_DEPLOY.md) for production environment variables, credential rotation and database migration steps.
