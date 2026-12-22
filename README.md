# Ticklist

A to-do list web app with user accounts.

## What was built
- Sign up with email or username, log in, log out; sessions last 7 days
- Create, rename and delete (with confirmation) lists
- Add, edit, tick/untick and delete items; done items are struck through and moved to the bottom
- Open-item count per list
- Data stored on the server, private to each user
- Works on phone and desktop

## Stack and hosting
Python 3.11+, FastAPI, SQLAlchemy, PostgreSQL, plain HTML/CSS/JavaScript (no build step).
Hosting: Render (web service) with Neon (PostgreSQL).

## Run locally
Needs Python 3.11 or newer. No database install is needed (a SQLite file is used in `./.data`).

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn --factory app.main:create_app --reload        # http://localhost:8000
pytest                                                # API and access-control tests
```

To use a real Postgres instead, set `DATABASE_URL` (see `.env.example`). API docs are at `/docs` when not in production.

## Connecting the frontend to the backend
The JavaScript in `public/js/` is frontend only; the backend is the Python code in `app/`.
The browser code reads the backend address from the `API_URL` environment variable, which
FastAPI publishes to the page as `/js/config.js`.

| Variable | Where | Meaning |
|---|---|---|
| `API_URL` | server serving the pages | Address the browser calls, e.g. `https://ticklist-api.onrender.com`. Empty (default) means the same site. |
| `CORS_ORIGINS` | the API server | Comma-separated frontend addresses allowed to call it from another domain. Also makes the cookie `SameSite=None; Secure`, so use HTTPS. |

The default setup (one service serves both) needs neither.

Tested split setup: two copies of this app on different ports sharing one database, one serving
the pages with `API_URL` set and one acting as the API with `CORS_ORIGINS` set. Hosting the pages
on a purely static host is not tested: the `/login` and `/signup` addresses would need rewrite
rules to `auth.html`, and `/` to `app.html`.

## Deploy
1. Create a free Postgres database at neon.tech and copy its connection string (it includes `sslmode=require`).
2. Push this folder to a GitHub repository.
3. On render.com choose **New > Blueprint**, select the repository, and paste the connection string as `DATABASE_URL`.
4. Create the test account from your own computer (with the venv active):
   ```bash
   DATABASE_URL="<connection string>" TEST_USER=judge@example.com TEST_PASSWORD="<choose one>" python -m scripts.seed
   ```
   In Windows PowerShell, set each value first with `$env:NAME="value"`, then run `python -m scripts.seed`.

## Security
- Passwords hashed with scrypt and a per-user salt
- Session tokens in HttpOnly, SameSite cookies (Secure in production); only their hash is stored
- Every list and item request checks ownership (`app/access.py`); other users' ids return "not found"
- Parameterised SQL via SQLAlchemy, Content-Security-Policy, cross-site request checks, HTTPS redirect
- Secrets come from environment variables; none are in the repository

## Project layout
```
app/main.py       app setup, security headers, page routes
app/routers/      API endpoints (auth, lists, items)
app/access.py     all ownership checks
app/db.py         database models
public/           pages, styles, browser scripts
tests/            pytest suite
scripts/seed.py   creates the judges' test account
```

## Room for later features (not built)
| Feature | Where it goes |
|---|---|
| Due dates | new `items.due_date` column; `routers/items.py` |
| Drag-and-drop order | new `items.position` column |
| Filters, clear completed | `public/js/app.js`, one bulk-delete route |
| Password reset, Google/GitHub sign-in | `routers/auth.py` (reset by email also needs an email field) |
| List sharing | new `list_members` table; `access.py` and the list query |
| CI, accessibility, dark mode | workflow file; `public/` |

Tables are created automatically on startup. Adding columns to existing tables needs a migration tool, so add Alembic when the first stretch feature is built.

## Known issues
- On Render's free plan the app sleeps after 15 minutes without traffic; the next visit takes about a minute.
- No password reset.
- The failed-login limit is kept in memory, so it resets when the server restarts.
