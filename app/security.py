import hashlib
import hmac
import os
import secrets
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .db import User, UserSession, utcnow

COOKIE = "session"
SESSION_DAYS = 7


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, key = stored.split(":")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(actual, bytes.fromhex(key))


def _digest(token: str) -> str:  # only the hash of a session token is stored
    return hashlib.sha256(token.encode()).hexdigest()


def _cookie_args(request: Request) -> dict:
    cross = request.app.state.cross_site
    return dict(httponly=True, samesite="none" if cross else "lax", path="/",
                secure=request.app.state.production or cross)


def start_session(db: Session, request: Request, response: Response, user_id: int) -> None:
    token = secrets.token_hex(32)
    db.execute(delete(UserSession).where(UserSession.expires_at < utcnow()))
    db.add(UserSession(token_hash=_digest(token), user_id=user_id,
                       expires_at=utcnow() + timedelta(days=SESSION_DAYS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, **_cookie_args(request))


def drop_session(db: Session, request: Request) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(UserSession).where(UserSession.token_hash == _digest(token)))
        db.commit()


def end_session(db: Session, request: Request, response: Response) -> None:
    drop_session(db, request)
    response.delete_cookie(COOKIE, **{k: v for k, v in _cookie_args(request).items() if k != "httponly"})


def get_db(request: Request):
    db = request.app.state.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return db.scalars(
        select(User).join(UserSession, UserSession.user_id == User.id)
        .where(UserSession.token_hash == _digest(token), UserSession.expires_at > utcnow())
    ).first()


def require_user(user: User | None = Depends(optional_user)) -> User:
    if not user:
        raise HTTPException(401, "Please log in.")
    return user
