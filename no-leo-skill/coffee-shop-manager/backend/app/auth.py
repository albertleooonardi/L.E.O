"""Passwords, cookie sessions and the role checks every protected route depends on."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator

from .db import get_conn, now, write

COOKIE = "shop_session"
SESSION_DAYS = 7
router = APIRouter(prefix="/api/auth")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return salt.hex() + ":" + _scrypt(password, salt).hex()


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def verify_password(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)), bytes.fromhex(digest))


# Checked when the email is unknown, so both failures take the same time.
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def optional_user(shop_session: str | None = Cookie(None), conn: sqlite3.Connection = Depends(get_conn)):
    if not shop_session:
        return None
    return conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ?",
        (hash_token(shop_session), now()),
    ).fetchone()


def require(role: str, assignment: str | None = None):
    def check(user=Depends(optional_user)):
        if user is None:
            raise HTTPException(401, "Sign in to continue.")
        if user["role"] != role or user["assignment"] != assignment:
            raise HTTPException(403, f"Only a {assignment or role} can do this.")
        return user

    return check


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address.")
        return value


class Registration(Login):
    name: str = Field(max_length=80)
    password: str = Field(max_length=200)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter your name.")
        return value

    @field_validator("password")
    @classmethod
    def long_enough(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("Use at least 8 characters for the password.")
        return value


def public_user(user) -> dict:
    return {key: user[key] for key in ("id", "name", "email", "role", "assignment")}


def start_session(conn: sqlite3.Connection, response: Response, user_id: int) -> None:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now(),))
    conn.execute(
        "INSERT INTO sessions VALUES (?,?,?)",
        (hash_token(token), user_id, expires.isoformat(timespec="milliseconds")),
    )
    response.set_cookie(
        COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
        secure=os.environ.get("COOKIE_SECURE") == "1",
    )


@router.post("/register", status_code=201)
def register(body: Registration, response: Response, conn: sqlite3.Connection = Depends(get_conn)):
    password_hash = hash_password(body.password)
    with write(conn):
        try:
            user_id = conn.execute(
                "INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?,?,?,'member',?)",
                (body.name, body.email, password_hash, now()),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "An account with this email already exists. Sign in instead.")
        start_session(conn, response, user_id)
    return public_user(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


@router.post("/login")
def login(body: Login, response: Response, conn: sqlite3.Connection = Depends(get_conn)):
    user = conn.execute("SELECT * FROM users WHERE email = ?", (body.email,)).fetchone()
    valid = verify_password(body.password, user["password_hash"] if user else _DUMMY_HASH)
    if not user or not valid:
        raise HTTPException(401, "That email and password do not match.")
    with write(conn):
        start_session(conn, response, user["id"])
    return public_user(user)


@router.post("/logout", status_code=204)
def logout(response: Response, shop_session: str | None = Cookie(None), conn: sqlite3.Connection = Depends(get_conn)):
    if shop_session:
        with write(conn):
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(shop_session),))
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user=Depends(optional_user)):
    return public_user(user) if user else None
