# Ticklist

A to-do list web app with user accounts.

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

## What was built
- Sign up with email or username, log in, log out; sessions last 7 days
- Create, rename and delete (with confirmation) lists
- Add, edit, tick/untick and delete items; done items are struck through
- Open-item count per list
- Data stored on the server, private to each user
- Works on phone and desktop
- **Due dates** on items; open items past their due date are highlighted and labelled "Overdue"
- **Drag and drop** reordering (mouse, touch and keyboard); the order is saved on the server
- **Filter** a list by All, Open or Done, and a **Clear completed** button (asks first)
- **Sharing**: share a list with another user by their email or username
- **Accessibility**: full keyboard use and screen-reader labels (details below)
- **Dark mode**: follows the device setting, with a toggle that remembers your choice
- **Automated tests on every push** (GitHub Actions)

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

## Run locally
Needs Python 3.11 or newer and a `DATABASE_URL` in `.env`: your Supabase string, or any Postgres.

```bash
cp .env.example .env            # then edit DATABASE_URL
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn index:app --reload --port 3000                # http://localhost:3000
```

With the Vercel CLI you can instead run `vercel dev` (needs a Vercel login and `vercel link`).
Tables are created, and older databases upgraded, automatically when the app starts.

## Tests
```bash
pytest tests/test_api.py        # API and permission tests (on SQLite, or on Postgres if TEST_DATABASE_URL is set)
playwright install chromium     # once, for the browser tests
pytest tests/browser            # real browser: core flow, drag and keyboard, sharing between two people,
                                # dark mode, and an automated accessibility scan (axe-core) in light and dark
pytest                          # everything (browser tests are skipped if Chromium is not installed)
```
To run the API tests on PostgreSQL: `TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/db pytest tests/test_api.py`
(it empties the app's tables first, so use a scratch database).

**CI.** `.github/workflows/ci.yml` runs on every push and pull request: the API tests on PostgreSQL 16 and on
SQLite, and the browser tests in headless Chromium (they fail, not skip, if Chromium is missing).

## Deploy to Vercel (default settings only)
`vercel.json` only sets function options. There is no custom build command, install command, output
directory or start command: Vercel detects FastAPI from `requirements.txt` and uses `index.py`
(which defines `app`) as the entrypoint. `public/` (css and js) is served from Vercel's CDN.

1. In Supabase, create a project, then copy the Transaction pooler connection string and put your
   database password in it.
2. Push this folder to a GitHub repository.
3. In Vercel choose **Add New > Project**, import the repository and leave every setting as detected.
   Add the environment variable `DATABASE_URL` (Production and Preview), then deploy.
   Or from the terminal: `vercel` (preview) and `vercel --prod`.
4. Create the test account from your own computer, with the same `DATABASE_URL` in `.env`:
   ```bash
   TEST_USER=judge@example.com TEST_PASSWORD="<choose one>" python -m scripts.seed
   ```
   In Windows PowerShell, set each value first with `$env:NAME="value"`, then run `python -m scripts.seed`.

## Sharing a list
Open a list you made and press **Share**, then enter the email or username of someone who already has an account.

| | Owner | Person it is shared with |
|---|---|---|
| See the list and its items | yes | yes (under "Shared with you") |
| Add, edit, tick, reorder, delete items; clear completed | yes | yes |
| Rename, delete or share the list; remove people | yes | no |
| Leave the list | no (delete it instead) | yes ("Leave list") |

Anyone else gets "not found", exactly as for a list that does not exist. Changes by other people show up when you
reload or come back to the tab (there is no live updating). All of these rules are in `app/access.py`.

## Accessibility
- Everything works from the keyboard. First Tab stop is a "Skip to main content" link; dialogs trap focus and close with Escape and return focus to the button that opened them.
- **Reordering without a mouse:** Tab to an item's handle (labelled "Reorder <item>"), then Up/Down arrow moves it one place, Home/End to the top or bottom.
- After any change the keyboard stays where it was (for example on the checkbox you just ticked); after deleting it moves to the next item.
- Screen readers: every control has a name ("Edit Buy milk", "Stop sharing with ..."), the filter buttons say which is pressed, the open list is marked as the current page, due dates are read with the checkbox, and a polite live region announces what happened ("Buy milk marked done.", "Alpha moved to position 2 of 4.").
- Overdue items are shown with text as well as colour; colour contrast meets WCAG AA in both themes; animation is switched off for people who ask for reduced motion.
- The browser tests run axe-core on the login, sign-up, list, dialog and phone views in both themes and fail on any violation. Automated scans find only part of the problems, so a manual pass with a screen reader is still worthwhile.

## Dark mode
By default the app follows the device's light/dark setting. The "Dark mode" / "Light mode" button in the header (and on the login page) overrides it and is remembered in the browser. Colours are variables at the top of `public/css/style.css`; the saved choice is applied by `public/js/theme.js` before the page paints, so there is no flash.

## Connecting the frontend to a separate API (optional)
The JavaScript in `public/js/` is frontend only; the backend is the Python code in `app/`. By default
the pages call the same site. To point them elsewhere set `API_URL` (published to the browser as
`/js/config.js`), and on the API server set `CORS_ORIGINS` to the frontend's address. This setup is
only tested with two copies of the app sharing one database.

## API summary (all under `/api`, all need a login except sign-up and log-in)
| | |
|---|---|
| `POST /auth/signup`, `/auth/login`, `/auth/logout`; `GET /auth/me` | accounts |
| `GET/POST /lists`; `PATCH/DELETE /lists/{id}` | lists (rename/delete: owner only) |
| `GET/POST /lists/{id}/items`; `PUT /lists/{id}/items/order`; `DELETE /lists/{id}/items/completed` | items in a list |
| `PATCH/DELETE /items/{id}` | one item (`text`, `done`, `due_date`) |
| `GET/POST /lists/{id}/members`; `DELETE /lists/{id}/members/{user id or "me"}` | sharing |

Drag and drop uses [SortableJS](https://github.com/SortableJS/Sortable) (MIT), copied into `public/js/vendor/`; the
test suite uses [axe-core](https://github.com/dequelabs/axe-core) (MPL-2.0), copied into `tests/browser/vendor/`.

## Security
- Passwords hashed with scrypt and a per-user salt
- Session tokens in HttpOnly, SameSite cookies (Secure in production); only their hash is stored
- Every list and item request checks ownership or membership (`app/access.py`); other people's ids return "not found"
- Row Level Security is switched on for every table at startup, so Supabase's public REST API cannot read or write the data. The app connects as the table owner, which is not affected.
- Parameterised SQL via SQLAlchemy, Content-Security-Policy, cross-site request checks
- Secrets come from `.env` or environment variables; `.env` is git-ignored

## Project layout
```
index.py          entrypoint (defines `app`); fails if DATABASE_URL is missing
vercel.json       Vercel function options
.github/workflows/ci.yml   tests on every push
app/config.py     reads .env, requires DATABASE_URL
app/factory.py    app setup, security headers, page routes
app/routers/      API endpoints (auth, lists, items)
app/access.py     all permission checks (owner / member / nobody)
app/db.py         database models, connection, automatic column upgrades
app/pages/        html pages (served only through the app)
public/           css and browser scripts (served by the CDN on Vercel)
tests/            API tests; tests/browser has the Chromium tests
scripts/seed.py   creates the judges' test account
```

## Room for later features (not built)
| Feature | Where it goes |
|---|---|
| Password reset by email | `routers/auth.py` (needs an email field and an email service) |
| Sign in with Google or GitHub | `routers/auth.py` |
| Invitations for people without an account yet | a `list_invites` table next to `list_members` |
| Live updates between people sharing a list | polling or Supabase Realtime in `public/js/app.js` |

Tables are created automatically on startup, and `upgrade_schema()` in `app/db.py` adds columns introduced by later releases to older databases (safe to run every start). Bigger schema changes should move to Alembic migrations.

## Known issues
- Sharing tells you whether an account exists ("No account with that email or username"), so it can be used to check if someone has signed up.
- Changes made by someone you share a list with appear when you reload or return to the tab, not instantly.
- The first request after a quiet period is slower (serverless start-up).
- Free Supabase projects can be paused after a period of inactivity; restore the project in the dashboard before judging.
- No password reset.
- The failed-login limit is kept in memory, so on Vercel it applies per running instance and resets when one restarts.
- `vercel dev` and a real Vercel deploy were not run when this was written (no Vercel login available); the app was tested with `uvicorn index:app`, including with Vercel's environment variables simulated, against PostgreSQL 16. The GitHub Actions workflow was likewise checked by running the same commands locally, not on GitHub.
