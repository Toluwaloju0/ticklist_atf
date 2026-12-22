import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import is_production, load_env, on_vercel
from .db import init_db, make_engine, User
from .routers import auth, items, lists
from .security import optional_user, require_user

PUBLIC = Path(__file__).resolve().parent.parent / "public"   # css and js
PAGES = Path(__file__).resolve().parent / "pages"            # html, only served by the app
CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


def create_app(database_url: str | None = None) -> FastAPI:
    load_env()
    production = is_production()
    app = FastAPI(title="Ticklist", docs_url=None if production else "/docs",
                  redoc_url=None, openapi_url=None if production else "/openapi.json")
    app.state.production = production
    api_url = os.environ.get("API_URL", "").rstrip("/")
    csp = CSP + (f"; connect-src 'self' {api_url}" if api_url else "")  # let the page call the API address
    engine = make_engine(database_url)
    app.state.engine = engine
    app.state.SessionLocal = init_db(engine)
    cors = [o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    app.state.cross_site = bool(cors)  # frontend on another domain: cookies need SameSite=None

    @app.middleware("http")
    async def protect(request: Request, call_next):
        path = request.url.path
        # Vercel already forces HTTPS; elsewhere the host sits behind a proxy.
        if production and not on_vercel() and request.url.scheme != "https" and path != "/healthz":
            return RedirectResponse(str(request.url.replace(scheme="https")), status_code=308)
        if path.startswith("/api") and request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")  # CSRF defence: refuse other sites' requests
            if origin and origin.rstrip("/") not in cors and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"error": "Cross-site request blocked."}, status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = csp
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    if cors:
        app.add_middleware(CORSMiddleware, allow_origins=cors, allow_credentials=True,
                           allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"])

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404 and not request.url.path.startswith("/api"):
            return RedirectResponse("/", status_code=302)
        return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def bad_input(request: Request, exc: RequestValidationError):
        return JSONResponse({"error": "That input is not valid."}, status_code=400)

    @app.exception_handler(Exception)
    async def crash(request: Request, exc: Exception):
        import logging
        logging.getLogger("uvicorn.error").error("Unhandled error", exc_info=exc)
        return JSONResponse({"error": "Something went wrong. Please try again."}, status_code=500)

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return PlainTextResponse("ok")

    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(lists.router, prefix="/api/lists", dependencies=[Depends(require_user)])
    app.include_router(items.router, prefix="/api/items", dependencies=[Depends(require_user)])

    @app.api_route("/api/{rest:path}", include_in_schema=False)
    def api_not_found(rest: str):
        raise HTTPException(404, "Not found.")

    page = lambda name: FileResponse(PAGES / name, headers={"Cache-Control": "no-store"})

    @app.get("/", include_in_schema=False)
    def home(user: User | None = Depends(optional_user)):
        return page("app.html") if user else RedirectResponse("/login", status_code=302)

    @app.get("/login", include_in_schema=False)
    @app.get("/signup", include_in_schema=False)
    def auth_page(user: User | None = Depends(optional_user)):
        return RedirectResponse("/", status_code=302) if user else page("auth.html")

    @app.get("/js/config.js", include_in_schema=False)
    def frontend_config():
        # The browser code reads its backend address from here (env var API_URL;
        # empty means the same site that served the page).
        body = "window.APP_CONFIG = " + json.dumps({"API_URL": os.environ.get("API_URL", "").rstrip("/")}) + ";"
        return PlainTextResponse(body, media_type="text/javascript", headers={"Cache-Control": "no-store"})

    if not on_vercel():
        # On Vercel the public/ folder is served by its CDN, so no mount is needed.
        app.mount("/css", StaticFiles(directory=PUBLIC / "css"))
        app.mount("/js", StaticFiles(directory=PUBLIC / "js"))
    return app
