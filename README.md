# BIRGE — SDU University Campus Community & Däm Food Ordering

BIRGE is a full-stack campus web application for SDU University students, combining four core student services in one unified interface:

- **Däm** — Complete campus food ordering system (menu, persistent shopping cart, university self-pickup and SDU delivery checkout, ASAP & scheduled orders, order tracking, and admin order/menu management).
- **Lost & Found** — Campus lost and found noticeboard with multi-image uploads, search, filtering, and resolution tracking.
- **SkillQos** — Peer-to-peer student skill exchange with requests and owner accept/reject workflows.
- **Ishimде** — Anonymous student posts with likes, anonymous comments, and admin moderation.

---

## Technology Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2, Uvicorn
- **Database & Migrations:** PostgreSQL (via `psycopg` v3), Alembic
- **Authentication & Security:** JWT (`PyJWT`), Argon2id password hashing (`argon2-cffi`), server-side token revocation, login rate limiting
- **Image Processing:** Pillow (validation & decoding for Lost & Found uploads)
- **Frontend:** Vanilla HTML5, CSS3, JavaScript (no frontend build step; served directly by FastAPI)
- **Containerization:** Docker & Docker Compose (deployment-ready for Linux servers)
- **Testing:** Pytest, HTTPX / FastAPI TestClient (tested on both SQLite and PostgreSQL)

---

## Project Architecture

```text
BIRGE_Integrated/
├── app/
│   ├── main.py                # FastAPI app, routers, /health, error handlers, static mounts
│   ├── database.py            # SQLAlchemy engine/session config (DATABASE_URL or Docker env vars)
│   ├── models.py              # ORM models (Users, Food, Restaurants, PickupLocations, Orders, etc.)
│   ├── security.py            # Argon2id hashing and JWT encoding/decoding
│   ├── dependencies.py        # Bearer token, CurrentUser, AdminUser dependencies
│   ├── schemas.py             # Core Pydantic schemas (Auth, Lost & Found, SkillQos, Ishimде)
│   ├── food_schemas.py        # Däm menu Pydantic schemas
│   ├── order_schemas.py       # Däm ordering, scheduling, restaurant, and admin schemas
│   ├── menu.py                # Seeded menu definitions (10 dishes)
│   ├── routers/               # Route handlers: auth, food, orders, lost, skills, confessions
│   └── services/              # Business logic: core, food, orders, lost_images
├── frontend/                  # Vanilla HTML/CSS/JS served at /app/
│   ├── index.html             # Single-page shell with dialogs and pages
│   ├── style.css              # BIRGE light/dark design system & responsive layouts
│   ├── icons.svg / icons.js   # Vendored Lucide SVG icons
│   ├── ui.js                  # Shared UI helpers, navigation drawer, confirmation dialogs
│   ├── script.js              # Core API transport, auth, menu, Lost & Found, SkillQos, Ishimде, profile
│   └── orders.js              # Däm cart, checkout, My Orders polling, Admin Orders & Menu UI
├── migrations/                # Alembic migrations (0001 through 0005)
├── scripts/
│   ├── start_local.py         # Automated local Windows launcher with embedded PostgreSQL
│   ├── create_admin.py        # CLI to create or promote an administrator
│   ├── cleanup_legacy.py      # Explicit dry-run/confirm cleanup tool for legacy records
│   └── verify_assets.py       # Offline asset, font glyph, and UTF-8 verification
├── static/                    # Bundled Noto Sans variable font, logo, food photos & attribution
├── uploads/lost_items/        # Uploaded Lost & Found images (persisted via Docker volume)
├── Dockerfile                 # Non-root Python 3.12 container image
├── docker-compose.yml         # FastAPI + PostgreSQL deployment-ready stack
├── .env.example               # Environment variable template
├── requirements.txt           # Runtime Python dependencies
├── requirements-dev.txt       # Development and test dependencies
└── test_*.py                  # Automated test suite (auth, API, features, migrations, orders)
```

FastAPI serves both the REST API and the static frontend (`/app/`), using relative API URLs so no separate frontend server or build pipeline is required.

---

## Environment Variables

Copy `.env.example` to `.env` before manual or Docker startup:

```bash
cp .env.example .env
```

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `SECRET_KEY` | **Yes** | — | Random JWT signing key (>= 32 chars). Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `JWT_ALGORITHM` | No | `HS256` | Allowed: `HS256`, `HS384`, `HS512` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `30` | JWT lifetime in minutes (positive integer) |
| `DATABASE_URL` | Manual mode | — | PostgreSQL URL (`postgresql+psycopg://user:pass@host:5432/db`). Optional when using `start.bat` or Docker Compose |
| `POSTGRES_DB` | Docker | `birge` | PostgreSQL database name |
| `POSTGRES_USER` | Docker | `birge` | PostgreSQL username |
| `POSTGRES_PASSWORD` | Docker | — | PostgreSQL password (required by `docker-compose.yml`) |
| `BIRGE_HOST` | Docker | `127.0.0.1` | Host interface bound by Docker Compose port mapping |
| `BIRGE_PORT` | Docker | `8000` | Host port mapped to container port `8000` |
| `CORS_ORIGINS` | No | `""` | Optional comma-separated allowed origins (leave empty when serving frontend via FastAPI) |

Never commit `.env` or real secrets to Git (`.env` and `.env.*` are listed in `.gitignore`).

---

## Local Installation and Startup

### Option 1: Quick Start on Windows (`start.bat`)

With Python 3.10–3.12 installed, run:

```powershell
start.bat
```

`start.bat` creates `.venv`, installs dependencies, provisions a local PostgreSQL instance inside `.birge-local/` on `127.0.0.1:55432` (unless `DATABASE_URL` is configured), generates a persistent local `SECRET_KEY` in `.birge-local/secret_key` (unless configured), runs `alembic upgrade head`, starts FastAPI, and opens the site. Run `start.bat --no-browser` to launch without opening a browser.

### Option 2: Manual Local Setup (Windows / Linux / macOS)

1. Create a PostgreSQL role and database in `psql`:

```sql
CREATE ROLE birge LOGIN;
\password birge
CREATE DATABASE birge OWNER birge;
```

2. Create a virtual environment and install dependencies:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

*(On Linux/macOS use `.venv/bin/python` and `cp .env.example .env`.)*

3. Set `SECRET_KEY` and `DATABASE_URL` in `.env`:

```env
SECRET_KEY=<generated-random-key-at-least-32-chars>
DATABASE_URL=postgresql+psycopg://birge:<password>@127.0.0.1:5432/birge
```

4. Apply Alembic migrations and start the server:

```powershell
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --reload
```

### Option 3: Docker Compose (`docker compose up --build`)

1. Copy `.env.example` to `.env` and fill in strong values for `SECRET_KEY` and `POSTGRES_PASSWORD`.
2. Build and start FastAPI + PostgreSQL:

```bash
docker compose up --build
```

The Compose stack:
- Runs PostgreSQL 17 on an internal Docker network (not publicly exposed on host ports) with persistent volume `postgres_data` and a `pg_isready` health check.
- Waits until PostgreSQL is healthy before starting the `app` container.
- Validates `SECRET_KEY`, runs `alembic upgrade head`, and starts Uvicorn as a non-root user (`birge`).
- Persists Lost & Found image uploads in the `uploads` Docker volume (`/srv/birge/uploads`).
- Monitors application health via `GET /health`.

Create an administrator inside Docker:

```bash
docker compose exec app python scripts/create_admin.py admin@sdu.edu.kz admin
```

### Application URLs

- **Web App:** `http://127.0.0.1:8000/app/`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **OpenAPI Schema:** `http://127.0.0.1:8000/openapi.json`
- **Health Check:** `http://127.0.0.1:8000/health`

---

## Database Migrations & Legacy Cleanup

Run migrations after pulling updates:

```bash
alembic upgrade head
```

Migration history:
- `0001`: Creates core tables (`lost_items`, `lost_item_images`, `skills`, `skill_requests`, `confessions`, `confession_likes`, `food_items`) and seeds the 10 menu items.
- `0002`: Adds the `users` table.
- `0003`: Deletes provably orphaned rows whose user IDs do not exist in `users`, adds foreign keys and indexes referencing `users.id`, and adds `revoked_tokens`.
- `0004`: Adds `restaurants`, `pickup_locations` (seeded with Red Canteen — 1st floor and Food Court — 3rd floor), `food_pickup_locations`, `orders`, and `order_items`; migrates `food_items.price` to `Numeric(10, 2)` and links `food_items.restaurant_id`.
- `0005`: Adds `confession_comments` for anonymous Ishimде comments.

If a pre-existing database still contains identifiable legacy records whose IDs collided with newly created user IDs, inspect and delete them explicitly using `scripts/cleanup_legacy.py` (dry-run by default; requires `--confirm` to commit):

```bash
python scripts/cleanup_legacy.py --record lost:12:1
python scripts/cleanup_legacy.py --record lost:12:1 --confirm
```

---

## Connect SDU Moodle

Install the updated requirements and run `python -m alembic upgrade head`. Generate a dedicated key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and set it as `MOODLE_TOKEN_ENCRYPTION_KEY` in the server environment or local `.env`. Keep the same key across restarts and keep it private.

Sign in to BIRGE and find **Moodle** in **Жеке парақша**. Use your SDU Moodle username and password. BIRGE sends them to the fixed SDU Moodle service over HTTPS, discards the password, and encrypts the Moodle access token on the server. The profile shows the linked username and time of the last successful refresh. If Moodle rejects an expired or revoked token, reconnect from the profile. Disconnecting deletes the connection and its academic data from BIRGE.

**Қазір синхрондау** imports the signed-in student's visible courses, assignments and submission status, quiz deadlines, calendar events, and course announcements. Moodle timestamps are normalized to UTC. Descriptions and announcement bodies are kept as plain text. Calendar import covers the past 90 days and the next 180 days. Announcement import reads up to 50 visible discussions per announcements forum. Optional functions depend on the permissions granted to the Moodle token. When a source returns partial results or is unavailable to the token, BIRGE retains prior rows for courses that are still accessible. If an import fails, the previous snapshot and refresh time are retained. Removed or hidden courses are deleted with their dependent records after a successful import.

The four BIRGE routes use the user's BIRGE bearer token. The Moodle login route takes credentials over HTTPS, with an HTTP exception for local loopback testing.

| Route | Result |
| --- | --- |
| `POST /moodle/connect` | Link an SDU account using credentials |
| `GET /moodle/status` | Get connection status, Moodle username and last successful refresh |
| `POST /moodle/sync` | Import the student's academic data and refresh connection status |
| `DELETE /moodle/disconnect` | Remove the link and all associated academic data |

Migration `0007` creates `academic_courses`, `academic_assignments`, `academic_events`, `academic_announcements`, and `academic_notifications`. Moodle IDs are scoped to the owning BIRGE user.

After syncing, open **Оқу** in the sidebar for the overview, courses, assignment filters, grouped deadlines, the month and week calendar, and announcements. Calendar dates and deadline groups use the Asia/Almaty time zone. Content is read-only and activities link back to Moodle. In a course announcement, **Оқылды деп белгілеу** saves the read state for the signed-in student.

`GET /academic/overview` returns the signed-in student's snapshot. `PUT /academic/announcements/{discussion_id}/read` marks an owned announcement as read. Migration `0008` adds the academic refresh time and announcement read state.

## Academic notifications

The bell opens recent notices and links to **Хабарламалар** for history and preferences. Moodle sync creates notices for new assignments, newly available quizzes, changed assignment deadlines and new course announcements. The initial snapshot establishes a baseline. Reminders default to 24, 3 and 1 hour before the due time. Edit the intervals in minutes or leave the list empty to disable reminders. User-specific keys prevent duplicates. Assignment reminders require a confirmed pending submission status.

Migration `0009` stores preferences, browser subscriptions and the Web Push queue. For Web Push, generate a private P-256 key in a local terminal and set it in the server's private environment:

```powershell
python -c "from base64 import urlsafe_b64encode; from cryptography.hazmat.primitives.asymmetric import ec; n = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value; print(urlsafe_b64encode(n.to_bytes(32, 'big')).decode().rstrip('='))"
```

Use the output as `BIRGE_VAPID_PRIVATE_KEY` and set `BIRGE_VAPID_SUBJECT` to your own `mailto:` address or HTTPS contact URL. On HTTPS or localhost, use **Осы браузерде қосу** in notification preferences to opt in. Browser banners use generic text, and the worker opens the authenticated inbox. The in-app inbox works independently of browser permissions and VAPID configuration.

## Automatic Moodle jobs

Migration `0010` adds a per-account due time and expiring synchronization lease. A successful import schedules the next one for 30 minutes later. A temporary Moodle failure preserves the previous academic snapshot and retries after five minutes. Rate-limited connections wait 30 minutes. Newly linked and existing connections without a schedule are due immediately. The authenticated **Қазір синхрондау** action uses the same lease as the worker.

On Windows, `start.bat` starts a separate worker after migrations when the database is on loopback. The worker checks Moodle jobs every 30 seconds, reminders every minute, and the Web Push queue every 15 seconds. It runs while the launcher is running, even when the browser is closed. Use `start.bat --no-academic-jobs` for a web-only run.

To run the worker independently, use `python -m scripts.run_academic_jobs --watch` from the configured BIRGE environment after applying migrations. Without `--watch` it processes one batch of due Moodle imports, checks reminders and drains a batch of queued pushes. An external scheduler can invoke that same command; the database decides which accounts are due. To process only reminders and Web Push, use `python -m scripts.process_academic_notifications`.

## Authentication and Authorization

- **Password hashing:** Argon2id (`argon2-cffi`) with timing-safe verification on unknown accounts.
- **JWT tokens:** Signed with `SECRET_KEY` from the environment (`sub`, `iat`, `exp`, `jti`). Role and `is_active` are verified against PostgreSQL on every request.
- **Logout revocation:** `POST /auth/logout` records the token digest in `revoked_tokens` until expiry so logged-out tokens are immediately rejected (`401`).
- **Login rate limiting:** Repeated failed attempts to `POST /auth/login` from the same client IP are limited (8 attempts per 5-minute window, returning `429` with `Retry-After`).
- **Roles:** `user` (default on registration) and `admin`. Registration can never grant `admin`. Create or promote admins with:

```bash
python scripts/create_admin.py admin@sdu.edu.kz admin
```

| Endpoint Group | Access Policy |
| --- | --- |
| `GET /health`, `GET /food/**`, `GET /pickup-locations`, `GET /restaurants`, `GET /lost-items/**` | Public |
| `POST /auth/register`, `POST /auth/login` | Public |
| `GET /auth/me`, `PATCH /auth/me`, `POST /auth/logout` | Authenticated active user |
| `POST /orders`, `GET /orders/me`, `GET /orders/{id}`, `PATCH /orders/{id}/cancel` | Authenticated user (own orders only) |
| `GET /admin/orders`, `PATCH /admin/orders/{id}/status`, `PATCH /admin/restaurants/{id}` | Admin only |
| `POST/PATCH/DELETE /food/**`, `GET /users`, `PATCH /users/{id}` | Admin only |
| `/lost-items` write/upload/resolve | Authenticated user (owner only); delete allows owner or admin |
| `/skills/**` | Authenticated user; edit/requests owner only; delete allows owner or admin |
| `/confessions/**` | Authenticated user; edit author only; delete post/comment allows author or admin |

---

## Däm — Food Ordering System

### Complete User Flow

`Menu → Shopping Cart → Checkout → Place Order → My Orders → Order Tracking → Receive Order`

- **Menu:** Displays all dishes with photos, canteen/restaurant name, category, price, availability status, search, filters, sorting, Add to Cart button, and inline quantity steppers when items are in the cart. Unavailable items cannot be ordered.
- **Shopping Cart:** Persists in `localStorage` isolated per user (`birge_dam_cart_<user_id>`). Enforces one restaurant/canteen per order with a confirmation dialog when switching providers. Backend always computes prices and totals from PostgreSQL (`Numeric`/`Decimal`) and ignores client-supplied prices, addresses, roles, or statuses.
- **Checkout & Payment:** Displays provider, itemized prices/subtotals/total, fulfillment details, fixed `SDU University` address, ASAP/Scheduled options, optional notes, and **Payment on receipt** (no online payment gateway). Uses idempotent `request_key` UUIDs and single-transaction commits to prevent duplicate or partial orders.

### Fulfillment Types

Fulfillment is determined automatically by the food provider (`restaurants.fulfillment_type`):

1. **University Canteens — Self-Pickup (`pickup`):**
   - Fixed address: **SDU University** (non-editable).
   - Seeded pickup locations:
     - **Red Canteen** — SDU University, 1 қабат (1st floor)
     - **Food Court** — SDU University, 3 қабат (3rd floor)
   - Only pickup locations valid for *every* item in the cart are shown and accepted by the backend.
2. **External Restaurants — Delivery to SDU (`delivery`):**
   - Fixed delivery address: **SDU University** (non-editable; no maps/GPS/custom addresses).
   - Predefined meeting points: **Main entrance**, **University hall**, **Dormitory entrance**, or **Other location within SDU** (requires >= 3 characters of delivery instructions).
   - **Demonstration notice:** External restaurant orders (`Injoo`, `Maki Maki`) are managed internally by BIRGE administrators for university project demonstration and are not sent to external restaurant systems.

### Order Scheduling (`Asia/Almaty`)

- **Order Now (ASAP):** Immediately creates a `pending` order if the provider is active and open with enough remaining time before closing for minimum preparation.
- **Schedule for Later:** Date and time picker validated on both frontend and backend in `Asia/Almaty` timezone and stored in PostgreSQL as UTC (`TIMESTAMPTZ`):
  - Cannot be in the past.
  - Must respect provider operating hours (`opens_at` to `closes_at`).
  - Must allow at least `prep_minutes` from now and after opening time.

### Order Status Workflow

- **University Pickup:** `pending` → `confirmed` → `preparing` → `ready_for_pickup` → `completed`
- **External Delivery:** `pending` → `confirmed` → `preparing` → `out_for_delivery` → `completed`
- **Cancellation:** `cancelled`
  - Regular users may cancel their own orders only while `pending`.
  - Administrators may cancel any non-terminal order (`pending`, `confirmed`, `preparing`, `ready_for_pickup`, `out_for_delivery`).
  - `completed` and `cancelled` are terminal; pickup orders cannot enter `out_for_delivery` and delivery orders cannot enter `ready_for_pickup`.

### My Orders & Admin Panel

- **My Orders (`Тапсырыстарым`):** Splits orders into Active Orders and Order History, shows unique order numbers (`DM-0001`), visual progress bar, ASAP/Scheduled badges, pickup/delivery info, Cancel button when allowed, and polls `/orders/me` every 20 seconds only while the My Orders tab is active, visible, and has non-terminal orders.
- **Admin Panel (`Басқару`):**
  - **Orders tab:** Status statistics (Pending, Confirmed, Preparing, Ready for Pickup, Out for Delivery, Completed), search by order number (`DM-0042`), filters by status, restaurant, fulfillment type, and date (Almaty calendar day), sorting with scheduled orders prioritized first, customer details, and validated status progression/cancellation buttons.
  - **Menu & Hours tab:** Create/edit dishes, update prices, assign pickup locations, deactivate/reactivate items (historical orders keep their original item names and unit prices even after edits or deactivation), and configure restaurant operating hours, minimum preparation times, and active state.

---

## Demonstration Configuration & Assumptions

Because real-time restaurant hours and floor-level kitchen availability are not supplied by an external API, migration `0004_dam_orders.py` seeds clearly documented demonstration defaults (all editable by admins via the Admin Panel or `PATCH /admin/restaurants/{id}` and `PATCH /food/{id}`):

- **Default operating hours:** `09:00` – `18:00` (`Asia/Almaty`) for all seeded providers.
- **Default minimum preparation time:** `15` minutes for all seeded providers.
- **Seeded providers:**
  - `SDU-Red canteen` → `pickup`
  - `Injoo` → `delivery` (demonstration workflow)
  - `Maki Maki` → `delivery` (demonstration workflow)
- **Seeded pickup location mapping for `SDU-Red canteen`:**
  - Dishes `10001`–`10005` and `10007` are mapped to **Red Canteen (1 қабат)**.
  - Dish `10006` (`Хот-дог`) is mapped to both **Red Canteen (1 қабат)** and **Food Court (3 қабат)** so multi-location selection and cart intersection rules can be demonstrated out of the box.

---

## Existing BIRGE Modules

- **Lost & Found (`/lost-items`):** Supports up to 5 images per post (JPG/JPEG/PNG/WebP, max 5 MB each, max 20 MP, Pillow-decoded, MIME/extension matched, UUID filenames in `uploads/lost_items/`). Owners can edit/resolve unresolved posts; owners and admins can delete posts and images.
- **SkillQos (`/skills`):** Authenticated students create teach/learn offers, search/filter, apply to others' skills (enforced unique pending request per applicant/skill), and owners accept/reject requests.
- **Ishimде (`/confessions`):** Anonymous posts, likes, and anonymous comments. Public API responses (`ConfessionRead`, `CommentRead`) never expose `author_id`, username, or email; ownership is evaluated server-side (`can_edit`, `can_delete`) for author edits and author/admin moderation.
- **User Profile:** Displays email, role, registration date, owned content shortcuts, My Orders link, username update (`PATCH /auth/me`), and server-revoked logout.

---

## SDU profile and mascot wardrobe

- The profile stays linked to the signed-in BIRGE account. `GET /api/profile` returns its card and saved outfit. `PUT /api/profile` updates the supplied card fields or outfit. Migration `0011` adds the profile table.
- BIRGE keeps saved card data and the mascot outfit in the database. With the standard Windows launcher and its bundled PostgreSQL, the database stays on disk in `.birge-local/data` between restarts. Reopen BIRGE through `start.bat` and sign in to the same account.
- BIRGE also caches the profile per signed-in account in the current browser. Edits made during a profile API outage are sent again when the connection returns, when the profile opens again, or when the user selects **Қайталап көру**.
- The student ID is displayed on the card. When an Instagram handle is saved, the card shows a clickable link and a QR code for the same profile. The code is generated locally with [qrcode-generator 2.0.4](https://github.com/kazuhikoarase/qrcode-generator). The [SDU logo](https://sdu.edu.kz/en/about-us-3/) is also served locally.
- The 15 wardrobe items and the base mascot use the same transparent 1000 × 1000 canvas in `static/images/mascot/`. Older saved outfits with headphones load with that accessory removed.

## SDU барысы

The chat uses public SDU and SDU Life pages and the signed-in student's existing Moodle snapshot. Public answers use Gemini 3.5 Flash-Lite and `gemini-embedding-001`. The application sends the public topic and indexed public excerpts to Gemini. Student messages, chat history, Moodle credentials and academic records stay in BIRGE. Chat history stays in memory for the open page and is cleared when the account changes.

1. Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey) and set `GEMINI_API_KEY` in the project's local `.env`.
2. Install the current dependencies and create the index from the project directory.

   ```powershell
   .venv\Scripts\python -m pip install -r requirements.txt
   .venv\Scripts\python -m scripts.index_sdu
   ```

3. Run `start.bat`, sign in and select **Барсқа сұрақ қою**. Use **Moodle баптаулары** to connect Moodle through the existing profile. The academic section shows the latest sync and lets you refresh it.

Re-run the index command to refresh public information. It reuses unchanged embeddings and replaces the index after a successful run. The default file is `.birge-local/sdu-knowledge.sqlite3`. Set `SDU_KNOWLEDGE_PATH` in `.env` for a different path, or pass `--dry-run` to check public-page parsing without a Gemini key. The indexer may be run from a local scheduler. Event links go directly to SDU Life and may require SDU sign-in.

The public topic filter supports admissions, programs, university rules, contacts, events, news and clubs. If the index or Gemini is unavailable, the chat reports that public lookup is unavailable. Connected Moodle remains available. The browser and API tests can use synthetic Moodle data and a Gemini stub.

## Testing

Install development dependencies and run the test suite:

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python scripts/verify_assets.py
```

By default, `pytest` runs Alembic migrations against temporary SQLite databases with foreign keys enabled. To run the complete suite against **PostgreSQL** (including concurrent row-lock retry verification), set `TEST_DATABASE_URL`:

```powershell
$env:TEST_DATABASE_URL="postgresql+psycopg://birge:<password>@127.0.0.1:5432/<test_db>"
.venv\Scripts\python -m pytest -q
```

Tests isolate every test case in a temporary PostgreSQL schema and clean it up automatically.

---

## Production on Vercel, Render and Neon

The [public site](https://birge-xi.vercel.app/app/) serves the frontend from Vercel. Vercel forwards API calls to the Render service at `https://birge-backend-2qp5.onrender.com`. Deploy from `deploy/vercel-render-neon`. Render applies the Alembic migrations before starting FastAPI. Neon stores the application database and uploaded Lost & Found images.

The production database's `0003` adds image storage. The next revision checks ownership before adding foreign keys. If a legacy row has no corresponding user, the upgrade stops before changing or deleting data. Review any such rows before retrying.

Set `MOODLE_TOKEN_ENCRYPTION_KEY`, `BIRGE_VAPID_PRIVATE_KEY`, `BIRGE_VAPID_SUBJECT` and `GEMINI_API_KEY` in Render's environment. Keep the Moodle and VAPID keys stable across redeploys. Use `sh scripts/build_render.sh` as the Render build command. With Gemini configured, a build refreshes the public SDU index and bundles it with the application. Moodle records are handled inside BIRGE.

Set `BIRGE_RUN_ACADEMIC_WORKER=1` to run the existing Moodle, reminder and push queues alongside FastAPI. On Render Free, these jobs pause while the service sleeps. Keep this setting off when a separate worker is running the same jobs.

## Preparation for Future AWS Linux Deployment

To deploy to an AWS Linux server (e.g., EC2 running Ubuntu/Amazon Linux with Docker & Docker Compose):

1. Provision the Linux host and install Docker Engine + Docker Compose plugin.
2. Clone the repository and create `.env` on the server from `.env.example` with a strong `SECRET_KEY` and `POSTGRES_PASSWORD`.
3. Keep PostgreSQL internal to Docker (do not expose port `5432` publicly).
4. Start the stack with `docker compose up -d --build` (the app binds to `127.0.0.1:8000` by default).
5. Place a reverse proxy (such as Nginx or Caddy) with HTTPS/TLS in front of `http://127.0.0.1:8000` and configure `client_max_body_size` (>= 25M for multi-image Lost & Found uploads).
6. Create the initial administrator with `docker compose exec app python scripts/create_admin.py <email> <username>`.
7. Schedule regular backups of both the `postgres_data` volume (`pg_dump`) and the `uploads` volume (`uploads/lost_items/`).
