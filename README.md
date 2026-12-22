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
Python 3.13, FastAPI, SQLAlchemy, plain HTML/CSS/JavaScript (no build step).
Hosting: **Vercel**. Database: **Supabase** (PostgreSQL).

## The database setting is required
The app will not start unless `DATABASE_URL` is set. It reads it from the `.env` file in the project
root (copy `.env.example` to `.env`). On Vercel there is no `.env` file, so the same variable is set
under Project > Settings > Environment Variables instead. Without it you get:
`ConfigError: DATABASE_URL is not set ...`

Use Supabase's **Transaction pooler** connection string (Project > Connect, port 6543). The "Direct
connection" string does not work from Vercel, because it needs IPv6.

## Test User Account
# Username: charityfidelis
# Password: Fidelis@123

## Run locally
Needs Python 3.11 or newer and a `DATABASE_URL` in `.env`: your Supabase string, or any Postgres.

```bash
cp .env.example .env            # then edit DATABASE_URL
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn index:app --reload --port 3000                # http://localhost:3000
pytest                                                # API and access-control tests
```

With the Vercel CLI you can instead run `vercel dev` (needs a Vercel login and `vercel link`).
Tables are created automatically the first time the app starts.

## Deploy to Vercel (default settings only)
`vercel.json` only sets function options. There is no custom build command, install command, output
directory or start command: Vercel detects FastAPI from `requirements.txt` and uses `index.py`
(which defines `app`) as the entrypoint. `public/` (css and js) is served from Vercel's CDN.


## Security
- Passwords hashed with scrypt and a per-user salt
- Session tokens in HttpOnly, SameSite cookies (Secure in production); only their hash is stored
- Every list and item request checks ownership (`app/access.py`); other users' ids return "not found"
- Row Level Security is switched on for every table at startup, so Supabase's public REST API cannot read or write the data. The app connects as the table owner, which is not affected.
- Parameterised SQL via SQLAlchemy, Content-Security-Policy, cross-site request checks
- Secrets come from `.env` or environment variables; `.env` is git-ignored

## Project layout
```
index.py          entrypoint (defines `app`); fails if DATABASE_URL is missing
vercel.json       Vercel function options
app/config.py     reads .env, requires DATABASE_URL
app/factory.py    app setup, security headers, page routes
app/routers/      API endpoints (auth, lists, items)
app/access.py     all ownership checks
app/db.py         database models and connection
app/pages/        html pages (served only through the app)
public/           css and browser scripts (served by the CDN on Vercel)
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

