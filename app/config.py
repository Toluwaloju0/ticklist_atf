"""Settings read from the .env file (or the real environment).

The app refuses to start unless DATABASE_URL is set. On Vercel there is no .env
file, so the same variable comes from the project's Environment Variables."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


class ConfigError(RuntimeError):
    pass


def load_env() -> None:
    # Values already in the environment win over the file.
    load_dotenv(ROOT / ".env", override=False)


def get_database_url() -> str:
    load_env()
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise ConfigError(
            "DATABASE_URL is not set. Add it to the .env file in the project root "
            "(copy .env.example), or set it as an environment variable. "
            "The app will not start without it."
        )
    if "://" not in url:
        raise ConfigError("DATABASE_URL is not a valid connection string (expected postgresql://user:password@host:port/database).")
    return url


def on_vercel() -> bool:
    return bool(os.environ.get("VERCEL"))


def is_production() -> bool:
    # Vercel deployments (production and preview) are always served over HTTPS.
    return os.environ.get("APP_ENV") == "production" or os.environ.get("VERCEL_ENV") in ("production", "preview")
