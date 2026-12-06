"""Study what happens after the KD two-day reversal signal in spot and futures."""

import argparse
import asyncio
import csv
import json
import os
import sqlite3
from bisect import bisect_left
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

from fyers_api import INDIA_TIME, FyersClient, FyersError
from fyers_futures import refresh_futures
from pairs_simulator import (
    DB_PATH, ENV_PATH, PORTFOLIOS, SHEET_SIGNAL_BASIS, connect, negative_streak, read_pnl,
    simulate, sync_history,
)


HORIZONS = (1, 5, 10)


@dataclass(frozen=True)
class Session:
    date: str
    nifty: float
    banknifty: float


def audit_sheet(path):
    """Score the newer export's displayed signals under its recorded positions."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.reader(file))
    for i, header in enumerate(rows):
        if "SCRIPT NAME" in header and "BOTH" in header and "BN" in header:
            script = header.index("SCRIPT NAME")
            both_col = header.index("BOTH", script)
            bank_col = header.index("BN", both_col)
            booked_col = header.index("PROFIT", bank_col)
            break
    else:
        raise ValueError("Expected a Portfolio export with SCRIPT NAME, BOTH, BN and PROFIT headings.")

    previous_side = None
    streak = 0
    sessions, signals, recorded, booked = [], [], [], []
    seen = set()
    for nifty_row, bank_row in zip(rows[i + 1:], rows[i + 2:]):
        if nifty_row[script:script+1] not in (["NIFTY"], ["NIFTY 50"]) or bank_row[script:script+1] != ["BANK NIFTY"]:
            continue
        dates = []
        for row in (nifty_row, bank_row):
            for value in row[script - 2:script]:
                try:
                    dates.append(datetime.strptime(value.strip(), "%d/%m/%Y").date())
                except ValueError:
                    continue
        side = nifty_row[script + 2]
        if not dates or side not in ("B", "S"):
            continue
        day = max(dates).isoformat()
        pnl = read_pnl(bank_row[booked_col])
        if pnl is not None:
            booked.append(pnl)
        if previous_side is not None and side != previous_side:
            recorded.append(day)
            streak = 0
        if day not in seen:
            streak = negative_streak(streak, read_pnl(bank_row[both_col]), read_pnl(bank_row[bank_col]))
            if streak == 2:
                signals.append(day)
            sessions.append(day)
            seen.add(day)
        previous_side = side
    if not sessions:
        raise ValueError("No dated positions were found in the sheet export.")
    if sessions != sorted(sessions):
        raise ValueError("The dated portfolio rows must be in chronological order.")
    preceding = dict(zip(sessions[1:], sessions))
    signal_dates = set(signals)
    same_session = [day for day in recorded if day in signal_dates]
    next_session = [day for day in recorded if day not in signal_dates and preceding.get(day) in signal_dates]
    unmatched = [day for day in recorded if day not in same_session and day not in next_session]
    return {"start": sessions[0], "end": sessions[-1], "sessions": len(sessions), "bookedEntries": len(booked),
            "reportedPnl": round(sum(booked), 2), "signals": signals, "recordedReversals": recorded,
            "sameSessionMatches": same_session, "nextSessionMatches": next_session, "unmatchedReversals": unmatched}


def load_market_data(db_path):
    with closing(sqlite3.connect(db_path)) as db:
        spot = [Session(*row) for row in db.execute("""
            SELECT n.session, n.close, b.close
            FROM daily_closes AS n JOIN daily_closes AS b USING (session)
            WHERE n.symbol='NIFTY' AND b.symbol='BANKNIFTY' ORDER BY n.session
        """)]
        contracts, closes = defaultdict(list), defaultdict(dict)
        for underlying, symbol, expiry in db.execute("""
            SELECT underlying, symbol, expiry FROM futures_contracts ORDER BY underlying, expiry
        """):
            contracts[underlying].append((symbol, expiry))
        for symbol, session, close in db.execute("SELECT symbol, session, close FROM futures_daily_candles"):
            closes[symbol][session] = close
    return spot, contracts, closes


def match_futures_sessions(spot, contracts, closes, roll_days):
    limits = []
    for index in ("NIFTY", "BANKNIFTY"):
        available = [day for symbol, _ in contracts[index] for day in closes[symbol]]
        if not available:
            raise ValueError(f"No saved futures closes for {index}.")
        limits.append((min(available), max(available)))
    start = max(first for first, _ in limits)
    end = min(last for _, last in limits)
    matched_spot = [row for row in spot if start <= row.date <= end]
    dates = [row.date for row in matched_spot]
    if not dates:
        raise ValueError("No overlapping spot and futures sessions.")
    nifty, nifty_rolls = rolled_levels(dates, contracts["NIFTY"], closes, roll_days)
    bank, bank_rolls = rolled_levels(dates, contracts["BANKNIFTY"], closes, roll_days)
    futures = [Session(*row) for row in zip(dates, nifty, bank)]
    return matched_spot, futures, {"nifty": nifty_rolls, "banknifty": bank_rolls}


def load_history(db_path, roll_days):
    spot, contracts, closes = load_market_data(db_path)
    matched_spot, futures, rolls = match_futures_sessions(spot, contracts, closes, roll_days)
    return spot, matched_spot, futures, rolls


def rolled_levels(dates, contracts, closes, roll_days):
    """Build a same-contract P&L series, moving to the next contract after the roll close."""
    current = next((i for i, (_, expiry) in enumerate(contracts) if expiry >= dates[0]), None)
    if current is None:
        raise ValueError(f"No active contract on {dates[0]}.")
    levels, rolls = [], []
    previous_day = None
    for i, day in enumerate(dates):
        symbol, expiry = contracts[current]
        marks = closes[symbol]
        if day not in marks or (previous_day is not None and previous_day not in marks):
            raise ValueError(f"Missing same-contract closes for {symbol} around {day}.")
        if previous_day is None:
            levels.append(marks[day])
        else:
            levels.append(levels[-1] + marks[day] - marks[previous_day])
        roll_index = max(0, bisect_left(dates, expiry) - roll_days)
        if expiry <= dates[-1] and i == roll_index and i < len(dates) - 1:
            if current + 1 == len(contracts):
                raise ValueError(f"No contract after {symbol}.")
            next_symbol, _ = contracts[current + 1]
            if day not in closes[next_symbol]:
                raise ValueError(f"Missing {next_symbol} close on roll date {day}.")
            rolls.append({"date": day, "outgoing": symbol, "incoming": next_symbol,
                          "exit": marks[day], "entry": closes[next_symbol][day]})
            current += 1
        previous_day = day
    return levels, rolls


def trade_pnl(levels, sides, delay):
    total = peak = drawdown = 0.0
    for i in range(1 + delay, len(levels)):
        total += sides[i - 1 - delay] * (levels[i] - levels[i - 1])
        peak = max(peak, total)
        drawdown = max(drawdown, peak - total)
    return {"grossPnl": round(total, 2), "maxDrawdown": round(drawdown, 2)}


def direction(value):
    rounded = round(value, 2)
    return (rounded > 0) - (rounded < 0)


def event_metrics(levels, sides, events, horizon):
    """Score directional changes and positive follow-through separately."""
    wins = eligible = turns = trend_trials = baseline_turns = baseline_trials = 0
    signed_returns = []
    for i in range(1, len(levels) - horizon):
        after = levels[i + horizon] - levels[i]
        if i in events:
            signed = round(sides[i] * after, 2)
            signed_returns.append(signed)
            eligible += 1
            wins += signed > 0
        if i < horizon:
            continue
        prior_direction = direction(levels[i] - levels[i - horizon])
        after_direction = direction(after)
        if not prior_direction or not after_direction:
            continue
        reversed_trend = prior_direction != after_direction
        if i in events:
            trend_trials += 1
            turns += reversed_trend
        else:
            baseline_trials += 1
            baseline_turns += reversed_trend
    return {"newSideWins": wins, "signalsScored": eligible, "trendReversals": turns,
            "trendsScored": trend_trials, "baselineReversals": baseline_turns,
            "baselineScored": baseline_trials,
            "meanNewSidePnl": round(sum(signed_returns) / eligible, 2) if eligible else None}


def evaluate(label, signal_prices, trade_prices, quantity, basis, delay):
    if [row.date for row in signal_prices] != [row.date for row in trade_prices]:
        raise ValueError("Signal and execution dates must match.")
    nifty_qty, bank_qty, _ = PORTFOLIOS[quantity]
    bars = [(row.date, row.nifty, row.banknifty, None) for row in signal_prices]
    trade_levels = {
        "pair": [nifty_qty * row.nifty - bank_qty * row.banknifty for row in trade_prices],
        "banknifty": [-bank_qty * row.banknifty for row in trade_prices],
    }
    outcomes = []
    for initial_side in (1, -1):
        simulation = simulate(bars, quantity, "two-day", basis=basis, initial_side=initial_side)
        sides = [point["direction"] for point in simulation["points"]]
        events = {i for i in range(1, len(sides)) if sides[i] != sides[i - 1]}
        outcomes.append({
            "firstNiftySide": "long" if initial_side == 1 else "short",
            "signals": simulation["changes"][1:],
            "executions": {
                execution: {**trade_pnl(levels, sides, delay),
                            "eventStudy": {h: event_metrics(levels, sides, events, h) for h in HORIZONS}}
                for execution, levels in trade_levels.items()
            },
        })
    return {"study": label, "start": signal_prices[0].date, "end": signal_prices[-1].date,
            "sessions": len(signal_prices), "openings": outcomes}


class PacedFyersClient(FyersClient):
    async def daily_closes(self, symbol, start, end):
        for delay in (1.2, 5, 15):
            await asyncio.sleep(delay)
            try:
                return await super().daily_closes(symbol, start, end)
            except FyersError as exc:
                if exc.status_code != 429 or delay == 15:
                    raise


async def refresh_spot(app_id, token, start, end, db_path):
    client = PacedFyersClient(app_id, token)
    try:
        return await sync_history(client, start, end, db_path)
    finally:
        await client.close()


def years_ago(day, years):
    return day.replace(year=day.year - years, day=28 if (day.month, day.day) == (2, 29) else day.day)


def refresh(args):
    load_dotenv(ENV_PATH)
    app_id, token = (os.getenv(name, "").strip() for name in ("FYERS_APP_ID", "FYERS_ACCESS_TOKEN"))
    if not app_id or not token:
        raise ValueError("Set FYERS_APP_ID and FYERS_ACCESS_TOKEN in backend/.env.")
    today = datetime.now(INDIA_TIME).date()
    end = today - timedelta(days=1)
    spot_start = args.spot_start or years_ago(today, 5)
    futures_start = args.futures_start or years_ago(today, 2)
    if spot_start > end or futures_start > end:
        raise ValueError("Refresh start dates must precede today's session.")
    with closing(connect(args.db)):
        pass
    gaps = asyncio.run(refresh_spot(app_id, token, spot_start, end, args.db))
    gaps += refresh_futures(app_id, token, futures_start, end, args.db, missing_only=args.futures_start is None)
    for gap in gaps:
        print(f"FYERS coverage warning: {gap}")


def display(report):
    print("Opening sides are evaluated separately. Bank Nifty-only uses the pair signal.")
    nifty_qty, bank_qty = report["quantities"]
    print(f"Gross P&L uses {nifty_qty} Nifty / {bank_qty} Bank Nifty units with a "
          f"{report['executionDelay']}-session fill delay. Forward scores start at the signal close.")
    print("Market turns compare the price-move direction before and after a signal; flat windows are excluded.")
    if "sheetAudit" in report:
        audit = report["sheetAudit"]
        recorded = len(audit["recordedReversals"])
        same = len(audit["sameSessionMatches"])
        following = len(audit["nextSessionMatches"])
        print(f"Sheet audit: {same} same-session matches and {following} next-session matches "
              f"across {recorded} recorded reversals. {len(audit['unmatchedReversals'])} unmatched.")
    for case in report["studies"]:
        print(f"\n{case['study']} | {case['start']} to {case['end']} | {case['sessions']} sessions")
        for opening in case["openings"]:
            print(f"  Initial Nifty {opening['firstNiftySide']} | {len(opening['signals'])} signals")
            for execution, result in opening["executions"].items():
                print(f"    {execution}: gross {result['grossPnl']:,.2f}, max drawdown {result['maxDrawdown']:,.2f}")
                for h, event in result["eventStudy"].items():
                    baseline = event["baselineReversals"] / event["baselineScored"] if event["baselineScored"] else 0
                    print(f"      {h:2}d | flip wins {event['newSideWins']}/{event['signalsScored']}"
                          f" | market turns {event['trendReversals']}/{event['trendsScored']}"
                          f" | non-signal turns {baseline:.1%}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--refresh", action="store_true", help="Refresh FYERS history before running the study.")
    parser.add_argument("--spot-start", type=date.fromisoformat, help="Override the five-year FYERS refresh start.")
    parser.add_argument("--futures-start", type=date.fromisoformat, help="Override the two-year FYERS refresh start.")
    parser.add_argument("--quantity", type=int, choices=range(len(PORTFOLIOS)), default=0)
    parser.add_argument("--basis", choices=("daily", "trade"), default=SHEET_SIGNAL_BASIS,
                        help="Use the sheet's day-over-day signal or compare with P&L since entry.")
    parser.add_argument("--sheet-csv", type=Path, help="Audit the Portfolio CSV's displayed BOTH and BN values.")
    parser.add_argument("--delay", type=int, choices=(0, 1), default=1, help="Trading sessions from signal close to fill.")
    parser.add_argument("--roll-days", type=int, default=1, help="Trading sessions before expiry to roll at the close.")
    parser.add_argument("--json-output", type=Path, help="Save signal dates, scores, and roll prices as JSON.")
    args = parser.parse_args()
    if args.roll_days < 1:
        parser.error("Roll at least one trading session before expiry.")
    try:
        if args.refresh:
            refresh(args)
        spot, matched_spot, futures, rolls = load_history(args.db, args.roll_days)
        cases = [
            ("Spot signal / spot, full history", spot, spot),
            ("Spot signal / spot, matched window", matched_spot, matched_spot),
            ("Spot signal / futures", matched_spot, futures),
            ("Futures signal / futures", futures, futures),
        ]
        report = {"quantities": PORTFOLIOS[args.quantity][:2], "basis": args.basis,
                  "executionDelay": args.delay, "rollDays": args.roll_days, "rolls": rolls,
                  "studies": [evaluate(label, signal, traded, args.quantity, args.basis, args.delay)
                              for label, signal, traded in cases]}
        if args.sheet_csv:
            report["sheetAudit"] = audit_sheet(args.sheet_csv)
    except (FyersError, OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    display(report)
    if args.json_output:
        args.json_output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
