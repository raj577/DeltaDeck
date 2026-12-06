import asyncio
from collections import defaultdict
from datetime import datetime

import pairs_alerts
from fyers_api import INDIA_TIME
from kd_reversal_study import Session


def test_snapshot_uses_completed_five_minute_candle():
    cutoff = datetime(2026, 12, 4, 15, 0, tzinfo=INDIA_TIME)
    epoch = int(cutoff.timestamp())

    class Client:
        async def _get(self, route, **params):
            assert route == "history"
            assert params["range_from"] == epoch - 300
            assert params["range_to"] == epoch - 1
            return {"candles": [[epoch, 10, 10, 10, 999], [epoch - 300, 50, 50, 50, 50]]}

    assert asyncio.run(pairs_alerts.snapshot_mark(Client(), "NIFTY", cutoff)) == 50


def test_snapshot_reversal_uses_previous_completed_session_and_held_lots():
    spot = [Session("2026-12-01", 100, 100), Session("2026-12-02", 101, 99)]
    contracts = {"NIFTY": [("N", "2026-12-29")], "BANKNIFTY": [("B", "2026-12-29")]}
    closes = defaultdict(dict, {"N": {"2026-12-01": 100, "2026-12-02": 101},
                                "B": {"2026-12-01": 100, "2026-12-02": 99}})
    mark = {"NIFTY": 102, "BANKNIFTY": 98}
    result = pairs_alerts.evaluate_snapshot(
        spot, contracts, closes, "2026-12-03", mark, mark, {"NIFTY": "N", "BANKNIFTY": "B"},
    )
    assert (result["status"], result["both"], result["bn"], result["streak"]) == ("reversal", -95, -30, 2)
    assert (result["niftySide"], result["bankniftySide"]) == ("BUY", "SELL")


def test_saving_checks_only_notifies_once_per_reversal(tmp_path, monkeypatch):
    path = tmp_path / "alerts.sqlite3"
    delivered = []
    monkeypatch.setattr(pairs_alerts, "deliver_toast", lambda check: delivered.append(check["date"]))
    pairs_alerts.save_check(path, {"status": "no-reversal", "date": "2026-12-03"})
    check = {"status": "reversal", "date": "2026-12-04"}
    pairs_alerts.save_check(path, check)
    pairs_alerts.save_check(path, check)
    assert delivered == ["2026-12-04"]
    assert pairs_alerts.latest_check(path)["notified"]
