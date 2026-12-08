# Architecture

| Area | Where to work |
| --- | --- |
| Application and static mounts | `app/main.py` wires the routers and serves the UI at `/app/`, with bundled assets under `/static/`. |
| Browser UI | `frontend/index.html` contains page sections and dialogs. `script.js` handles navigation, state, API calls and authentication. `ui.js` and `icons.js` provide shared UI behavior and icons. |
| API and business rules | `app/routers/` defines routes. `app/services/` handles shared operations, food and image storage. Pydantic schemas live in `app/schemas.py` and `app/food_schemas.py`. |
| Persistence | `app/database.py` supplies SQLAlchemy sessions. `app/models.py` defines models. Alembic manages PostgreSQL schema changes and initial menu data. Lost item images are stored in `uploads/lost_items/`. |
| Authentication | `app/routers/auth.py`, `app/security.py` and `app/dependencies.py` implement registration, login, Argon2 password hashing, JWT validation and role checks. The frontend sends the bearer token. Routers and services enforce access. |
| Tests | `test_api.py`, `test_auth.py` and `test_features.py` use the FastAPI test client. `conftest.py` applies migrations to test storage and overrides the DB session. |

The frontend is plain HTML, CSS and JavaScript. The README documents setup, endpoints and local startup.
