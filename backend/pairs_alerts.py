"""Run the local 3 PM IST FYERS reversal check and post a Windows notification."""

import argparse
import asyncio
import base64
import json
import sqlite3
import subprocess
from contextlib import closing
from datetime import date, datetime, time, timedelta
from math import isfinite

import httpx
from dotenv import dotenv_values

from futures_simulator import simulate_futures
from fyers_api import INDIA_TIME, SYMBOLS, FyersError
from fyers_futures import refresh_futures
from kd_reversal_study import PacedFyersClient, load_market_data, match_futures_sessions, refresh_spot
from pairs_simulator import DB_PATH, ENV_PATH, opening_draw


CHECK_TIME = time(15)
OPENING = "short-nifty"
CHECKS_TABLE = """
CREATE TABLE IF NOT EXISTS pairs_alert_checks (
    session TEXT PRIMARY KEY, payload TEXT NOT NULL, notified INTEGER NOT NULL DEFAULT 0
);
"""


def powershell(script, stdin=""):
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        input=stdin, encoding="utf-8", capture_output=True, timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise ValueError("Windows could not complete the desktop notification.")
    return result.stdout.strip()


def is_expired(token, now):
    if not token:
        return True
    try:
        body = token.split(".")[1]
        exp = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))["exp"]
        return now.timestamp() >= float(exp)
    except (IndexError, KeyError, TypeError, ValueError):
        return False


async def snapshot_mark(client, ticker, cutoff):
    start = cutoff - timedelta(minutes=5)
    epoch = int(start.timestamp())
    data = await client._get(
        "history", symbol=ticker, resolution="5", date_format=0,
        range_from=epoch, range_to=int(cutoff.timestamp()) - 1, cont_flag=0,
    )
    for candle in data.get("candles") or []:
        try:
            mark = float(candle[4])
            if int(candle[0]) == epoch and isfinite(mark) and mark > 0:
                return mark
        except (TypeError, IndexError, ValueError, OverflowError):
            continue
    return None


async def marks_at(app_id, token, tickers, cutoff):
    client = PacedFyersClient(app_id, token)
    try:
        marks = {}
        for name, ticker in tickers.items():
            for attempt in range(3):
                await asyncio.sleep(1.2 if attempt == 0 else 4)
                mark = await snapshot_mark(client, ticker, cutoff)
                if mark is not None:
                    break
            marks[name] = mark
        return marks
    finally:
        await client.close()


def opening_contracts(contracts, day):
    # On expiry day the strategy is already in the incoming contract.
    result = {}
    for index in SYMBOLS:
        result[index] = next((symbol for symbol, expiry in contracts[index] if expiry > day), None)
        if result[index] is None:
            raise ValueError(f"No cached monthly contract for {index} on {day}.")
    return result


def evaluate_snapshot(spot, contracts, closes, day, spot_marks, futures_marks, held):
    spot = [row for row in spot if row.date < day]
    if not spot:
        raise ValueError("No prior daily marks are available for the alert.")
    spot.append(type(spot[-1])(day, spot_marks["NIFTY"], spot_marks["BANKNIFTY"]))
    for index, symbol in held.items():
        closes[symbol][day] = futures_marks[index]
    matched, _, rolls = match_futures_sessions(spot, contracts, closes, roll_days=1)
    if matched[-1].date != day:
        raise ValueError("Today's four FYERS marks do not align with the completed session history.")
    result = simulate_futures(
        [row.date for row in matched], {key.lower(): items for key, items in contracts.items()},
        closes, rolls, opening_draw(OPENING, None), "pair", "next-close", 0, settle_final=False,
    )
    last = result["points"][-1]
    signal = last["events"]["signal"]
    side = -last["pairDirection"] if signal else last["pairDirection"]
    return {
        "status": "reversal" if signal else "no-reversal", "date": day, "asOf": "15:00 IST",
        "both": last["signal"]["both"], "bn": last["signal"]["bank"], "streak": last["signal"]["streak"],
        "niftySide": "BUY" if side == 1 else "SELL", "bankniftySide": "SELL" if side == 1 else "BUY",
        "spot": spot_marks, "futures": futures_marks, "contracts": held, "opening": OPENING,
    }


def check_prices(db_path, cutoff, app_id, token, refresh):
    target = cutoff.date()
    day = target.isoformat()
    spot_marks = asyncio.run(marks_at(app_id, token, SYMBOLS, cutoff))
    if all(value is None for value in spot_marks.values()):
        return {"status": "no-session", "date": day, "asOf": "15:00 IST"}
    if any(value is None for value in spot_marks.values()):
        raise ValueError("FYERS did not return both completed 3 PM spot candles.")
    spot, contracts, closes = load_market_data(db_path)
    if refresh:
        last_spot = max(date.fromisoformat(row.date) for row in spot)
        yesterday = target - timedelta(days=1)
        # The API only refreshes completed sessions. Keep the 3 PM snapshot separate.
        if last_spot < yesterday:
            asyncio.run(refresh_spot(app_id, token, last_spot + timedelta(days=1), yesterday, db_path))
        last_futures = min(max(day for symbol, _ in contracts[index] for day in closes[symbol]) for index in SYMBOLS)
        if date.fromisoformat(last_futures) < yesterday:
            refresh_futures(app_id, token, date.fromisoformat(last_futures) - timedelta(days=3),
                            yesterday, db_path, missing_only=True)
        spot, contracts, closes = load_market_data(db_path)
        prior = max((row.date for row in spot if row.date < day), default=None)
        if prior is None or any(max(session for symbol, _ in contracts[index] for session in closes[symbol]) < prior
                                for index in SYMBOLS):
            raise ValueError("The completed futures history is missing a session needed for the signal.")
    held = opening_contracts(contracts, day)
    futures_marks = asyncio.run(marks_at(app_id, token, held, cutoff))
    if any(value is None for value in futures_marks.values()):
        raise ValueError("FYERS did not return both completed 3 PM futures candles.")
    return evaluate_snapshot(spot, contracts, closes, day, spot_marks, futures_marks, held)


def latest_check(db_path=DB_PATH):
    if not db_path.is_file():
        return None
    with closing(sqlite3.connect(db_path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='pairs_alert_checks' AND type='table'").fetchone():
            return None
        row = db.execute("SELECT payload, notified FROM pairs_alert_checks ORDER BY session DESC LIMIT 1").fetchone()
    return {**json.loads(row[0]), "notified": bool(row[1])} if row else None


def deliver_toast(check):
    message = (f"{check['niftySide']} Nifty / {check['bankniftySide']} Bank Nifty. "
               f"BOTH {check['both']:,.2f}; BN {check['bn']:,.2f}. Provisional 3 PM signal.")
    powershell(
        "$ErrorActionPreference='Stop'; $message=[Console]::In.ReadToEnd(); "
        "$app='{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'; "
        "$manager=[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]; "
        "$template=[Windows.UI.Notifications.ToastTemplateType,Windows.UI.Notifications,ContentType=WindowsRuntime]; "
        "$xml=$manager::GetTemplateContent($template::ToastText02); $text=$xml.GetElementsByTagName('text'); "
        "$text.Item(0).AppendChild($xml.CreateTextNode('DeltaDeck reversal signal')) | Out-Null; "
        "$text.Item(1).AppendChild($xml.CreateTextNode($message)) | Out-Null; "
        "$toast=[Windows.UI.Notifications.ToastNotification,Windows.UI.Notifications,ContentType=WindowsRuntime]::new($xml); "
        "$toast.Tag='kd-reversal'; $manager::CreateToastNotifier($app).Show($toast)",
        message,
    )


def save_check(db_path, check):
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(CHECKS_TABLE)
        db.execute("""
            INSERT INTO pairs_alert_checks(session, payload) VALUES (?, ?)
            ON CONFLICT(session) DO UPDATE SET payload=excluded.payload
        """, (check["date"], json.dumps(check)))
        if check["status"] == "reversal":
            # Keep the SQLite write lock until the toast is posted to prevent duplicate alerts.
            sent = db.execute("SELECT notified FROM pairs_alert_checks WHERE session=?", (check["date"],)).fetchone()[0]
            if not sent:
                try:
                    deliver_toast(check)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    check["deliveryError"] = "Windows notification unavailable; the signal is saved in the dashboard."
                    db.execute("UPDATE pairs_alert_checks SET payload=? WHERE session=?",
                               (json.dumps(check), check["date"]))
                else:
                    db.execute("UPDATE pairs_alert_checks SET notified=1 WHERE session=?", (check["date"],))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "status"))
    parser.add_argument("--date", type=date.fromisoformat, help="Historical session, with --dry-run only.")
    parser.add_argument("--dry-run", action="store_true", help="Check without saving or posting a notification.")
    args = parser.parse_args()
    if args.date and not args.dry_run:
        parser.error("--date requires --dry-run.")
    if args.command == "status":
        print(json.dumps(latest_check()))
        return
    now = datetime.now(INDIA_TIME)
    target = args.date or now.date()
    cutoff = datetime.combine(target, CHECK_TIME, tzinfo=INDIA_TIME)
    if args.command == "run" and now < cutoff:
        print(json.dumps({"status": "too-early", "date": target.isoformat()}))
        return
    cfg = dotenv_values(ENV_PATH)
    app_id = (cfg.get("FYERS_APP_ID") or "").strip()
    if not app_id:
        parser.error("Set FYERS_APP_ID in backend/.env.")
    try:
        token = (cfg.get("FYERS_ACCESS_TOKEN") or "").strip()
        if is_expired(token, now):
            raise ValueError("Sign in to FYERS after 6:30 AM IST using the local pairs_simulator.py auth command.")
        check = check_prices(DB_PATH, cutoff, app_id, token, refresh=not args.dry_run)
        if not args.dry_run:
            save_check(DB_PATH, check)
        print(json.dumps(check))
    except (FyersError, ValueError, OSError, sqlite3.Error, httpx.RequestError) as exc:
        if args.command == "run" and not args.dry_run:
            save_check(DB_PATH, {"status": "unavailable", "date": target.isoformat(), "asOf": "15:00 IST",
                                 "detail": str(exc)})
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
