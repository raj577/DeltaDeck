"""Local daily index history and the KD portfolio simulator."""

import argparse
import asyncio
import csv
import os
import secrets
import sqlite3
import sys
import webbrowser
from collections import deque
from contextlib import closing
from datetime import date, datetime, timedelta
from getpass import getpass
from hashlib import sha256
from math import isfinite
from pathlib import Path
from random import Random
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from dotenv import load_dotenv, set_key

from fyers_api import INDIA_TIME, SYMBOLS, FyersClient, FyersError


ENV_PATH = Path(__file__).with_name(".env")
DB_PATH = Path(os.environ.get("PAIRS_DB_PATH") or ENV_PATH.with_name("pairs_history.sqlite3"))
FYERS_AUTH_API = "https://api-t1.fyers.in/api/v3"
FYERS_REDIRECT = "https://trade.fyers.in/api-login/redirect-uri/index.html"
PORTFOLIOS = ((50, 25, 300_000), (100, 45, 300_000), (25, 15, 150_000), (50, 30, 150_000))
SHEET_SIGNAL_BASIS = "daily"
SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_closes (
    symbol TEXT NOT NULL,
    session TEXT NOT NULL,
    close REAL NOT NULL CHECK (close > 0),
    PRIMARY KEY (symbol, session)
);
CREATE TABLE IF NOT EXISTS portfolio_sessions (
    session TEXT PRIMARY KEY,
    nifty REAL NOT NULL,
    banknifty REAL NOT NULL,
    direction INTEGER NOT NULL CHECK (direction IN (-1, 1))
);
CREATE TABLE IF NOT EXISTS portfolio_pnl (
    quantity INTEGER NOT NULL,
    session TEXT NOT NULL,
    both REAL,
    bank REAL,
    close_recorded INTEGER NOT NULL,
    PRIMARY KEY (quantity, session)
);
"""


def connect(path):
    db = sqlite3.connect(path)
    try:
        db.executescript(SCHEMA)
    except sqlite3.Error:
        db.close()
        raise
    return db


def read_pnl(value):
    try:
        number = float(value.replace(",", "").replace("(", "-").replace(")", ""))
        return number if isfinite(number) else None
    except ValueError:
        return None


def read_portfolio(path):
    """Restore common prices and positions, plus displayed P&L for each quantity."""
    sessions = {}
    pnl = {}
    mark_side = None
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = iter(csv.reader(file))
        for row in rows:
            if row[1:5] == ["BUY DATE", "SELL DATE", "SCRIPT NAME", "QTY"]:
                break
        else:
            raise ValueError("The portfolio header is missing.")
        total_columns = [index for index, cell in enumerate(row) if cell == "TOTAL"]
        if len(total_columns) != len(PORTFOLIOS):
            raise ValueError("Expected one TOTAL column for each of the four portfolios.")
        for nifty in rows:
            if nifty[3:4] != ["NIFTY"]:
                continue
            bank = next(rows, [])
            if bank[3:4] != ["BANK NIFTY"]:
                raise ValueError("Expected Bank Nifty immediately after Nifty.")
            if (nifty[5], bank[5]) not in (("B", "S"), ("S", "B")):
                continue
            dates = [datetime.strptime(value, "%d/%m/%Y").date()
                     for value in nifty[1:3] + bank[1:3] if value.strip()]
            if not dates:
                continue
            session = max(dates).isoformat()
            direction = 1 if nifty[5] == "B" else -1
            if any(nifty[1:3]) or mark_side is None:
                # July's B/S labels change without a new marked entry or reset.
                mark_side = direction
            if session in sessions:
                # Keep the earlier close mark and use the new side after a reversal.
                sessions[session] = (*sessions[session][:2], direction)
                continue
            for quantity, total in enumerate(total_columns):
                # The unnamed leg P&L is two cells left of the combined TOTAL.
                pnl[quantity, session] = (
                    read_pnl(bank[total]), read_pnl(bank[total - 2]), bool(bank[14].strip()),
                )
            nifty_col, bank_col = (9, 6) if mark_side == 1 else (7, 8)
            marks = tuple(float(row[col].replace(",", "")) for row, col in
                          ((nifty, nifty_col), (bank, bank_col)))
            sessions[session] = (*marks, direction)
    if not sessions:
        raise ValueError("No dated Nifty and Bank Nifty pairs were found in the portfolio.")
    return (
        [(session, *values) for session, values in sorted(sessions.items())],
        [(quantity, session, *values) for (quantity, session), values in pnl.items()],
    )


def import_portfolio(path, db_path=DB_PATH):
    sessions, pnl = read_portfolio(path)
    with closing(connect(db_path)) as db, db:
        db.execute("DELETE FROM portfolio_sessions")
        db.executemany("INSERT INTO portfolio_sessions VALUES (?, ?, ?, ?)", sessions)
        db.execute("DELETE FROM portfolio_pnl")
        db.executemany("INSERT INTO portfolio_pnl VALUES (?, ?, ?, ?, ?)", pnl)
    return len(sessions)


def history_windows(start, end):
    while end >= start:
        first = max(start, end - timedelta(days=364))
        yield first, end
        end = first - timedelta(days=1)


async def sync_history(client, start, end, db_path=DB_PATH):
    gaps = []
    for first, last in history_windows(start, end):
        try:
            nifty = await client.daily_closes("NIFTY", first, last)
            bank = await client.daily_closes("BANKNIFTY", first, last)
        except FyersError as exc:
            if exc.status_code in (429, 503):
                raise
            gaps.append(f"{first} to {last}: {exc}")
            continue
        if not nifty or not bank:
            gaps.append(f"{first} to {last}: FYERS returned no closes for one or both indices.")
        elif nifty.keys() != bank.keys():
            gaps.append(f"{first} to {last}: {len(nifty.keys() ^ bank.keys())} unpaired sessions.")
        with closing(connect(db_path)) as db, db:
            db.executemany(
                """INSERT INTO daily_closes VALUES (?, ?, ?)
                   ON CONFLICT (symbol, session) DO UPDATE SET close = excluded.close""",
                [(symbol, session.isoformat(), close)
                 for symbol, bars in (("NIFTY", nifty), ("BANKNIFTY", bank))
                 for session, close in bars.items()],
            )
    return gaps


def coverage(db):
    return [dict(zip(("symbol", "sessions", "start", "end"), row))
            for row in db.execute("""
                SELECT symbol, COUNT(*), MIN(session), MAX(session)
                FROM daily_closes GROUP BY symbol ORDER BY symbol
            """)]


def negative_streak(streak, both, bank):
    return streak + 1 if both is not None and bank is not None and both < 0 and bank < 0 else 0


def opening_draw(entry, seed):
    if entry == "random":
        seed = secrets.randbits(32) if seed is None else seed
        return {"niftyDirection": Random(seed).choice((-1, 1)), "seed": seed}
    return {"niftyDirection": -1 if entry == "short-nifty" else 1, "seed": None}


def verify_two_day(observations, basis):
    """Test the rule on the displayed CSV P&L under the recorded positions."""
    previous_side = None
    previous_date = None
    previous_both = previous_bank = None
    last_displayed_both = last_displayed_bank = 0
    streak = 0
    signals, recorded = [], []
    for session, side, both, bank, close_recorded in observations:
        raw_both, raw_bank = both, bank
        reversal = previous_side is not None and side != previous_side
        if basis == "daily":
            both = both - last_displayed_both if both is not None and last_displayed_both is not None else None
            bank = bank - last_displayed_bank if bank is not None and last_displayed_bank is not None else None
        streak = negative_streak(streak, both, bank)
        if streak == 2:
            signals.append(session)
        if reversal:
            recorded.append({
                "date": session, "previousDate": previous_date, "matched": streak == 2,
                "previousBoth": previous_both, "previousBank": previous_bank,
                "both": both, "bank": bank, "closeRecorded": bool(close_recorded),
            })
            streak = 0
        previous_date, previous_side = session, side
        if reversal:
            previous_both = previous_bank = None
        else:
            previous_both, previous_bank = both, bank
        last_displayed_both, last_displayed_bank = (0, 0) if reversal and close_recorded else (raw_both, raw_bank)
    recorded_dates = {row["date"] for row in recorded}
    return {
        "recorded": recorded, "signals": signals,
        "extraSignals": [date for date in signals if date not in recorded_dates],
    }


def simulate(bars, quantity, mode, lookback=9, basis=SHEET_SIGNAL_BASIS, execution="pair", initial_side=1):
    nifty_qty, bank_qty, capital = PORTFOLIOS[quantity]
    bank_only = execution == "banknifty"
    position_sign = -1 if bank_only else 1
    side = pending = 0
    total = peak = drawdown = 0.0
    last = None
    entry = None
    streak = 0
    ratios = deque(maxlen=lookback)
    points, changes = [], []
    for session, nifty, bank, recorded_side in bars:
        pair_day_pnl = 0.0
        bank_day_pnl = 0.0
        if last:
            bank_day_pnl = -side * bank_qty * (bank - last[1])
            pair_day_pnl = side * nifty_qty * (nifty - last[0]) + bank_day_pnl
        day_pnl = bank_day_pnl if bank_only else pair_day_pnl
        total += day_pnl
        peak = max(peak, total)
        drawdown = max(drawdown, peak - total)
        new_side = recorded_side if mode == "replay" else pending
        signal = None
        if mode == "two-day":
            new_side = side or initial_side
            # The sheet compares the change in marked P&L from the prior session.
            both, bank_leg = pair_day_pnl, bank_day_pnl
            if basis == "trade" and entry is not None:
                bank_leg = -side * bank_qty * (bank - entry[1])
                both = side * nifty_qty * (nifty - entry[0]) + bank_leg
            both, bank_leg = round(both, 2), round(bank_leg, 2)
            streak = negative_streak(streak, both, bank_leg)
            signal = {"both": both, "bank": bank_leg, "streak": streak}
            if streak == 2:
                new_side = -side
        if new_side != side:
            change = {"date": session, "direction": position_sign * new_side, "pnl": round(total, 2)}
            if mode == "two-day":
                change["signal"] = signal if side else None
                entry = nifty, bank
                streak = 0
            changes.append(change)
        side = new_side
        point = {"date": session, "direction": position_sign * side, "nifty": nifty, "banknifty": bank,
                 "dailyPnl": round(day_pnl, 2), "pnl": round(total, 2)}
        if signal is not None:
            point["signal"] = signal
        points.append(point)
        last = nifty, bank
        if mode == "ratio":
            ratio = nifty / bank
            ratios.append(ratio)
            if len(ratios) == lookback:
                mean = sum(ratios) / lookback
                if ratio != mean:
                    pending = 1 if ratio > mean else -1
    return {"points": points, "changes": changes, "execution": execution, "capital": capital, "pnl": round(total, 2),
            "returnPct": round(100 * total / capital, 2), "maxDrawdown": round(drawdown, 2)}


def run_simulation(
    source, mode, quantity, lookback, db_path=DB_PATH, basis=SHEET_SIGNAL_BASIS, execution="pair",
    entry="long-nifty", seed=None,
):
    with closing(connect(db_path)) as db:
        available = coverage(db)
        replay = db.execute("SELECT * FROM portfolio_sessions ORDER BY session").fetchall()
        verification = None
        if source == "portfolio":
            bars = replay
            if mode == "two-day":
                observations = db.execute("""
                    SELECT s.session, s.direction, p.both, p.bank, p.close_recorded
                    FROM portfolio_sessions AS s JOIN portfolio_pnl AS p ON p.session = s.session
                    WHERE p.quantity = ? ORDER BY s.session
                """, (quantity,)).fetchall()
                if observations:
                    verification = verify_two_day(observations, basis)
        else:
            bars = db.execute("""
                SELECT a.session, a.close, b.close, NULL
                FROM daily_closes AS a JOIN daily_closes AS b ON b.session = a.session
                WHERE a.symbol = 'NIFTY' AND b.symbol = 'BANKNIFTY'
                ORDER BY a.session
            """).fetchall()
            if mode == "replay":
                sides = {row[0]: row[3] for row in replay}
                bars = [(*row[:3], sides.get(row[0])) for row in bars
                        if replay and replay[0][0] <= row[0] <= replay[-1][0]]
                bar_dates = {row[0] for row in bars}
                missing_signals = []
                previous_side = 0
                for session, _, _, side in replay:
                    if side != previous_side and session not in bar_dates:
                        missing_signals.append(session)
                    previous_side = side
                if bars and missing_signals:
                    raise ValueError(f"Missing paired FYERS closes on trade dates: {', '.join(missing_signals)}.")
                side = 0
                filled_bars = []
                for session, nifty, bank, recorded_side in bars:
                    side = recorded_side if recorded_side is not None else side
                    filled_bars.append((session, nifty, bank, side))
                bars = filled_bars
    opening = opening_draw(entry, seed) if mode == "two-day" else None
    initial_side = opening["niftyDirection"] if opening else 1
    result = simulate(bars, quantity, mode, lookback, basis, execution, initial_side)
    return {**result, "coverage": available, "verification": verification, "opening": opening}


def fyers_login(app_id):
    if not sys.stdin.isatty():
        raise ValueError("Open this command in a local interactive terminal to enter credentials privately.")
    app_secret = getpass("FYERS App Secret (hidden): ").strip()
    if not app_secret:
        raise ValueError("The App Secret is required.")
    redirect_uri = os.getenv("FYERS_REDIRECT_URI", "").strip() or FYERS_REDIRECT
    state = secrets.token_urlsafe(24)
    query = urlencode({"client_id": app_id, "redirect_uri": redirect_uri,
                       "response_type": "code", "state": state})
    login_url = f"{FYERS_AUTH_API}/generate-authcode?{query}"
    if not webbrowser.open(login_url):
        print(f"Open this FYERS login URL in your browser:\n{login_url}")
    print("After login, copy the complete address from the FYERS redirect page.")
    callback = urlsplit(getpass("Paste the redirect URL here (hidden): ").strip())
    expected = urlsplit(redirect_uri)
    if (callback.scheme, callback.netloc, callback.path) != (expected.scheme, expected.netloc, expected.path):
        raise ValueError("The returned address must match the redirect URL registered with FYERS.")
    fields = parse_qs(callback.query)
    if fields.get("state") != [state] or len(fields.get("auth_code", [])) != 1:
        raise ValueError("The redirected URL must contain the authorization code and the state from this login.")
    try:
        response = httpx.post(f"{FYERS_AUTH_API}/validate-authcode", json={
            "grant_type": "authorization_code",
            "appIdHash": sha256(f"{app_id}:{app_secret}".encode()).hexdigest(),
            "code": fields["auth_code"][0],
        }, timeout=15)
        payload = response.json()
    except (httpx.RequestError, ValueError) as exc:
        raise ValueError("Could not complete the token exchange with FYERS.") from exc
    if not response.is_success or not isinstance(payload, dict) or payload.get("s") != "ok":
        code = payload.get("code") if isinstance(payload, dict) else None
        if not isinstance(code, int):
            code = response.status_code
        raise ValueError(f"FYERS rejected the token exchange (code {code}). Check your App Secret and try a fresh login.")
    token = payload.get("access_token")
    if not isinstance(token, str) or not token.strip():
        raise ValueError("FYERS returned no access token.")
    set_key(ENV_PATH, "FYERS_ACCESS_TOKEN", token.strip())
    print("Saved the FYERS access token in backend/.env.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("auth", help="Sign into FYERS and save the market-data access token.")
    history = commands.add_parser("sync", help="Import FYERS daily index closes into SQLite.")
    today = datetime.now(INDIA_TIME).date()
    start_day = 28 if (today.month, today.day) == (2, 29) else today.day
    ten_years_ago = today.replace(year=today.year - 10, day=start_day)
    history.add_argument("--start", type=date.fromisoformat, default=ten_years_ago)
    history.add_argument("--end", type=date.fromisoformat, default=today - timedelta(days=1))
    portfolio = commands.add_parser("import-portfolio", help="Import KD CSV dates, positions and marks.")
    portfolio.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.command == "import-portfolio":
        print(f"Saved {import_portfolio(args.file)} dated portfolio sessions to {DB_PATH}.")
        return
    load_dotenv(ENV_PATH)
    app_id, token = (os.getenv(key, "").strip() for key in ("FYERS_APP_ID", "FYERS_ACCESS_TOKEN"))
    if args.command == "auth":
        if not app_id:
            parser.error("Set FYERS_APP_ID in backend/.env first.")
        try:
            fyers_login(app_id)
        except (ValueError, OSError) as exc:
            parser.exit(1, f"{exc}\n")
        except (EOFError, KeyboardInterrupt):
            parser.exit(1, "\nFYERS login was cancelled.\n")
        return
    if not args.start <= args.end < today:
        parser.error("Use a date range ending before today's India session.")
    if not app_id or not token:
        parser.error("Set FYERS_APP_ID and FYERS_ACCESS_TOKEN in backend/.env to import FYERS history.")

    async def sync():
        client = FyersClient(app_id, token)
        try:
            return await sync_history(client, args.start, args.end)
        finally:
            await client.close()

    print(f"Requested FYERS daily history from {args.start} to {args.end}.")
    try:
        gaps = asyncio.run(sync())
    except FyersError as exc:
        parser.exit(1, f"{exc}\nCompleted windows are retained in SQLite.\n")
    with closing(connect(DB_PATH)) as db:
        for row in coverage(db):
            print(f"{row['symbol']}: {row['sessions']} saved sessions, {row['start']} to {row['end']}.")
        for label, start, end in (
            ("beginning", args.start, min(args.start + timedelta(days=7), args.end)),
            ("end", max(args.start, args.end - timedelta(days=7)), args.end),
        ):
            symbols_found = db.execute("""
                SELECT COUNT(DISTINCT symbol) FROM daily_closes WHERE session BETWEEN ? AND ?
            """, (start.isoformat(), end.isoformat())).fetchone()[0]
            if symbols_found != len(SYMBOLS):
                gaps.append(f"The database lacks closes for one or both indices near the {label} of the requested range.")
    if gaps:
        parser.exit(1, "\n".join(gaps) + "\n")
    print(f"Saved FYERS daily closes to {DB_PATH}.")


if __name__ == "__main__":
    main()
