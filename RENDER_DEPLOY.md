# Deploy DevProductivity on Render with Neon

## Prepare credentials and data

1. Revoke the Gmail app password previously embedded in this guide in the Google account that issued it. Remove the old `MAIL_*` settings from Render and local environment files. Rotate any credentials reused from tracked examples or copied from repository history.
2. Generate a fresh JWT signing key and replace any existing value, including a value previously managed by the Blueprint if its exposure is uncertain. Users will need to log in again. Review existing admins, revoke access for unexpected accounts, and rotate the passwords of the previously seeded admin accounts. Disable the old demo user if it is unused or assign it a unique password. Review account and activity records for changes made using those credentials.
3. Create a Neon project or select the existing database and take a backup. If moving data from Render PostgreSQL, restore a logical backup into Neon, including the `alembic_version` table, and verify row counts and application data before switching traffic. Use a PostgreSQL role with access to the application schema and its migrations. For this single-service setup, use Neon's direct connection string and change `sslmode=require` to `sslmode=verify-full`. Keep `channel_binding=require` if Neon supplied it. [Neon TLS settings](https://neon.com/docs/connect/connect-securely)
4. Test the migration against a copy of any existing database. If the old application created tables with `create_all` and there is no Alembic revision, compare its schema and indexes to the initial revision before running `python -m alembic stamp 0cd83926588e`. Then run `python -m alembic upgrade head`. For an existing versioned database, run the upgrade directly. The legacy OTP migration invalidates outstanding codes issued before that migration. Schedule an upgrade window for an existing installation. Stop the old backend before migrating the OTP table or rotating the seeded passwords. Its startup routine resets those passwords. Complete the account review and rotation before directing users to the new backend.

## Render services

Use [the Blueprint](render.yaml) or enter the same settings in the Render Dashboard. Set the actual public HTTPS URLs once Render assigns them. Redeploy the static site after changing its API URL because Vite reads it at build time. The Blueprint disables automatic deploys. [Render Blueprint reference](https://render.com/docs/blueprint-spec)

| Setting | Backend | Frontend |
| --- | --- | --- |
| Service | Web Service, Python, Free | Static Site |
| Root directory | `backend` | `frontend` |
| Build command | `pip install -r requirements.txt` | `npm ci && npm run build` |
| Start command | `python -m alembic upgrade head && exec python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT --no-proxy-headers --no-access-log` | Managed by Render |
| Health check path | `/health` | Managed by Render |
| Publish directory | — | `./dist` |
| Rewrite | — | `/*` → `/index.html` |

Render Free runs migrations at service start because the pre-deploy command requires a paid web service. The backend health check returns HTTP 503 when its database check fails. Render Free may spin down on idle and delays the first request while it starts again. [Render deploy commands](https://render.com/docs/deploys) · [Render Free limits](https://render.com/docs/free)

### Backend environment

| Variable | Value or safe example |
| --- | --- |
| `APP_ENV` | `production` |
| `PYTHON_VERSION` | `3.11.17` |
| `RENDER_TRUST_EDGE_IP` | `true` for the Free Web Service with the start command above |
| `DATABASE_URL` | `postgresql://app_role:REPLACE_ME@ep-example.region.aws.neon.tech/appdb?sslmode=verify-full&channel_binding=require` |
| `JWT_SECRET_KEY` | Render-generated secret or output of `python -c 'import secrets; print(secrets.token_urlsafe(48))'` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` |
| `CORS_ALLOWED_ORIGINS` | `https://dashbord-frontend.onrender.com` or a comma-separated list of exact HTTPS origins |
| `AI_API_KEY` | Optional secret for AI features |
| `AI_API_BASE_URL` | Optional, defaults to `https://api.openai.com/v1` |
| `AI_MODEL` | Optional model name supported by the configured provider |

### Frontend environment

| Variable | Example |
| --- | --- |
| `NODE_VERSION` | `24.23.0` |
| `SKIP_INSTALL_DEPS` | `true` for Render to use the explicit `npm ci` step |
| `VITE_API_URL` | `https://dashbord-backend.onrender.com` |

## Provision accounts and reset passwords

Leave `RESEND_API_KEY` and `EMAIL_FROM` unset for an administrator-managed deployment. If the backend already has these variables, remove both in the Render Dashboard. Public registration and email-based password recovery are disabled. Existing users sign in with their email and password.

From a trusted workstation, install backend requirements and provide the same backend environment securely. Run these commands from `backend` using the confirmed Neon database. Render Free has no shell or one-off jobs. The management command prompts for passwords without echo and requires 16–64 characters. Generate each password independently using a password manager.

```sh
python -m alembic upgrade head
python -m app.database.seed seed-content
python -m app.database.seed create-admin --email owner@example.com
```

Run the content seed once for a fresh database. It supplies the initial catalog and learning content. On an existing database, use the rotation command with the email of each account you intend to retain.

```sh
python -m app.database.seed rotate-admin-password --email owner@example.com
```

The create command leaves an existing admin unchanged and refuses an existing regular-user email. The rotation command updates only the selected admin's password and invalidates their active tokens and outstanding recovery codes. Use an admin address you control. Accounts that should have no access can be deactivated through the authenticated admin UI.

In the web app, use **Admin → Users → Add New User** to create an account. To reset an existing account, open **Edit User**, enter a new password, and confirm the action with your own administrator password. The reset revokes the target account's active sessions and records the administrator and target account in the activity log. Verify the recipient's identity, share a temporary password through a secure channel, and have the user change it from their profile after signing in.

### Optional Resend setup

For deployments that want public signup and email recovery, verify a sending domain, create a domain-scoped sending key, and add both `RESEND_API_KEY` and `EMAIL_FROM` in the Render backend's environment settings. Use `accounts@notify.example.com` as the sender format with your own verified domain. Restart or redeploy the backend after changing environment values. [Resend domain verification](https://resend.com/docs/dashboard/domains/introduction)

## Verify after deployment

- Confirm that `/health` returns HTTP 200 and that the frontend loads a nested route directly. Check that requests use the actual backend HTTPS URL.
- Verify the expected frontend origin and Render's client IP forwarding in staging. The application uses one valid `CF-Connecting-IP` value from a private Render peer and ignores the forwarded address chain. Missing, malformed, or duplicate edge values fall back to the socket peer. This configuration relies on Render Free preventing direct private ingress. Disable `RENDER_TRUST_EDGE_IP` before moving to a topology where another service can reach the backend directly. [Render proxy behavior](https://render.com/articles/how-to-proxy-analytics-through-your-own-domain)
- With email disabled, verify that an administrator can provision an account and reset its password and that the user can then sign in.
- If email is enabled and sending is approved, verify registration and recovery with an inbox you control.
