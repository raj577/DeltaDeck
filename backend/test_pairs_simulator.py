from contextlib import closing

import pytest

from pairs_simulator import connect, run_simulation, simulate, verify_two_day


def test_two_day_rule_resets_on_zero_and_after_reversal():
    bars = [
        ("2024-01-02", 100, 100, None),
        ("2024-01-03", 100, 101, None),
        ("2024-01-04", 101, 103, None),
        ("2024-01-05", 100, 104, None),
        ("2024-01-08", 100, 105, None),
        ("2024-01-09", 100, 104, None),
        ("2024-01-10", 100, 103, None),
    ]
    result = simulate(bars, 0, "two-day")
    assert [(row["date"], row["direction"]) for row in result["changes"]] == [
        ("2024-01-02", 1), ("2024-01-08", -1), ("2024-01-10", 1),
    ]
    assert [row["signal"]["streak"] for row in result["points"]] == [0, 1, 0, 1, 2, 1, 2]
    assert result["points"][2]["signal"]["both"] == 0
    assert result["points"][4]["dailyPnl"] == -25
    assert result["changes"][2]["signal"] == {"both": -25, "bank": -25, "streak": 2}


def test_daily_basis_differs_from_trade_pnl():
    bars = [("1", 100, 100, None), ("2", 100, 104, None), ("3", 100, 103, None)]
    assert len(simulate(bars, 0, "two-day")["changes"]) == 1
    assert len(simulate(bars, 0, "two-day", basis="trade")["changes"]) == 2


@pytest.mark.parametrize(("seed", "start"), [(0, 1), (1, -1)])
def test_random_opening_is_reproducible_and_flips_only_on_signal(tmp_path, seed, start):
    path = tmp_path / "pairs.sqlite3"
    with closing(connect(path)) as db, db:
        db.executemany("INSERT INTO portfolio_sessions VALUES (?, ?, ?, ?)", [
            ("1", 100, 100, 1),
            ("2", 100, 100 + start, 1),
            ("3", 100, 100 + 2 * start, 1),
        ])

    pair = run_simulation("portfolio", "two-day", 0, 9, path, entry="random", seed=seed)
    bank = run_simulation("portfolio", "two-day", 0, 9, path, execution="banknifty", entry="random", seed=seed)

    assert pair["opening"] == bank["opening"] == {"niftyDirection": start, "seed": seed}
    assert [row["direction"] for row in pair["points"]] == [start, start, -start]
    assert [row["direction"] for row in bank["points"]] == [-start, -start, start]


@pytest.mark.parametrize("basis", ["trade", "daily"])
def test_bank_nifty_execution_keeps_pair_signals_and_excludes_nifty_pnl(basis):
    bars = [
        ("1", 100, 100, None),
        ("2", 105, 101, None),
        ("3", 106, 102, None),
        ("4", 100, 103, None),
        ("5", 100, 104, None),
        ("6", 100, 103, None),
    ]
    pair = simulate(bars, 0, "two-day", basis=basis)
    bank_only = simulate(bars, 0, "two-day", basis=basis, execution="banknifty")

    assert [row["date"] for row in bank_only["changes"]] == ["1", "5"]
    assert [row["direction"] for row in bank_only["changes"]] == [-1, 1]
    assert [row["signal"] for row in bank_only["points"]] == [row["signal"] for row in pair["points"]]
    assert [row["dailyPnl"] for row in bank_only["points"]] == [0, -25, -25, -25, -25, -25]
    assert bank_only["pnl"] == -125
    assert bank_only["maxDrawdown"] == 125


def test_verification_separates_unmatched_changes_and_extra_signals():
    observations = [
        ("1", 1, 0, 0, False),
        ("2", 1, -50, -20, False),
        ("3", 1, None, -25, False),
        ("4", 1, -75, -30, False),
        ("5", -1, -80, -45, True),
        ("6", -1, -10, -5, False),
        ("7", -1, -20, -10, False),
        ("8", 1, 20, 30, False),
    ]
    result = verify_two_day(observations, "trade")
    assert result["signals"] == ["5", "7"]
    assert result["extraSignals"] == ["7"]
    assert [(row["date"], row["matched"], row["closeRecorded"]) for row in result["recorded"]] == [
        ("5", True, True), ("8", False, False),
    ]
