"""Server-side FYERS login and one stored quotes batch per 3 PM session."""

import asyncio
import json
import logging
import os
import secrets
import sqlite3
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from math import isfinite
from typing import Optional
from urllib.parse import urlencode

import httpx
from Crypto.Cipher import AES
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from futures_simulator import simulate_futures
from fyers_api import INDIA_TIME, SYMBOLS, FyersClient, FyersError
from kd_reversal_study import Session, load_market_data, match_futures_sessions
import kotak_quotes
from pairs_access import admin, database, member, require_view, website_origin, write_origin, WATCH
from pairs_simulator import DB_PATH, FYERS_AUTH_API, opening_draw


router = APIRouter(prefix="/api/pairs-market")
logger = logging.getLogger(__name__)
SCHEMA = """
CREATE TABLE IF NOT EXISTS pairs_fyers_login (
    state TEXT PRIMARY KEY, session_digest TEXT NOT NULL, expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS pairs_fyers_token (
    id INTEGER PRIMARY KEY CHECK(id=1), ciphertext BLOB NOT NULL, expires TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pairs_market_runs (
    session TEXT PRIMARY KEY, status TEXT NOT NULL, received_at TEXT, payload TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS futures_contracts (
    symbol TEXT PRIMARY KEY, underlying TEXT NOT NULL, expiry TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pairs_kotak_instruments (
    symbol TEXT PRIMARY KEY REFERENCES futures_contracts(symbol), token TEXT UNIQUE NOT NULL
);
"""


def initialize_market():
    with database() as db:
        db.executescript(SCHEMA)


def config():
    return (
        os.environ.get("FYERS_APP_ID", "").strip(),
        os.environ.get("FYERS_APP_SECRET", "").strip(),
        os.environ.get("PAIRS_TOKEN_KEY", ""),
        os.environ.get("FYERS_PAIRS_REDIRECT_URI") or website_origin() + "/api/pairs-market/callback",
    )


def seal(token, secret):
    cipher = AES.new(sha256(secret.encode()).digest(), AES.MODE_GCM)
    ciphertext, tag = cipher.encrypt_and_digest(token.encode())
    return cipher.nonce + tag + ciphertext


def unseal(blob, secret):
    cipher = AES.new(sha256(secret.encode()).digest(), AES.MODE_GCM, nonce=blob[:16])
    return cipher.decrypt_and_verify(blob[32:], blob[16:32]).decode()


def token_expiry(now):
    cutoff = datetime.combine(now.date(), time(6, 30), tzinfo=INDIA_TIME)
    return cutoff + timedelta(days=1) if now >= cutoff else cutoff


@router.post("/login", dependencies=[Depends(write_origin)])
def fyers_login(user=Depends(admin)):
    app_id, secret, key, redirect = config()
    if not (app_id and secret and len(key) >= 32 and redirect.startswith(("https://", "http://localhost:", "http://127.0.0.1:"))):
        raise HTTPException(503, "Configure the FYERS app, encryption key and callback on the server.")
    state = secrets.token_urlsafe(32)
    now = datetime.now(INDIA_TIME).timestamp()
    with database() as db:
        db.execute("DELETE FROM pairs_fyers_login WHERE expires<=? OR session_digest=?", (now, user["digest"]))
        db.execute("INSERT INTO pairs_fyers_login VALUES (?,?,?)", (state, user["digest"], now + 600))
    query = urlencode({"client_id": app_id, "redirect_uri": redirect, "response_type": "code", "state": state})
    return {"url": f"{FYERS_AUTH_API}/generate-authcode?{query}"}


@router.get("/callback")
async def fyers_callback(state: str = Query("", max_length=200), auth_code: str = Query("", max_length=8192),
                         user=Depends(admin)):
    now = datetime.now(INDIA_TIME)
    with database() as db:
        used = db.execute("""
            DELETE FROM pairs_fyers_login WHERE state=? AND session_digest=? AND expires>?
        """, (state, user["digest"], now.timestamp())).rowcount
    if not used:
        raise HTTPException(400, "FYERS sign-in has expired or was started in another session.")
    destination = "/pairs-simulator?fyers="
    result = "failed"
    app_id, secret, key, _ = config()
    if auth_code and app_id and secret and len(key) >= 32:
        try:
            async with httpx.AsyncClient(timeout=15) as http:
                reply = await http.post(f"{FYERS_AUTH_API}/validate-authcode", json={
                    "grant_type": "authorization_code",
                    "appIdHash": sha256(f"{app_id}:{secret}".encode()).hexdigest(),
                    "code": auth_code,
                })
            payload = reply.json()
            if reply.is_success and payload.get("s") == "ok" and payload.get("access_token"):
                with database() as db:
                    db.execute("""
                        INSERT INTO pairs_fyers_token VALUES (1,?,?)
                        ON CONFLICT(id) DO UPDATE SET ciphertext=excluded.ciphertext, expires=excluded.expires
                    """, (seal(payload["access_token"], key), token_expiry(now).isoformat()))
                result = "connected"
        except (httpx.HTTPError, ValueError):
            pass
    return RedirectResponse(destination + result, status_code=303, headers={
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
    })


def contracts_for(db, day):
    contracts = {}
    for index in SYMBOLS:
        rows = db.execute("""
            SELECT symbol, expiry FROM futures_contracts WHERE underlying=? AND expiry>=?
            ORDER BY expiry LIMIT 2
        """, (index, day)).fetchall()
        if len(rows) != 2:
            raise ValueError(f"Add the front and following monthly {index} contracts.")
        contracts[index] = [tuple(row) for row in rows]
    return contracts


class ContractInput(BaseModel):
    expiry: date
    nifty: str = Field(pattern=r"^NSE:NIFTY[0-9]{2}[A-Z]{3}FUT$")
    banknifty: str = Field(pattern=r"^NSE:BANKNIFTY[0-9]{2}[A-Z]{3}FUT$")
    kotakNiftyToken: Optional[str] = Field(default=None, pattern=r"^[0-9]{1,18}$")
    kotakBankNiftyToken: Optional[str] = Field(default=None, pattern=r"^[0-9]{1,18}$")


@router.post("/contracts", dependencies=[Depends(write_origin)])
def add_contract(data: ContractInput, _=Depends(admin)):
    expiry = data.expiry.isoformat()
    month = data.expiry.strftime("%y%b").upper()
    if data.expiry < datetime.now(INDIA_TIME).date() or not all(
        symbol.endswith(month + "FUT") for symbol in (data.nifty, data.banknifty)
    ):
        raise HTTPException(422, "Enter future contract symbols that match the expiry month.")
    try:
        with database() as db:
            db.executemany("""
                INSERT INTO futures_contracts VALUES (?,?,?)
                ON CONFLICT(symbol) DO UPDATE SET expiry=excluded.expiry
            """, [(data.nifty, "NIFTY", expiry), (data.banknifty, "BANKNIFTY", expiry)])
            db.executemany("""
                INSERT INTO pairs_kotak_instruments VALUES (?,?)
                ON CONFLICT(symbol) DO UPDATE SET token=excluded.token
            """, [(symbol, token) for symbol, token in (
                (data.nifty, data.kotakNiftyToken), (data.banknifty, data.kotakBankNiftyToken),
            ) if token])
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Each Kotak instrument token must identify one futures contract.") from exc
    return {"saved": True}


@router.get("/admin")
def market_admin(_=Depends(admin)):
    now = datetime.now(INDIA_TIME)
    app_id, secret, key, redirect = config()
    with database() as db:
        token = db.execute("SELECT expires FROM pairs_fyers_token WHERE id=1").fetchone()
        last = db.execute("""
            SELECT session, status, detail FROM pairs_market_runs ORDER BY session DESC LIMIT 1
        """).fetchone()
        expiries = [dict(row) for row in db.execute("""
            SELECT underlying, symbol, expiry, token AS kotakToken
            FROM futures_contracts LEFT JOIN pairs_kotak_instruments USING (symbol)
            WHERE expiry>=? ORDER BY expiry, underlying
        """, (now.date().isoformat(),))]
    return {
        "configured": bool(app_id and secret and len(key) >= 32),
        "connectedUntil": token["expires"] if token and token["expires"] > now.isoformat() else None,
        "redirectUri": redirect, "scheduled": os.environ.get("PAIRS_QUOTE_SCHEDULE") == "1",
        "lastRun": dict(last) if last else None, "contracts": expiries,
        "kotakConfigured": all(kotak_quotes.config()),
    }


async def sync_kotak_contracts(today):
    found = await kotak_quotes.fetch_futures_master()
    active = {symbol: metadata for symbol, metadata in found.items() if metadata[1] >= today}
    for index in SYMBOLS:
        if sum(metadata[0] == index for metadata in active.values()) < 2:
            raise ValueError(f"Kotak did not list two active monthly contracts for {index}.")
    with database() as db:
        db.executemany("""
            INSERT INTO futures_contracts VALUES (?,?,?)
            ON CONFLICT(symbol) DO UPDATE SET expiry=excluded.expiry
        """, [(symbol, index, expiry) for symbol, (index, expiry, _) in active.items()])
        db.executemany("""
            INSERT INTO pairs_kotak_instruments VALUES (?,?)
            ON CONFLICT(symbol) DO UPDATE SET token=excluded.token
        """, [(symbol, metadata[2]) for symbol, metadata in active.items()])
    return len(active)


@router.post("/contracts/sync-kotak", dependencies=[Depends(write_origin)])
async def import_kotak_contracts(_=Depends(admin)):
    try:
        count = await sync_kotak_contracts(datetime.now(INDIA_TIME).date().isoformat())
    except ValueError as exc:
        raise HTTPException(502, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "The Kotak instrument list conflicts with saved contract tokens.") from exc
    return {"imported": count}


def stored_snapshot():
    with database() as db:
        row = db.execute("""
            SELECT payload FROM pairs_market_runs WHERE status='saved' ORDER BY session DESC LIMIT 1
        """).fetchone()
    if row is None:
        return None
    result = json.loads(row["payload"])
    result.setdefault("provider", "FYERS")
    return result


def watch_snapshot(user):
    require_view(user, WATCH)
    saved = stored_snapshot()
    if not user["admin"] and saved:
        setting = "PAIRS_SHARE_KOTAK_DATA" if saved["provider"] == "Kotak Neo" else "PAIRS_SHARE_FYERS_DATA"
        if os.environ.get(setting) != "1":
            return None
    return saved


@router.get("/snapshot")
def snapshot(user=Depends(member)):
    saved = watch_snapshot(user)
    if saved is None:
        return {"snapshot": None}
    visible = {key: saved[key] for key in ("receivedAt", "indices", "signal", "provider")}
    if not user["admin"] and visible["signal"]:
        visible["signal"] = {key: visible["signal"][key] for key in ("status", "date", "niftySide", "bankniftySide")}
    return {"snapshot": visible}


def parse_quotes(body, symbols, session):
    quotes = {}
    prior = set()
    for row in body.get("d") or []:
        try:
            values = row["v"]
            price = float(values["lp"])
            quote_date = datetime.fromtimestamp(int(values["tt"]), INDIA_TIME).date().isoformat()
            if row["s"] == "ok" and price > 0 and isfinite(price):
                if quote_date == session:
                    quotes[row["n"]] = price
                elif quote_date < session:
                    prior.add(row["n"])
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
    if not quotes and all(symbol in prior for symbol in symbols):
        return {}
    if any(symbol not in quotes for symbol in symbols):
        raise ValueError("FYERS returned an incomplete batch of current-session quotes.")
    return {symbol: quotes[symbol] for symbol in symbols}


def evaluate_saved_marks(current):
    spot, contracts, closes = load_market_data(DB_PATH)
    with database() as db:
        prior_runs = db.execute("""
            SELECT session, status, payload FROM pairs_market_runs WHERE session<? ORDER BY session
        """, (current["session"],)).fetchall()
    if not spot or spot[-1].date >= current["session"]:
        raise ValueError("Historical seed must end before the snapshot date.")
    runs = {row["session"]: row for row in prior_runs}
    day = date.fromisoformat(spot[-1].date) + timedelta(days=1)
    end = date.fromisoformat(current["session"])
    while day <= end:
        session = day.isoformat()
        run = runs.get(session)
        day += timedelta(days=1)
        if session == current["session"]:
            sample = current
        elif run and run["status"] == "saved":
            sample = json.loads(run["payload"])
        elif date.fromisoformat(session).weekday() >= 5 or (run and run["status"] == "no-session"):
            continue
        else:
            raise ValueError(f"Market data for {session} is missing. Backfill the historical closes to resume alerts.")
        spot.append(Session(session, *(sample["quotes"][symbol] for symbol in SYMBOLS.values())))
        for symbol, mark in sample["quotes"].items():
            if symbol not in SYMBOLS.values():
                closes[symbol][session] = mark
    matched, _, rolls = match_futures_sessions(spot, contracts, closes, roll_days=1)
    if matched[-1].date != current["session"]:
        raise ValueError("Saved history does not align with the current snapshot.")
    simulation = simulate_futures(
        [row.date for row in matched], {key.lower(): rows for key, rows in contracts.items()}, closes,
        rolls, opening_draw("short-nifty", None), "pair", "next-close", 0, settle_final=False,
    )
    point = simulation["points"][-1]
    reversal = point["events"]["signal"]
    side = -point["pairDirection"] if reversal else point["pairDirection"]
    return {
        "status": "reversal" if reversal else "no-reversal", "date": current["session"],
        "niftySide": "BUY" if side == 1 else "SELL", "bankniftySide": "SELL" if side == 1 else "BUY",
        "both": point["signal"]["both"], "bn": point["signal"]["bank"],
    }


async def fyers_prices(token, symbols, now):
    if token is None:
        raise ValueError("FYERS sign-in is missing or expired.")
    app_id, _, key, _ = config()
    try:
        credential = unseal(token["ciphertext"], key)
    except ValueError as exc:
        raise ValueError("FYERS sign-in needs to be renewed after the encryption key changed.") from exc
    client = FyersClient(app_id, credential)
    try:
        body = await client._get("quotes", symbols=",".join(symbols))
    finally:
        await client.close()
    return parse_quotes(body, symbols, now.date().isoformat())


async def capture_prices(token, futures, now):
    try:
        quotes = await fyers_prices(token, [*SYMBOLS.values(), *futures], now)
    except (FyersError, ValueError) as exc:
        primary_issue = str(exc)
    else:
        if quotes or not all(kotak_quotes.config()):
            return "FYERS", quotes, None
        primary_issue = "FYERS returned only prior-session prices."

    if not all(kotak_quotes.config()):
        raise ValueError(primary_issue)
    with database() as db:
        saved = {row["symbol"]: row["token"] for row in db.execute("SELECT * FROM pairs_kotak_instruments")}
    if any(symbol not in saved for symbol in futures):
        raise ValueError(f"{primary_issue} Add Kotak Neo tokens for both monthly contracts per index.")
    try:
        quotes = await kotak_quotes.fetch_quotes({symbol: saved[symbol] for symbol in futures}, now)
    except ValueError as exc:
        raise ValueError(f"{primary_issue} {exc}") from exc
    return "Kotak Neo", quotes, primary_issue


async def capture(now):
    session = now.date().isoformat()
    with database() as db:
        claimed = db.execute("INSERT OR IGNORE INTO pairs_market_runs(session,status) VALUES (?, 'started')",
                             (session,)).rowcount
    if not claimed:
        return
    received = payload = detail = None
    status = "unavailable"
    try:
        with database() as db:
            token = db.execute("SELECT * FROM pairs_fyers_token WHERE id=1 AND expires>?", (now.isoformat(),)).fetchone()
            contracts = contracts_for(db, session)
        futures = [symbol for rows in contracts.values() for symbol, _ in rows]
        provider, prices, primary_issue = await capture_prices(token, futures, now)
        received = datetime.now(INDIA_TIME).isoformat()
        if not prices:
            status, detail = "no-session", "No quotes from the current NSE session."
        else:
            indices = {}
            for index, spot_ticker in SYMBOLS.items():
                symbol, expiry = contracts[index][0]
                indices[index.lower()] = {"spot": prices[spot_ticker], "futures": prices[symbol],
                                          "contract": symbol, "expiry": expiry}
            payload = {"session": session, "receivedAt": received, "indices": indices, "quotes": prices,
                       "signal": None, "provider": provider}
            try:
                payload["signal"] = evaluate_saved_marks(payload)
            except ValueError as exc:
                detail = str(exc)
            except (sqlite3.Error, IndexError, KeyError):
                detail = "Snapshot saved. A reversal requires matching historical futures and spot data."
            if primary_issue:
                detail = " ".join(part for part in (f"Kotak Neo fallback used. {primary_issue}", detail) if part)
            status = "saved"
    except (FyersError, ValueError) as exc:
        detail = str(exc)
    with database() as db:
        db.execute("UPDATE pairs_market_runs SET status=?, received_at=?, payload=?, detail=? WHERE session=?",
                   (status, received, json.dumps(payload) if payload else None, detail, session))


async def daily_market_schedule():
    while True:
        now = datetime.now(INDIA_TIME)
        try:
            if now.weekday() < 5 and now.hour == 15 and now.minute == 0:
                await capture(now)
        except Exception:
            logger.exception("Could not persist the scheduled pairs snapshot.")
        await asyncio.sleep(5)
