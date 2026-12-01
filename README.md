# מרכז פרט

The local v1 is a Hebrew request workspace. React, TypeScript, Vite, and Ant Design serve the admin screen and chat simulator. One FastAPI process runs the deterministic conversation and PostgreSQL stores the application data.

## Start locally

Install Docker with Compose, Python 3.11 or later, and Node 22.12 or later. If `.env` is missing, copy `.env.example` to `.env`. Set unique URL-safe passwords for the migration role, runtime role, and seeded admin. The migration URL password must match `POSTGRES_PASSWORD`. Set `SIMULATOR_ENABLED=true` for the local demo.

From the repository root:

```sh
docker compose up -d --wait db
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
alembic upgrade head
python -m app.seed
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open the [dashboard](http://127.0.0.1:5173/) and sign in with the configured admin credentials. The dashboard links to filtered [incoming requests](http://127.0.0.1:5173/requests). Open the [chat simulator](http://127.0.0.1:5173/simulator), select the synthetic phone for נועה לוי, choose a published event type, and submit a free-text request of up to 2,000 characters. Open or refresh the incoming requests list, open the request, fill in the event form, and select בטיפול to approve the request. The drawer shows the status history. Return to chat and choose בדיקת פנייה קיימת.

Use the exact loopback origin configured in `.env`. Changing simulator mode requires a backend restart. The seed command is safe to repeat and preserves the admin's existing password. The Compose volume survives a normal stop or restart.

## Verification

Run `pytest` from `backend/` with PostgreSQL running and the development dependencies installed. The suite creates isolated temporary PostgreSQL databases using the migration role and runs the app queries with the runtime role. Run `npm run build` from `frontend/` to check TypeScript and build the bundle.

## Data and permissions

The runtime role has insert and read access to audit records. The request mutation and audit event share a transaction. A partial unique index enforces one active request per person and event type, including on reopening. A durable confirmation ID makes chat retries safe. The conversation pins the published form version when the user selects an event type.

Requesters can see requests submitted by their linked account. Administrators use a separate cookie-backed session. Browser mutations verify the origin and a session-bound CSRF token. The simulator deliberately allows selecting seeded synthetic identities and is intended for loopback use. Set `COOKIE_SECURE=true` when serving over HTTPS.

## Workspace pages

- [Dashboard](http://127.0.0.1:5173/) shows counts by status and event type, requests waiting for information, and the oldest active requests. Open a count to drill into the incoming requests list.
- [Incoming requests](http://127.0.0.1:5173/requests) supports search, status and event-type filters, admin submission, and status history.
- [People](http://127.0.0.1:5173/people) supports adding and editing people.
- [Event types](http://127.0.0.1:5173/event-types) supports drafts, preview, publishing a new version, and an active/inactive toggle. Deleting an event type hides it and can optionally hide its linked requests. Existing requests and in-progress chats keep the original form definition.
- [Audit logs](http://127.0.0.1:5173/audit) supports combined filters by acting user, event type, and inclusive Jerusalem calendar dates.
- [Workspace settings](http://127.0.0.1:5173/manage) lets admins set a display name and a PNG or JPEG logo for the sidebar.

Local branding uploads are saved in the Git-ignored `.local/branding/` directory. PostgreSQL stores the display name and current file key. Back up that directory alongside PostgreSQL if you want to keep the logo. Set `BRANDING_DIR` to an absolute local path to override the default. Replacing or removing a logo updates the active reference. Older files remain in the directory.

## Translations

Edit `locales/he.yml` to change Hebrew labels, validation messages, or chat text. Both the frontend and API read this catalog by key. Use named placeholders such as `{reference}` or `{limit}` for dynamic values. Restart FastAPI after editing the catalog. Vite reloads the frontend when the file changes.

The catalog also provides the initial Hebrew demo labels. Editing those keys changes future seed data. Existing events, forms, and user-entered content are stored in PostgreSQL.

## Public deployment

The target public address is `https://prat-center.pages.dev`, subject to the Cloudflare project name being available. Cloudflare serves the frontend and proxies only `/api/*` to Render so the browser uses same-origin session cookies. The required project configuration is in [render.yaml](render.yaml) and [the Pages Function](frontend/functions/api/[[path]].js).

1. Push the project to a Git repository connected to Render and Cloudflare. Keep `.env`, credentials, and local uploads out of Git.
2. Create a **Neon Free** project. Set Render's `MIGRATION_DATABASE_URL` to its direct PostgreSQL owner URL with TLS. Set `DATABASE_URL` to the same database with username `prat_runtime` and a separate generated password. The startup migration creates or configures that runtime role. Leave the database on the Free plan.
3. On **Render**, import `render.yaml` as a Blueprint using the Free web service plan. Set a production admin password of at least 12 characters. Use the actual Pages HTTPS origin as `APP_ORIGIN`. Render Free can sleep after inactivity and its filesystem is ephemeral. The Blueprint enables `BRANDING_IN_DATABASE=true` so hosted logos, up to 1 MB each, are stored in Neon. Keep Render's workspace spend limit at zero if available for your account.
4. On **Cloudflare Pages**, create `prat-center`. Set root directory `frontend`, build command `npm ci && npm run build`, output directory `dist`, Node 22, and optionally set `RENDER_ORIGIN` to the exact HTTPS `.onrender.com` origin. `prat-center.pages.dev` defaults to `https://prat-center.onrender.com`. Other hostnames need the variable. Deploy the Pages Function with the frontend. Verify that `/api/health` returns `{"ok":true}` through the Pages address. Set `APP_ORIGIN` on Render to the actual Pages domain if Cloudflare assigned a different one.
5. In **Resend Free**, verify the sending domain and set `EMAIL_FROM` plus a restricted sending key in `RESEND_API_KEY` on Render. Use a dedicated Resend account for this application so external sends do not consume its allowance. Users can then register at `/signup`, verify their email, and wait for approval in **ניהול סביבת העבודה → משתמשים והרשאות**.
6. In **Meta WhatsApp Cloud API**, configure the business phone's ID, Graph API version, access token, app secret, and a generated webhook verification token through the `WA_*` Render variables. Set `WA_BILLING_TIMEZONE` to the Messaging account billing timezone. Subscribe to `messages` at `https://<render-host>.onrender.com/api/whatsapp/webhook` with the same verification token. Link approved phone numbers to people in **אנשים**, and set the alert recipient in **ניהול סביבת העבודה → מכסות והתראות**.

The bot only sends text replies inside the customer-service window. It reserves up to **950 send attempts** per calendar month before pausing automatic replies. It attempts one quota alert per month when the email recipient and provider are configured and a mail slot is available. Signup emails share the same counters, including an alert slot held back from routine mail. Absolute caps are **95 email send attempts per UTC day** and **2,850 per UTC month**. Reservations remain counted after ambiguous delivery failures to guard against charges. Use a dedicated Meta number for this app so other sends do not bypass its counters. Free services may cold-start and their uptime is best effort.

Viewer accounts can read the workspace. Creator accounts can also open requests. Administrative approval, status changes, deletions, audit logs, phone links, and delivery settings require an administrator.
