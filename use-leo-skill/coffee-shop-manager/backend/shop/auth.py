"""Accounts, sessions, and the role checks every protected route depends on."""
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import security
from .db import get_db, now, write

router = APIRouter(prefix="/api")
COOKIE = "tincup_session"
SESSION_DAYS = 7
Db = Annotated[sqlite3.Connection, Depends(get_db)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Email = Annotated[str, StringConstraints(
    strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Registration(Body):
    name: Name
    email: Email
    password: str = Field(min_length=8, max_length=128)


class Credentials(Body):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


def current_user(db: Db, tincup_session: Annotated[Optional[str], Cookie()] = None):
    if not tincup_session:
        return None
    return db.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id"
        " WHERE s.token_hash = ? AND s.expires_at > ?",
        (security.token_hash(tincup_session), now())).fetchone()


MaybeUser = Annotated[Optional[sqlite3.Row], Depends(current_user)]


def require(role: str, assignment: Optional[str] = None):
    def check(user: MaybeUser):
        if user is None:
            raise HTTPException(401, "Sign in to continue.")
        if user["role"] != role or user["assignment"] != assignment:
            raise HTTPException(403, "Your account can't do this.")
        return user
    return check


Member = Annotated[sqlite3.Row, Depends(require("member"))]
Manager = Annotated[sqlite3.Row, Depends(require("manager"))]
Cashier = Annotated[sqlite3.Row, Depends(require("staff", "cashier"))]
Barista = Annotated[sqlite3.Row, Depends(require("staff", "barista"))]


def public(user) -> dict:
    return {k: user[k] for k in ("id", "name", "email", "role", "assignment")}


def start_session(db, response: Response, user_id: int) -> None:
    token = security.new_token()
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
               (security.token_hash(token), user_id, expires.isoformat(timespec="milliseconds")))
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=os.environ.get("COOKIE_SECURE") == "1")


@router.post("/auth/register", status_code=201)
def register(body: Registration, db: Db, response: Response):
    password_hash = security.hash_password(body.password)
    with write(db):
        if db.execute("SELECT 1 FROM users WHERE email = ?", (body.email,)).fetchone():
            raise HTTPException(409, "That email already has an account. Sign in instead.")
        user_id = db.execute(
            "INSERT INTO users (name, email, password_hash, role, created_at)"
            " VALUES (?, ?, ?, 'member', ?)",
            (body.name, body.email, password_hash, now())).lastrowid
        start_session(db, response, user_id)
    return public(db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


@router.post("/auth/sign-in")
def sign_in(body: Credentials, db: Db, response: Response):
    user = db.execute("SELECT * FROM users WHERE email = ?", (body.email.strip(),)).fetchone()
    stored = user["password_hash"] if user else security.UNKNOWN_USER_HASH
    if not security.check_password(body.password, stored) or user is None:
        raise HTTPException(401, "That email and password don't match.")
    start_session(db, response, user["id"])
    return public(user)


@router.post("/auth/sign-out", status_code=204)
def sign_out(db: Db, response: Response, tincup_session: Annotated[Optional[str], Cookie()] = None):
    if tincup_session:
        db.execute("DELETE FROM sessions WHERE token_hash = ?",
                   (security.token_hash(tincup_session),))
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user: MaybeUser):
    return public(user) if user else None
