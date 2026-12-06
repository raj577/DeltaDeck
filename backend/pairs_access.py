"""Database-backed accounts and access rules for the hosted pairs simulator."""

import argparse
import os
import secrets
import sqlite3
from contextlib import contextmanager
from getpass import getpass
from hashlib import scrypt, sha256
from hmac import compare_digest
from time import time
from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from pairs_simulator import DB_PATH


router = APIRouter(prefix="/api/pairs-access")
COOKIE = "deltadeck_pairs_session"
SESSION_SECONDS = 12 * 60 * 60
PORTFOLIO, SPOT, FUTURES, WATCH = 1, 2, 4, 8
ALL = PORTFOLIO | SPOT | FUTURES | WATCH
SOURCE_RIGHTS = {"portfolio": PORTFOLIO, "fyers": SPOT, "fyers-futures": FUTURES}
SCHEMA = """
CREATE TABLE IF NOT EXISTS pairs_users (
    id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
    admin INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1,
    permissions INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS pairs_one_admin ON pairs_users(admin) WHERE admin=1;
CREATE TABLE IF NOT EXISTS pairs_sessions (
    digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES pairs_users(id) ON DELETE CASCADE,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pairs_login_attempts (
    username TEXT PRIMARY KEY, count INTEGER NOT NULL, until INTEGER NOT NULL
);
"""
WORKBOOK_GUIDE = [
    "Open opposite positions in Nifty and Bank Nifty. Each leg uses one historical NSE lot.",
    "Each leg’s marked P&L is its futures price change multiplied by its signed quantity. BN1 is the Bank Nifty leg’s P&L. BOTH adds the two legs.",
    "Reverse after two consecutive sessions with both values below zero. A roll swaps contracts one trading session before expiry and keeps the position direction.",
]


def website_origin():
    return os.environ.get("PAIRS_SITE_ORIGIN", "").rstrip("/")


@contextmanager
def database():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            yield db
    finally:
        db.close()


def initialize_access():
    with database() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)


def password_hash(password, salt=None):
    salt = salt if salt is not None else secrets.token_bytes(16)
    return salt.hex() + ":" + scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024**2).hex()


def token_digest(raw):
    return sha256(raw.encode()).hexdigest()


def private_response(response):
    response.headers["Cache-Control"] = "no-store"


def write_origin(request: Request):
    expected = website_origin()
    origin = request.headers.get("origin")
    if expected:
        trusted = origin == expected
    else:
        local = urlsplit(origin or "")
        trusted = local.scheme == "http" and local.hostname in ("localhost", "127.0.0.1")
    if not trusted:
        raise HTTPException(403, "Origin is not allowed.")


def member(request: Request, response: Response):
    private_response(response)
    raw = request.cookies.get(COOKIE, "")
    if not raw or len(raw) != 43:
        raise HTTPException(401, "Sign in to open the pairs simulator.")
    with database() as db:
        user = db.execute("""
            SELECT u.*, s.digest FROM pairs_users u JOIN pairs_sessions s ON s.user_id=u.id
            WHERE s.digest=? AND s.expires>? AND u.active=1
        """, (token_digest(raw), int(time()))).fetchone()
    if user is None:
        raise HTTPException(401, "Your session has ended. Sign in again.")
    return user


def admin(user=Depends(member)):
    if not user["admin"]:
        raise HTTPException(403, "Administrator access is required.")
    return user


def effective_permissions(user):
    if user["admin"]:
        return ALL
    mask = user["permissions"]
    if os.environ.get("PAIRS_SHARE_FYERS_DATA") != "1":
        mask &= ~(SPOT | FUTURES)
        if os.environ.get("PAIRS_SHARE_KOTAK_DATA") != "1":
            mask &= ~WATCH
    return mask


def require_view(user, permission):
    if not effective_permissions(user) & permission:
        raise HTTPException(403, "Your account does not have access to this view.")


def describe_user(user, effective=False):
    return {
        "id": user["id"], "username": user["username"], "admin": bool(user["admin"]),
        "active": bool(user["active"]),
        "permissions": effective_permissions(user) if effective else user["permissions"],
    }


class Login(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.@-]+$")
    password: str = Field(min_length=1, max_length=128)


class NewUser(Login):
    password: str = Field(min_length=12, max_length=128)
    permissions: int = Field(ge=0, le=ALL)


class UserSettings(BaseModel):
    active: bool
    permissions: int = Field(ge=0, le=ALL)
    password: Optional[str] = Field(default=None, min_length=12, max_length=128)


@router.post("/login", dependencies=[Depends(write_origin)])
def login(data: Login, request: Request, response: Response):
    private_response(response)
    username = data.username.lower()
    now = int(time())
    with database() as db:
        db.execute("DELETE FROM pairs_login_attempts WHERE until<=?", (now,))
        tries = db.execute("SELECT count FROM pairs_login_attempts WHERE username=?", (username,)).fetchone()
        if tries and tries["count"] >= 8:
            raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
        db.execute("""
            INSERT INTO pairs_login_attempts VALUES (?,1,?)
            ON CONFLICT(username) DO UPDATE SET count=count+1
        """, (username, now + 900))
        user = db.execute("SELECT * FROM pairs_users WHERE username=?", (username,)).fetchone()
    saved = user["password"] if user else "00" * 16 + ":" + "00" * 64
    hashed = password_hash(data.password, bytes.fromhex(saved.split(":")[0]))
    if not (compare_digest(saved, hashed) and user and user["active"]):
        raise HTTPException(401, "Username or password is incorrect.")
    raw = secrets.token_urlsafe(32)
    with database() as db:
        db.execute("DELETE FROM pairs_login_attempts WHERE username=?", (username,))
        db.execute("DELETE FROM pairs_sessions WHERE expires<=? OR digest=?",
                   (now, token_digest(request.cookies.get(COOKIE, ""))))
        created = db.execute("""
            INSERT INTO pairs_sessions SELECT ?, id, ? FROM pairs_users
            WHERE id=? AND active=1 AND password=?
        """, (token_digest(raw), now + SESSION_SECONDS, user["id"], saved))
        if not created.rowcount:
            raise HTTPException(401, "Sign-in settings changed. Try again.")
    response.set_cookie(COOKIE, raw, max_age=SESSION_SECONDS, httponly=True,
                        secure=website_origin().startswith("https://"), samesite="lax")
    return describe_user(user, effective=True)


@router.post("/logout", dependencies=[Depends(write_origin)])
def logout(request: Request, response: Response):
    with database() as db:
        db.execute("DELETE FROM pairs_sessions WHERE digest=?", (token_digest(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE, secure=website_origin().startswith("https://"), httponly=True, samesite="lax")
    private_response(response)
    return {"signedOut": True}


@router.get("/me")
def me(user=Depends(member)):
    return describe_user(user, effective=True)


@router.get("/workbook")
def workbook(_=Depends(admin)):
    return {"steps": WORKBOOK_GUIDE}


@router.get("/users")
def users(_=Depends(admin)):
    with database() as db:
        return {
            "users": [describe_user(user) for user in db.execute("SELECT * FROM pairs_users ORDER BY username")],
            "fyersSharing": os.environ.get("PAIRS_SHARE_FYERS_DATA") == "1",
            "kotakSharing": os.environ.get("PAIRS_SHARE_KOTAK_DATA") == "1",
        }


@router.post("/users", status_code=201, dependencies=[Depends(write_origin)])
def create_user(data: NewUser, _=Depends(admin)):
    hashed = password_hash(data.password)
    try:
        with database() as db:
            user_id = db.execute("INSERT INTO pairs_users(username,password,permissions) VALUES (?,?,?)",
                                 (data.username.lower(), hashed, data.permissions)).lastrowid
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Username already exists.") from exc
    return {"id": user_id}


@router.put("/users/{user_id}", dependencies=[Depends(write_origin)])
def update_user(user_id: int, data: UserSettings, _=Depends(admin)):
    hashed = password_hash(data.password) if data.password else None
    with database() as db:
        result = db.execute("""
            UPDATE pairs_users SET active=?, permissions=?, password=COALESCE(?,password)
            WHERE id=? AND admin=0
        """, (data.active, data.permissions, hashed, user_id))
        if not result.rowcount:
            raise HTTPException(404, "User not found.")
        if not data.active or hashed:
            db.execute("DELETE FROM pairs_sessions WHERE user_id=?", (user_id,))
    return {"updated": True}


def bootstrap():
    parser = argparse.ArgumentParser(description="Create or reset the site administrator.")
    parser.add_argument("username")
    args = parser.parse_args()
    password = getpass("Administrator password (at least 12 characters): ")
    if password != getpass("Repeat administrator password: "):
        parser.error("Passwords did not match.")
    data = NewUser(username=args.username, password=password, permissions=ALL)
    hashed = password_hash(password)
    initialize_access()
    with database() as db:
        user = db.execute("SELECT id, username FROM pairs_users WHERE admin=1").fetchone()
        if user:
            if user["username"] != data.username.lower():
                parser.error("Use the existing administrator username.")
            db.execute("UPDATE pairs_users SET password=? WHERE id=?", (hashed, user["id"]))
            db.execute("DELETE FROM pairs_sessions WHERE user_id=?", (user["id"],))
        else:
            db.execute("INSERT INTO pairs_users(username,password,admin,permissions) VALUES (?,?,1,?)",
                       (data.username.lower(), hashed, ALL))
    print("Administrator account is ready.")


if __name__ == "__main__":
    bootstrap()
