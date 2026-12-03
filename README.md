# BIRGE — SDU student community

HTML/CSS/JavaScript frontend with a FastAPI backend. Lost & Found, Däm,
SkillQos and Ishimде use PostgreSQL through SQLAlchemy. The API is available
in Swagger, and the frontend requires no build step. Source files use UTF-8.

## Live Application

*Pending final cloud account deployment (do not hardcode unverified URLs). Replace with the actual URLs once deployed to Neon, Render, and Vercel:*

- **Frontend (Vercel):** *Pending Vercel deployment*
- **Backend (Render):** *Pending Render deployment*
- **API Documentation (Swagger):** *Pending Render deployment (`/docs`)*
- **Health Check:** *Pending Render deployment (`/health`)*

## Production Architecture (Vercel + Render + Neon)

- **Frontend — Vercel (Hobby / Free):** Serves the existing static HTML/CSS/JS frontend (`frontend/`) and static assets (`static/`) directly from the repository root via `vercel.json` rewrites, keeping relative API calls (`/auth/*`, `/food`, `/lost-items`, `/skills`, `/confessions`, `/uploads/*`, `/health`) routed seamlessly to the Render backend.
- **Backend — Render Web Service (Free):** Runs FastAPI with Uvicorn (`alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`) configured via `render.yaml`, with health checks at `GET /health`, configurable `CORS_ORIGINS`, and `Cache-Control: no-store` on authenticated responses.
- **Database — Neon PostgreSQL (Free):** Serverless PostgreSQL connected via `DATABASE_URL` with `psycopg` v3 and automatic `sslmode=require` + `pool_pre_ping` / `pool_recycle=300` for serverless scale-to-zero recovery.
- **Persistent Image Storage:** Lost & Found uploaded images (validated JPG/JPEG/PNG/WebP, max 5 MB each, max 5 per post) are stored as binary data in PostgreSQL (`lost_item_images`, migration `0003`) and served from `GET /uploads/lost_items/{filename}`, so uploads survive Render free-tier restarts and redeploys without paid object storage.

### Deployment Steps

1. **Neon PostgreSQL (`https://console.neon.tech`):**
   - Create a free PostgreSQL project (`birge`) and copy the pooled connection string (`postgresql://...?sslmode=require`).
2. **Render Backend (`https://dashboard.render.com`):**
   - Create a **Web Service** (or **Blueprint** using `render.yaml`) connected to `https://github.com/A1BAR7/Web-project-BIRGE`.
   - Root Directory: `.` | Runtime: Python (`3.12.7`) | Plan: Free
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Health Check Path: `/health`
   - Environment Variables: `DATABASE_URL` (Neon connection string), `SECRET_KEY` (random >= 32 chars), `JWT_ALGORITHM=HS256`, `ACCESS_TOKEN_EXPIRE_MINUTES=30`, `CORS_ORIGINS` (your Vercel URL, e.g. `https://birge.vercel.app`).
   - Verify `https://<your-render-service>.onrender.com/health` returns `{"status":"ok"}`.
3. **Vercel Frontend (`https://vercel.com/new`):**
   - If your Render backend URL differs from `https://birge-backend.onrender.com`, update the destination URL in `vercel.json` first and push.
   - Import `https://github.com/A1BAR7/Web-project-BIRGE` with Root Directory `.`, Framework Preset `Other`, empty Build Command, and empty Output Directory.
   - Deploy and verify the public Vercel URL loads Däm, Lost & Found, SkillQos, Ishimде, registration, login, and image uploads.

## Installation and startup

### Quick start on Windows

With Python 3.12 or a current Python 3.10/3.11 patch release installed, double-click
`start.bat`. It creates `.venv` if needed, checks dependencies, runs migrations,
starts the API, and opens the site. The first run without a configured
`DATABASE_URL` downloads PostgreSQL for Windows x64 and initializes a local
database on `127.0.0.1:55432`. Keep `.birge-local/` to retain this database.
Closing the window stops the API. The local PostgreSQL process stays available
for the next launch. A `DATABASE_URL` in the environment or `.env` uses your
existing database instead. Run `start.bat --no-browser` to start from a terminal
without opening a browser. If port 8000 is busy, the launcher chooses a free port
and prints the URLs for the site and Swagger.

### Manual setup

Use Python 3.10+ and a running PostgreSQL server. In `psql`, connect as a
PostgreSQL administrator and create a local role and database:

```sql
CREATE ROLE birge LOGIN;
\password birge
CREATE DATABASE birge OWNER birge;
```

From the project directory:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `SECRET_KEY` in `.env` (see Authentication below) and `DATABASE_URL` to
`postgresql+psycopg://birge:<password>@localhost:5432/birge`. URL-encode
reserved characters in the password. A `DATABASE_URL` set in the environment
takes precedence over `.env`.

```powershell
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --reload
```

On macOS/Linux use `.venv/bin/python` instead of `.venv\Scripts\python`.
Use `cp .env.example .env` to create the local environment file.

Run `alembic upgrade head` after pulling schema changes. The initial migration
creates all tables and inserts the ten original menu items with their existing
IDs and photo credits. Subsequent edits and deletions persist across restarts.

- Website: http://127.0.0.1:8000/app/
- Swagger UI: http://127.0.0.1:8000/docs
- OpenAPI: http://127.0.0.1:8000/openapi.json

Open the website through FastAPI. Local file/Live Server previews still target
`http://127.0.0.1:8000` for API calls. Fonts and menu images are bundled; startup
does not download assets. Swagger retains its standard CDN-based UI.

## Lost & Found

Existing JSON CRUD and resolve endpoints at `/lost-items` are preserved.
Responses include `images: [{id, url}]`. Announcements without photos return an
empty list.

- `POST /lost-items/{item_id}/images` (Bearer token, owner only): multipart form with repeated
  `files` fields; returns the updated announcement with **201**.
- `DELETE /lost-items/{item_id}/images/{image_id}` (owner or admin): **204**.
- Deleting an announcement also removes its uploaded images.

Five images per announcement, each at most **5 × 1024 × 1024 bytes**. JPG/JPEG,
PNG and WebP are supported. Pillow verifies and decodes content; extension and
MIME must match. Invalid formats/content/counts return **422**, oversized files
**413**, ownership violations **403**, missing records/images **404**. A 20-megapixel
limit bounds decoding memory. Batches validate atomically before committing. UUID
filenames ignore user paths. Images are persisted in PostgreSQL (`lost_item_images`)
and served from `/uploads/lost_items/{filename}` so they survive ephemeral host restarts.

The frontend provides drag/drop, selection, previews, removal before upload,
image counters, validation/loading, galleries, enlarged previews, adding photos
to existing announcements, and confirmation before owner deletions.

## Däm

| Method | Path | Result |
| --- | --- | --- |
| GET | `/food` | List/filter, 200/422 |
| GET | `/food/{food_id}` | Details, 200/404 |
| POST | `/food` | Create, 201/422 |
| PATCH | `/food/{food_id}` | Partial update, 200/404/422 |
| DELETE | `/food/{food_id}` | Delete, 204/404 |

Combine `canteen`, `category`, `search`, `min_price` and `max_price`. Canteen and
category match case-insensitively; search matches the food name. Price bounds
are inclusive and nonnegative; reversed bounds return 422. Example:

```text
/food?canteen=Injoo&category=Main%20Course&search=лағман&max_price=1600
```

Fields: `id`, `name`, `description`, positive finite `price`, `currency` (`KZT`),
`category`, `canteen`, `image_url`, `available`, UTC `created_at`, plus
`image_kind`, `image_alt`, `image_credit`, `image_source` for provenance.
PATCH supports availability changes. Explicit nulls, unknown fields and empty
or whitespace names/categories/canteens are rejected. Image URLs reference
existing local `/static/images/food/` assets. Shared menu assets are retained
when a food record is deleted or its image changes. Duplicate names are allowed;
no artificial uniqueness/409 business rule was introduced. Existing resolve,
like and SkillQos conflicts retain their 409 responses.

`app/menu.py` contains exactly the ten supplied dishes, portions, prices and
canteens. No extra two dishes were invented. Extend this list and provide image
assets/provenance when additional dishes are supplied. Frontend cards fetch
from `/food`, with API search/filtering, local price sorting, availability,
details, loading skeletons, empty/error/retry states and clear filters.

## Authentication and authorization

Set in `.env` (see `.env.example`): `SECRET_KEY` (**required**, >= 32 random
characters; generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`),
`JWT_ALGORITHM` (HS256 by default) and `ACCESS_TOKEN_EXPIRE_MINUTES` (30 by default).
`start.bat` generates a persistent key in `.birge-local/secret_key` when none is set.
Run `alembic upgrade head` to create the `users` table.

| Endpoint | Access |
| --- | --- |
| `POST /auth/register` | public; always creates role `user`; 201 / 409 duplicate / 422 |
| `POST /auth/login` | public; form fields `username` (email **or** username) + `password`; returns `access_token` |
| `GET /auth/me` | any active user |
| `GET /users`, `PATCH /users/{id}` | admin only (role / `is_active`; admins cannot demote themselves) |
| `GET /food`, `GET /food/{id}`, `GET /lost-items`, `GET /lost-items/{id}` | **public** |
| `POST/PATCH/DELETE /food` | admin only |
| `/lost-items` create, edit, resolve, upload | logged-in; edit/resolve/upload owner only; delete (item/image) owner or admin |
| `/skills/**`, `/confessions/**` (including reads) | logged-in; skills/requests owner only (admin may delete skills); confessions edit author only (admin may delete) |

Passwords are hashed with Argon2id. Emails and usernames are stored lowercase and
are unique. Tokens carry only `sub` (user id), `iat`, `exp`; the role and active
flag are read from the database on every request, so deactivation and role changes
apply immediately. Failures: 401 missing/invalid/expired token, 403 inactive user,
wrong role or not the owner.

Create the first administrator (registration never grants admin):

```powershell
.venv\Scripts\python scripts/create_admin.py admin@sdu.edu.kz admin
```

Swagger: open `/docs`, call `POST /auth/register`, press **Authorize** and enter
the email/username and password (the token is attached to every request), then
try `GET /auth/me`, `POST /skills` or `POST /lost-items`. Postman: `POST /auth/login`
with body type `x-www-form-urlencoded` (`username`, `password`), then send
`Authorization: Bearer <access_token>` (or Auth tab -> Bearer Token).

## Existing workflows and storage

SkillQos retains creation, filtering, applications and owner accept/reject.
Ishimде retains anonymous posts and like/unlike. Register two accounts: create a skill
with one and apply from the other; the owner decides on the request in the site.

Owner/author/applicant IDs are now the authenticated user's id taken from the
JWT; clients can no longer supply them (see Authentication).

PostgreSQL persists announcements, image metadata, skills, applications,
confessions, likes and menu items. Announcements own images, skills own
applications, and confessions own likes. Foreign keys cascade row deletion,
and database constraints enforce one pending application per applicant per skill
and one like per user per confession. Actor IDs remain numeric demo identifiers.

Back up the database and `uploads/lost_items/` together. Workers serving the same
database must share that upload directory. Upload files and database metadata
use separate storage, so an interruption during a file operation can require
reconciliation. Assignment 5 kept announcements in memory, so there are no
stored announcement rows to import from that version.

## Typography and images

Local variable **Noto Sans** with Cyrillic Extended is primary, with Segoe UI,
Arial and system sans-serif fallbacks. It applies to navigation, cards, forms,
controls and dialogs. The actual TTF character map was checked against:

> Қазақша мәтін: Әдемі ғимарат, жаңа мүмкіндік, оқу және білім.
> Ә ә, Ғ ғ, Қ қ, Ң ң, Ө ө, Ұ ұ, Ү ү, Һ һ, І і.

Its SIL Open Font License is in `static/fonts/OFL.txt`.

Ten photographs supplied in `Photo/` are copied unchanged to local JPG assets.
The user confirmed matching by filename despite differences in pictured contents,
advertised prices, and portions. Menu data remains unchanged; the UI explains this.
`Photo/Logo.jpg` is used in the sidebar, page header and favicon, with preserved proportions.

| Menu dish | Supplied source |
| --- | --- |
| Супер комбо 3 | супер комбо3.jpg |
| Комбо 2 | комбо2.jpg |
| Пицца Маргарита | маргарита.jpg |
| Пицца Пепперони | пепперони.jpg |
| Пиде тауық етімен | пиде.jpg |
| Хот-дог | хот-дог.jpg |
| Капсалон | капсолон.jpg |
| Гуйру лағман | гуйру.jpg |
| Суйру лағман | Суйру.jpg |
| Сет SDU | сет SDU.jpg |

All ten dishes have a supplied photo. Cards use a responsive 4:3 cover with
`object-fit: cover`; an unavailable image falls back to a labeled placeholder.
Sources are recorded in `static/images/food/credits.json`. Older representative
WebP assets remain available for API compatibility with their original attribution.
Do not run `scripts/fetch_assets.py` to replace this supplied-photo manifest.

## Automated verification

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python scripts/verify_assets.py
```

By default, tests run Alembic against temporary SQLite files with foreign keys
enabled. To run the same API suite against PostgreSQL, set `TEST_DATABASE_URL`
to a dedicated test database using the same URL format as `DATABASE_URL`.
The test role needs permission to create schemas. Tests create and drop a
temporary schema per test and use temporary directories for uploads.

### Test the frontend manually

0. Click the profile button in the sidebar to register/sign in; Lost & Found and Däm
   browsing work without it, publishing, SkillQos and Ishimде need it.
1. Open `/app/`, select Däm, and confirm ten cards with the correct menu,
   prices, canteens and corresponding supplied photos.
2. Combine canteen/category/search, sort both ways, clear filters, and inspect
   details. Search for an unmatched word to see the empty state. Stop the API,
   reload, then restart and use Retry to check the error state.
3. Create a Lost & Found post with two images through selection or drag/drop.
   Remove a preview, publish, open details, enlarge a photo, add photos, and
   delete one with confirmation. Delete the post; its image URLs should return
   404. Try an invalid type, a >5 MB file and more than five images.
4. Test SkillQos/Ishimде using the workflows above. Use Tab/Enter and Escape;
   verify focus indicators, modal focus trapping/return and dialog dismissal.
5. Inspect at 390 px, 760 px and desktop widths in light/dark mode. All navigation
   sections remain available on mobile. Check wrapping, controls, dialogs and
   Kazakh text. Verify Noto Sans loads using the browser's font inspector.

### Test Swagger manually

1. Open `/docs`; run `GET /food` and combined filters; food POST/PATCH/DELETE need an
   admin token. Use price 0 for 422 and a missing ID for 404.
2. Authorize, then create `/lost-items`. In its multipart image upload operation,
   enter the ID, select files, and execute. Inspect returned URLs. Authorize as a
   second user for 403. Delete images and the announcement as the owner.
3. Verify `/skills` and `/confessions` still work. Check `/openapi.json` includes
   the food schemas and multipart upload operation.

## Known limitations

- **Render free-tier cold starts:** Free Render Web Services spin down after ~15 minutes of inactivity; the first request after idle takes ~30–50 seconds to wake up.
- **Neon free-tier auto-suspend:** Neon serverless compute suspends after inactivity and wakes automatically on the next query (`pool_pre_ping=True` and `pool_recycle=300` handle reconnects).
- **Vercel rewrite payload limit:** Vercel Hobby rewrites enforce a 4.5 MB request body limit; keep Lost & Found image upload batches under ~4 MB when uploading through the Vercel proxy.
- Existing `owner_id`/`author_id`/`applicant_id`/`user_id` columns have no foreign key
  to `users` (preserved from the original Assignment 7 repository baseline).
- Access tokens are not revocable before expiry (there is no refresh token or logout
  endpoint on the server); the frontend logout discards the token locally.
- No rate limiting or account lockout on `/auth/login`.
