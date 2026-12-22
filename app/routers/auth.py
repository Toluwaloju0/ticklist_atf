import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import on_vercel
from ..db import User
from ..security import (drop_session, end_session, get_db, hash_password, require_user,
                        start_session, verify_password)

router = APIRouter()
WINDOW, MAX_FAILURES = 15 * 60, 10
failures: dict[str, tuple[int, float]] = {}  # in memory: resets on restart
IDENTIFIER = re.compile(r"^([a-z0-9_.-]{3,30}|[^\s@]+@[^\s@]+\.[^\s@]+)$")


class Credentials(BaseModel):
    identifier: str | None = None
    password: str | None = None


def read(body: Credentials) -> tuple[str, str]:
    identifier = (body.identifier or "").strip().lower()
    password = body.password or ""
    if not identifier and not password:
        raise HTTPException(400, "Enter your email or username and a password.")
    if not identifier:
        raise HTTPException(400, "Enter your email or username.")
    if not password:
        raise HTTPException(400, "Enter your password.")
    if len(identifier) > 254 or len(password) > 200:
        raise HTTPException(400, "That input is too long.")
    return identifier, password


@router.post("/signup", status_code=201)
def signup(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    identifier, password = read(body)
    if not IDENTIFIER.match(identifier):
        raise HTTPException(400, "Use a valid email, or a username of 3 to 30 letters, numbers, dots, dashes or underscores.")
    if len(password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    exists = HTTPException(409, "An account with that email or username already exists.")
    if db.scalars(select(User.id).where(User.identifier == identifier)).first():
        raise exists
    user = User(identifier=identifier, password_hash=hash_password(password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two sign-ups racing for the same name
        db.rollback()
        raise exists
    start_session(db, request, response, user.id)
    return {"identifier": identifier}


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    identifier, password = read(body)
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if on_vercel() else ""
    key = f"{forwarded or (request.client.host if request.client else '')}|{identifier}"
    now = time.time()
    count, reset_at = failures.get(key, (0, now + WINDOW))
    if reset_at < now:
        count, reset_at = 0, now + WINDOW
    if count >= MAX_FAILURES:
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
    user = db.scalars(select(User).where(User.identifier == identifier)).first()
    if not user or not verify_password(password, user.password_hash):
        if len(failures) > 10000:
            failures.clear()
        failures[key] = (count + 1, reset_at)
        raise HTTPException(401, "Wrong email/username or password.")
    failures.pop(key, None)
    drop_session(db, request)
    start_session(db, request, response, user.id)
    return {"identifier": identifier}


@router.post("/logout", status_code=204)
def logout(request: Request, db: Session = Depends(get_db)):
    response = Response(status_code=204)
    end_session(db, request, response)
    return response


@router.get("/me")
def me(user: User = Depends(require_user)):
    return {"identifier": user.identifier}
