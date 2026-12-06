import pytest

from futures_simulator import lot_size, simulate_futures


def test_futures_uses_workbook_signal_and_rolls_without_a_price_jump():
    dates = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"]
    contracts = {"nifty": [("N1", dates[2]), ("N2", "2026-02-24")],
                 "banknifty": [("B1", "2026-01-27")]}
    prices = {"N1": {dates[0]: 100, dates[1]: 99},
              "N2": dict(zip(dates[1:], [115, 114, 113, 114])),
              "B1": dict(zip(dates, [100, 101, 102, 103, 102]))}
    rolls = {"nifty": [{"date": dates[1], "incoming": "N2"}], "banknifty": []}
    opening = {"niftyDirection": 1, "seed": None}
    pair = simulate_futures(dates, contracts, prices, rolls, opening, "pair", "next-close", 1)
    bank = simulate_futures(dates, contracts, prices, rolls, opening, "banknifty", "next-close", 1)
    same_close = simulate_futures(dates, contracts, prices, rolls, opening, "pair", "same-close", 1)

    assert pair["signals"] == bank["signals"] == [{"date": dates[2], "both": -95, "bank": -30}]
    assert pair["changes"][1]["date"] == dates[3]
    assert same_close["changes"][1]["date"] == dates[2]
    assert pair["rolls"] == [{"date": dates[1], "leg": "nifty", "outgoing": "N1",
                              "incoming": "N2", "exit": 99, "entry": 115,
                              "exitUnits": 65, "entryUnits": 65}]
    assert bank["rolls"] == []
    assert bank["allRolls"] == pair["rolls"]
    assert pair["grossPnl"] == -380
    assert bank["grossPnl"] == -120
    assert same_close["grossPnl"] == -190
    assert pair["points"][2]["events"]["signal"]["date"] == dates[2]
    assert pair["points"][3]["events"]["reversal"]["date"] == dates[2]
    assert pair["points"][2]["marks"]["nifty"]["priorClose"] == 115
    assert pair["points"][-1]["performance"]["banknifty"]["netPnl"] == bank["pnl"]
    assert bank["points"][-1]["performance"]["pair"]["drawdown"] == pair["maxDrawdown"]
    for run in (pair, bank):
        assert run["points"][-1]["direction"] == 0
        assert run["grossPnl"] == -sum(order["units"] * order["price"] for order in run["orders"])
        assert run["pnl"] == pytest.approx(run["grossPnl"] - run["charges"] - run["slippage"], abs=0.02)


@pytest.mark.parametrize(("expiry", "nifty", "banknifty"), [
    ("2025-01-30", 25, 15), ("2025-02-27", 75, 30),
    ("2025-07-31", 75, 35), ("2026-01-27", 65, 30),
])
def test_futures_lot_sizes_follow_contract_month(expiry, nifty, banknifty):
    assert lot_size("nifty", expiry) == nifty
    assert lot_size("banknifty", expiry) == banknifty
