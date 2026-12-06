from kd_reversal_study import audit_sheet, event_metrics, rolled_levels, trade_pnl


def test_roll_excludes_the_gap_between_contracts():
    dates = ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-06"]
    contracts = [("JAN", "2025-01-03"), ("FEB", "2025-02-03")]
    closes = {
        "JAN": dict(zip(dates[:2], [100, 101])),
        "FEB": dict(zip(dates[1:], [112, 114, 111])),
    }
    levels, rolls = rolled_levels(dates, contracts, closes, roll_days=1)
    assert levels == [100, 101, 103, 100]
    assert rolls == [{"date": "2025-01-02", "outgoing": "JAN", "incoming": "FEB", "exit": 101, "entry": 112}]


def test_market_turn_and_successful_flip_are_different_outcomes():
    levels = [100, 98, 96, 94, 97, 99]
    sides = [1, 1, -1, -1, -1, -1]
    event = event_metrics(levels, sides, {2}, horizon=1)
    assert event["newSideWins"] == 1
    assert event["trendReversals"] == 0
    assert event["trendsScored"] == 1
    assert event["baselineReversals"] == 1
    assert event["baselineScored"] == 3


def test_next_close_uses_the_old_position_until_it_can_trade():
    levels = [10, 12, 14, 11, 10]
    sides = [1, 1, -1, -1, -1]
    assert trade_pnl(levels, sides, delay=0)["grossPnl"] == 8
    assert trade_pnl(levels, sides, delay=1)["grossPnl"] == 0


def test_sheet_audit_ignores_the_reentry_row_on_the_same_session(tmp_path):
    csv = tmp_path / "sheet.csv"
    csv.write_text(
        "BUY DATE,SELL DATE,SCRIPT NAME,QTY,,P/L DAY,BOTH,BN,PROFIT\n"
        ",01/02/2024,NIFTY,50,S,,,,\n"
        "01/02/2024,,BANK NIFTY,25,B,,,,\n"
        ",,NIFTY,50,S,,,,\n"
        ",02/02/2024,BANK NIFTY,25,B,, -10,-5,\n"
        ",,NIFTY,50,S,,,,\n"
        ",05/02/2024,BANK NIFTY,25,B,,-12,-6,105\n"
        "05/02/2024,,NIFTY,50,B,,,,\n"
        ",05/02/2024,BANK NIFTY,25,S,,-200,-100,\n",
        encoding="utf-8",
    )
    audit = audit_sheet(csv)
    assert audit["sessions"] == 3
    assert audit["reportedPnl"] == 105
    assert audit["signals"] == ["2024-02-05"]
    assert audit["sameSessionMatches"] == ["2024-02-05"]
