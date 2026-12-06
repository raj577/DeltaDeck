"""Simulate the workbook signal using actual monthly futures contracts."""

import sqlite3

from kd_reversal_study import load_market_data, match_futures_sessions
from pairs_simulator import DB_PATH, negative_streak, opening_draw


LEGS = ("nifty", "banknifty")


class Performance:
    def __init__(self):
        self.gross = self.charges = self.slippage = self.peak = self.max_drawdown = 0.0

    def mark(self, gross, charges, slippage):
        self.gross += gross
        self.charges += charges
        self.slippage += slippage
        net = self.gross - self.charges - self.slippage
        self.peak = max(self.peak, net)
        drawdown = self.peak - net
        self.max_drawdown = max(self.max_drawdown, drawdown)
        return {
            "dailyGross": round(gross, 2), "dailyNet": round(gross - charges - slippage, 2),
            "grossPnl": round(self.gross, 2), "netPnl": round(net, 2), "drawdown": round(drawdown, 2),
            "maxDrawdown": round(self.max_drawdown, 2), "charges": round(self.charges, 2),
            "slippage": round(self.slippage, 2),
        }


def lot_size(leg, expiry):
    # NSE circulars FAOP64625, FAOP67372 and FAOP70616, keyed by contract month.
    if expiry < "2025-02-01":
        return 25 if leg == "nifty" else 15
    if expiry >= "2026-01-01":
        return 65 if leg == "nifty" else 30
    if leg == "nifty":
        return 75
    return 35 if expiry >= "2025-07-01" else 30


def order_charges(day, units, price):
    turnover = abs(units) * price
    brokerage = min(20, turnover * 0.0003)
    stt = turnover * (0.0002 if day < "2026-04-01" else 0.0005) if units < 0 else 0
    stamp = turnover * 0.00002 if units > 0 else 0
    exchange = turnover * (0.0000173 if day < "2026-03-01" else 0.000018299)
    ipft = 0.000001 if day < "2026-03-01" else 0.000000001
    clearing_and_sebi = turnover * (0.000005 + 0.000001 + ipft)
    return stt + stamp + 1.18 * (brokerage + exchange + clearing_and_sebi)


def book_leg_orders(day, outgoing, incoming, old_units, new_units, prices, slippage_bps):
    if outgoing == incoming:
        fills = [(incoming, new_units - old_units)]
    else:
        fills = [(outgoing, -old_units), (incoming, new_units)]
    orders = []
    for symbol, units in fills:
        if units:
            price = prices[symbol][day]
            orders.append({
                "date": day, "contract": symbol, "units": units, "price": price,
                "charges": order_charges(day, units, price),
                "slippage": abs(units) * price * slippage_bps / 10_000,
            })
    return orders


def simulate_futures(
    dates, contracts, prices, rolls, opening, execution, fill, slippage_bps, spot_by_date=None,
    settle_final=True,
):
    bank_only = execution == "banknifty"
    traded_legs = ("banknifty",) if bank_only else LEGS
    active = {leg: next(symbol for symbol, expiry in contracts[leg] if expiry >= dates[0]) for leg in LEGS}
    expiries = {symbol: expiry for items in contracts.values() for symbol, expiry in items}
    scheduled = {(leg, roll["date"]): roll["incoming"] for leg in LEGS for roll in rolls[leg]}
    units_held = dict.fromkeys(LEGS, 0)
    side = opening["niftyDirection"]
    previous_day = pending = None
    streak = 0
    performance = {leg: Performance() for leg in (*LEGS, "pair")}
    changes, points, signals, orders, all_rolls = [], [], [], [], []

    for i, day in enumerate(dates):
        final = settle_final and i == len(dates) - 1
        daily = {
            leg: units_held[leg] * (prices[active[leg]][day] - prices[active[leg]][previous_day])
            if previous_day else 0.0
            for leg in LEGS
        }
        both = round(sum(daily.values()), 2)
        bank = round(daily["banknifty"], 2)
        reversal, signal = pending, None
        pending = None
        if i and not final and reversal is None:
            streak = negative_streak(streak, both, bank)
            if streak == 2:
                signal = {"date": day, "both": both, "bank": bank}
                signals.append(signal)
                if fill == "same-close":
                    reversal = signal
                else:
                    pending = signal
        if reversal and not final:
            side = -side
            streak = 0

        marks, day_rolls, session_performance = {}, [], {}
        day_charges = day_slippage = 0.0
        for leg in LEGS:
            outgoing = active[leg]
            incoming = outgoing if final else scheduled.get((leg, day), outgoing)
            previous_units = units_held[leg]
            size = lot_size(leg, expiries[incoming])
            desired = 0 if final else side * (1 if leg == "nifty" else -1) * size
            leg_orders = book_leg_orders(day, outgoing, incoming, previous_units, desired, prices, slippage_bps)
            charges = sum(order["charges"] for order in leg_orders)
            slippage = sum(order["slippage"] for order in leg_orders)
            day_charges += charges
            day_slippage += slippage
            session_performance[leg] = performance[leg].mark(daily[leg], charges, slippage)
            if leg in traded_legs:
                orders.extend({**order, "leg": leg} for order in leg_orders)
            if incoming != outgoing and previous_units:
                day_rolls.append({"date": day, "leg": leg, "outgoing": outgoing, "incoming": incoming,
                                  "exit": prices[outgoing][day], "entry": prices[incoming][day],
                                  "exitUnits": previous_units, "entryUnits": desired})
            marks[leg] = {"contract": incoming, "expiry": expiries[incoming], "close": prices[incoming][day],
                          "lot": size, "units": desired, "markedUnits": previous_units,
                          "priorClose": prices[outgoing][previous_day] if previous_day else None,
                          "heldClose": prices[outgoing][day]}
            active[leg], units_held[leg] = incoming, desired
        all_rolls.extend(day_rolls)
        session_performance["pair"] = performance["pair"].mark(sum(daily.values()), day_charges, day_slippage)
        selected = session_performance[execution]
        position = -side if bank_only else side
        if not i or (reversal and not final):
            changes.append({"date": day, "direction": position, "pnl": selected["netPnl"], "signal": reversal})
        points.append({
            "date": day, "direction": 0 if final else position, "pairDirection": 0 if final else side,
            "pnl": selected["netPnl"], "dailyPnl": selected["dailyNet"], "drawdown": selected["drawdown"],
            "nifty": prices[active["nifty"]][day], "banknifty": prices[active["banknifty"]][day],
            "spot": spot_by_date.get(day) if spot_by_date else None, "marks": marks, "performance": session_performance,
            "signal": {"both": both, "bank": bank, "streak": streak},
            "events": {"signal": signal, "reversal": reversal if not final else None,
                       "rolls": day_rolls, "opened": i == 0, "closed": final},
        })
        previous_day = day

    return {
        "points": points, "changes": changes, "execution": execution, "opening": opening,
        "pnl": selected["netPnl"], "grossPnl": selected["grossPnl"],
        "maxDrawdown": selected["maxDrawdown"], "charges": selected["charges"],
        "slippage": selected["slippage"], "slippageBps": slippage_bps,
        "rolls": [roll for roll in all_rolls if roll["leg"] in traded_legs], "allRolls": all_rolls,
        "signals": signals, "orders": orders, "fill": fill,
    }


def run_futures_backtest(execution="pair", entry="random", seed=None, fill="next-close", slippage_bps=1, db_path=DB_PATH):
    if not db_path.is_file():
        raise ValueError("Import FYERS futures history before running this backtest.")
    try:
        spot, contracts, prices = load_market_data(db_path)
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        raise ValueError("Import FYERS futures history before running this backtest.") from exc
    matched, _, rolls = match_futures_sessions(spot, contracts, prices, roll_days=1)
    if len(matched) < 2:
        raise ValueError("The futures backtest needs at least two paired sessions.")
    return simulate_futures(
        [row.date for row in matched], {leg: contracts[leg.upper()] for leg in LEGS},
        prices, rolls, opening_draw(entry, seed), execution, fill, slippage_bps,
        spot_by_date={row.date: {"nifty": row.nifty, "banknifty": row.banknifty} for row in matched},
    )
