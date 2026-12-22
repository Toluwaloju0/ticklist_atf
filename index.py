"""Entrypoint. Vercel looks for `app` here, and `uvicorn index:app` uses it too.
Importing this file fails with a clear message when DATABASE_URL is missing."""
from app.factory import create_app

app = create_app()
