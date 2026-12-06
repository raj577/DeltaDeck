"""Download FYERS monthly index futures by contract and expiry."""

import sqlite3
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from math import isfinite

import httpx

from pairs_simulator import DB_PATH, INDIA_TIME, SYMBOLS, history_windows


EXPIRED = "history/fno/expired/"


def request(http, endpoint, **params):
    for delay in (1.2, 5, 15, 30):
        time.sleep(delay)
        response = http.get(endpoint, params=params)
        if response.status_code != 429:
            break
    try:
        body = response.json()
    except ValueError as exc:
        raise ValueError(f"FYERS returned an unreadable response (HTTP {response.status_code}).") from exc
    if not response.is_success or body.get("s") not in ("ok", "no_data"):
        code = body.get("code")
        raise ValueError(f"FYERS rejected {endpoint} (HTTP {response.status_code}, code {code}).")
    return body


def save_contract(db, underlying, symbol, expiry, candles, start, end):
    entries = {}
    conflicts = []
    for candle in sorted(candles, key=lambda row: row[0]):
        day = datetime.fromtimestamp(candle[0], INDIA_TIME).date()
        prices = tuple(float(value) for value in candle[1:5])
        if not start <= day <= end or not all(isfinite(value) and value > 0 for value in prices):
            raise ValueError(f"Unexpected candle date or price for {symbol}: {day}")
        volume = candle[5]
        open_interest = candle[6] if len(candle) > 6 else None
        values = (*prices, volume, open_interest)
        # Keep the earliest daily timestamp and preserve both versions when fields conflict.
        previous = entries.setdefault(day.isoformat(), (candle[0], *values))
        if previous[1:] != values:
            conflicts.append((symbol, day.isoformat(), *previous))
            conflicts.append((symbol, day.isoformat(), candle[0], *values))
    with db:
        db.execute("""
            INSERT INTO futures_contracts (symbol, underlying, expiry) VALUES (?, ?, ?)
            ON CONFLICT(symbol) DO UPDATE SET underlying=excluded.underlying, expiry=excluded.expiry
        """, (symbol, underlying, expiry.isoformat()))
        db.executemany("""
            INSERT INTO futures_daily_candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, session) DO UPDATE SET
                open=excluded.open, high=excluded.high, low=excluded.low, close=excluded.close,
                volume=excluded.volume, open_interest=COALESCE(excluded.open_interest, open_interest)
        """, [(symbol, day, *row[1:]) for day, row in entries.items()])
        db.executemany("""
            INSERT OR IGNORE INTO futures_candle_variants VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, conflicts)
    if conflicts:
        print(f"{symbol}: retained both versions on {len({row[1] for row in conflicts})} conflicting dates.", flush=True)
    return len(entries)


def fetch(http, db, start, end, missing_only):
    errors = []
    for underlying, ticker in SYMBOLS.items():
        expired_contracts = []
        for first, last in reversed(list(history_windows(start, end))):
            body = request(http, EXPIRED + "expiry-dates", symbol=ticker, date_format=1,
                           range_from=first.isoformat(), range_to=last.isoformat())
            expired_contracts.extend(date.fromisoformat(value)
                                     for value in body.get("data", {}).get("expiry_dates", {}).get("futures", []))
        for expiry in sorted(set(expired_contracts)):
            if missing_only and db.execute("""
                SELECT 1 FROM futures_contracts AS a JOIN futures_daily_candles AS b USING (symbol)
                WHERE a.underlying=? AND a.expiry=? AND b.session=?
            """, (underlying, expiry.isoformat(), expiry.isoformat())).fetchone():
                continue
            try:
                discovered = request(http, EXPIRED + "underlying-symbols",
                                     symbol=ticker, expiry_date=expiry.isoformat())
                contracts = discovered.get("data", {}).get("contracts", {}).get("futures", [])
                if not contracts:
                    raise ValueError(f"{underlying} has no futures symbol for {expiry}")
                first = max(start, expiry - timedelta(days=110))
                for symbol in contracts:
                    history = request(http, EXPIRED + "historical-data", symbol=symbol, resolution="1D",
                                      date_format=1, range_from=first.isoformat(), range_to=expiry.isoformat(),
                                      include_oi=1, include_greeks=0)
                    count = save_contract(db, underlying, symbol, expiry, history.get("candles", []), first, expiry)
                    if not count:
                        raise ValueError(f"{symbol} returned no daily candles")
                    print(f"{symbol}: {count} candles, expiry {expiry}", flush=True)
            except (ValueError, httpx.RequestError) as error:
                errors.append(f"{underlying}, {expiry}: {error}")
                print(errors[-1], flush=True)
        active = request(http, "futures-chain", symbol=ticker).get("data", [])
        for contract in active:
            if not contract.get("expiry"):
                continue
            symbol = contract["symbol"]
            expiry = datetime.fromtimestamp(int(contract["expiry"]), INDIA_TIME).date()
            if expiry <= end:
                continue
            first = max(start, expiry - timedelta(days=110))
            if first > end:
                continue
            history = request(http, "history", symbol=symbol, resolution="1D", date_format=1,
                              range_from=first.isoformat(), range_to=end.isoformat(), cont_flag=0)
            count = save_contract(db, underlying, symbol, expiry, history.get("candles", []), first, end)
            print(f"{symbol}: {count} candles, active expiry {expiry}", flush=True)
    return errors


def refresh_futures(app_id, token, start, end, db_path=DB_PATH, missing_only=False):
    with closing(sqlite3.connect(db_path)) as db, httpx.Client(
        base_url="https://api-t1.fyers.in/data/", headers={"Authorization": f"{app_id}:{token}", "version": "3"},
        timeout=20,
    ) as http:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS futures_contracts (
                symbol TEXT PRIMARY KEY, underlying TEXT NOT NULL, expiry TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS futures_daily_candles (
                symbol TEXT NOT NULL REFERENCES futures_contracts(symbol),
                session TEXT NOT NULL,
                open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
                volume INTEGER, open_interest INTEGER,
                PRIMARY KEY (symbol, session)
            );
            CREATE TABLE IF NOT EXISTS futures_candle_variants (
                symbol TEXT NOT NULL REFERENCES futures_contracts(symbol),
                session TEXT NOT NULL, epoch INTEGER NOT NULL,
                open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
                volume INTEGER, open_interest INTEGER,
                PRIMARY KEY (symbol, session, epoch, open, high, low, close)
            );
        """)
        return fetch(http, db, start, end, missing_only)
