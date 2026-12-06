"""Integration coverage for the hosted access boundary and daily quote cache."""

import asyncio
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import main
import pairs_access as access
import pairs_hosted_market as market


ORIGIN = "https://deltadeck.marketmovers.space"
PASSWORD = "synthetic-password-for-tests"


@pytest.fixture
def site(tmp_path, monkeypatch):
    path = tmp_path / "pairs.sqlite3"
    monkeypatch.setattr(access, "DB_PATH", path)
    monkeypatch.setattr(market, "DB_PATH", path)
    monkeypatch.setattr(main, "market_provider", "disabled")
    monkeypatch.setenv("PAIRS_SITE_ORIGIN", ORIGIN)
    monkeypatch.delenv("PAIRS_SHARE_FYERS_DATA", raising=False)
    monkeypatch.delenv("PAIRS_SHARE_KOTAK_DATA", raising=False)
    monkeypatch.delenv("PAIRS_QUOTE_SCHEDULE", raising=False)
    access.initialize_access()
    with access.database() as db:
        db.execute("INSERT INTO pairs_users(username,password,admin,permissions) VALUES (?,?,1,15)",
                   ("owner", access.password_hash(PASSWORD)))
    with TestClient(main.app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        yield client


def sign_in(site, username):
    response = site.post("/api/pairs-access/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200
    assert "Secure" in response.headers["set-cookie"]
    assert "HttpOnly" in response.headers["set-cookie"]
    return response.json()


def create_viewer(site, permissions=access.ALL):
    response = site.post("/api/pairs-access/users",
                         json={"username": "viewer", "password": PASSWORD, "permissions": permissions})
    assert response.status_code == 201
    return response.json()["id"]


def test_account_creation_visibility_and_immediate_revocation(site, monkeypatch):
    assert site.get("/api/pairs-simulator").status_code == 401
    assert site.get("/api/pairs-market/snapshot").status_code == 401
    assert site.post("/api/pairs-access/login", headers={"Origin": "https://example.com"},
                     json={"username": "owner", "password": PASSWORD}).status_code == 403
    assert sign_in(site, "owner")["admin"]
    owner_cookie = site.cookies.get(access.COOKIE)
    assert site.get("/api/pairs-access/workbook").json()["steps"]
    viewer_id = create_viewer(site)
    site.cookies.clear()
    assert sign_in(site, "viewer")["permissions"] == access.PORTFOLIO
    assert site.get("/api/pairs-access/workbook").status_code == 403
    assert site.get("/api/pairs-market/admin").status_code == 403
    assert site.post("/api/pairs-market/login").status_code == 403
    assert site.post("/api/pairs-access/users", json={
        "username": "another", "password": PASSWORD, "permissions": 15,
    }).status_code == 403
    assert site.get("/api/pairs-simulator?source=fyers-futures").status_code == 403
    assert site.get("/api/pairs-simulator/watch").status_code == 403
    assert site.get("/api/pairs-simulator/alert").status_code == 403
    monkeypatch.setenv("PAIRS_SHARE_FYERS_DATA", "1")
    assert site.get("/api/pairs-market/snapshot").json() == {"snapshot": None}
    monkeypatch.setattr(main, "run_futures_backtest", lambda *args: {
        "points": [{"signal": {"both": 1}, "marks": {"nifty": {"priorClose": 2, "close": 3}}}],
        "allRolls": [], "pnl": 1,
    })
    response = site.get("/api/pairs-simulator?source=fyers-futures")
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"points": [{"marks": {"nifty": {"close": 3}}}], "pnl": 1}
    viewer_cookie = site.cookies.get(access.COOKIE)
    site.cookies.clear()
    site.cookies.set(access.COOKIE, owner_cookie)
    assert site.put(f"/api/pairs-access/users/{viewer_id}", json={"active": True, "permissions": 0}).status_code == 200
    site.cookies.clear()
    site.cookies.set(access.COOKIE, viewer_cookie)
    assert site.get("/api/pairs-access/me").json()["permissions"] == 0
    assert site.get("/api/pairs-market/snapshot").status_code == 403


def test_fyers_callback_requires_single_use_state_and_encrypts_access_token(site, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    monkeypatch.setenv("FYERS_APP_ID", "testing-app")
    monkeypatch.setenv("FYERS_APP_SECRET", "testing-app-secret")
    monkeypatch.setenv("PAIRS_TOKEN_KEY", "k" * 40)
    sign_in(site, "owner")
    auth = site.post("/api/pairs-market/login").json()["url"]
    fields = parse_qs(urlsplit(auth).query)
    assert fields["redirect_uri"] == [ORIGIN + "/api/pairs-market/callback"]
    assert site.get("/api/pairs-market/callback?state=wrong&auth_code=fake").status_code == 400

    async def exchange(client, url, json):
        assert url.endswith("/validate-authcode")
        assert json["code"] == "fake"
        return market.httpx.Response(200, json={"s": "ok", "access_token": "synthetic-token"})

    monkeypatch.setattr(market.httpx.AsyncClient, "post", exchange)
    callback = "/api/pairs-market/callback?state=" + fields["state"][0] + "&auth_code=fake"
    response = site.get(callback, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/pairs-simulator?fyers=connected"
    assert site.get(callback, follow_redirects=False).status_code == 400
    with access.database() as db:
        data = db.execute("SELECT ciphertext FROM pairs_fyers_token").fetchone()["ciphertext"]
    assert b"synthetic-token" not in data
    assert market.unseal(data, "k" * 40) == "synthetic-token"


def test_one_batched_request_and_cached_reads_under_concurrent_runs(site, monkeypatch):
    now = datetime(2026, 12, 7, 15, 0, tzinfo=market.INDIA_TIME)
    monkeypatch.setenv("FYERS_APP_ID", "testing-app")
    monkeypatch.setenv("PAIRS_TOKEN_KEY", "k" * 40)
    sign_in(site, "owner")
    with access.database() as db:
        db.execute("INSERT INTO pairs_fyers_token VALUES (1,?,?)",
                   (market.seal("synthetic-token", "k" * 40), market.token_expiry(now).isoformat()))
        db.executemany("INSERT INTO futures_contracts VALUES (?,?,?)", [
            ("NSE:NIFTY26DECFUT", "NIFTY", "2026-12-29"), ("NSE:NIFTY27JANFUT", "NIFTY", "2027-01-25"),
            ("NSE:BANKNIFTY26DECFUT", "BANKNIFTY", "2026-12-29"),
            ("NSE:BANKNIFTY27JANFUT", "BANKNIFTY", "2027-01-25"),
        ])
    calls = []

    async def quotes(client, endpoint, **params):
        symbols = params["symbols"].split(",")
        calls.append((endpoint, symbols))
        await asyncio.sleep(0)
        return {"d": [{"n": symbol, "s": "ok", "v": {"lp": 26000, "tt": int(now.timestamp())}}
                      for symbol in symbols]}

    async def both_workers():
        await asyncio.gather(market.capture(now), market.capture(now))

    monkeypatch.setattr(market.FyersClient, "_get", quotes)
    asyncio.run(both_workers())
    for _ in range(3):
        saved = site.get("/api/pairs-market/snapshot").json()["snapshot"]
        assert saved["indices"]["nifty"]["contract"] == "NSE:NIFTY26DECFUT"
        assert saved["indices"]["banknifty"]["spot"] == 26000
        assert saved["provider"] == "FYERS"
    assert len(calls) == 1
    assert calls[0][0] == "quotes"
    assert len(calls[0][1]) == 6


def test_prior_session_quotes_are_ignored():
    friday = datetime(2026, 12, 4, 15, 0, tzinfo=market.INDIA_TIME)
    body = {"d": [{"n": "index", "s": "ok", "v": {"lp": 10, "tt": int(friday.timestamp())}}]}
    assert market.parse_quotes(body, ["index"], "2026-12-07") == {}


@pytest.mark.parametrize("expired_fyers", [True, False])
def test_kotak_supplies_complete_snapshot_when_fyers_unavailable(site, monkeypatch, expired_fyers):
    now = datetime(2026, 12, 7, 15, 0, tzinfo=market.INDIA_TIME)
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(market, "datetime", FrozenDateTime)
    monkeypatch.setenv("KOTAK_NEO_BASE_URL", "https://e21.kotaksecurities.com")
    monkeypatch.setenv("KOTAK_NEO_CONSUMER_KEY", "synthetic-kotak-key")
    monkeypatch.setenv("PAIRS_TOKEN_KEY", "k" * 40)
    sign_in(site, "owner")
    for code, day, nifty, bank in [
        ("26DEC", "2026-12-29", "101", "201"), ("27JAN", "2027-01-25", "102", "202"),
    ]:
        response = site.post("/api/pairs-market/contracts", json={
            "expiry": day, "nifty": f"NSE:NIFTY{code}FUT", "banknifty": f"NSE:BANKNIFTY{code}FUT",
            "kotakNiftyToken": nifty, "kotakBankNiftyToken": bank,
        })
        assert response.status_code == 200

    if not expired_fyers:
        with access.database() as db:
            db.execute("INSERT INTO pairs_fyers_token VALUES (1,?,?)", (
                market.seal("synthetic-fyers-token", "k" * 40), market.token_expiry(now).isoformat(),
            ))

    fyers_calls = []
    kotak_calls = []

    async def fyers(client, endpoint, **kwargs):
        fyers_calls.append(endpoint)
        raise market.FyersError(503, "FYERS authorization failed.")

    async def kotak(client, url, headers):
        kotak_calls.append(url)
        assert headers["Authorization"] == "synthetic-kotak-key"
        assert url.endswith("/nse_cm|Nifty%2050,nse_cm|Nifty%20Bank,nse_fo|101,nse_fo|102,nse_fo|201,nse_fo|202/all")
        quotes = [{"exchange": segment, "exchange_token": token, "ltp": "100", "lstup_time": int(now.timestamp())}
                  for segment, token in [("nse_cm", "Nifty 50"), ("nse_cm", "Nifty Bank"),
                                         *[("nse_fo", token) for token in ("101", "102", "201", "202")]]]
        return market.httpx.Response(200, json=quotes, request=market.httpx.Request("GET", url))

    monkeypatch.setattr(market.FyersClient, "_get", fyers)
    monkeypatch.setattr(market.httpx.AsyncClient, "get", kotak)
    asyncio.run(market.capture(now))
    asyncio.run(market.capture(now))
    assert len(fyers_calls) == int(not expired_fyers)
    assert len(kotak_calls) == 1
    saved = site.get("/api/pairs-market/snapshot").json()["snapshot"]
    assert saved["provider"] == "Kotak Neo"
    assert saved["indices"]["nifty"]["contract"] == "NSE:NIFTY26DECFUT"
    create_viewer(site)
    site.cookies.clear()
    monkeypatch.setenv("PAIRS_SHARE_FYERS_DATA", "1")
    sign_in(site, "viewer")
    assert site.get("/api/pairs-market/snapshot").json() == {"snapshot": None}
    monkeypatch.setenv("PAIRS_SHARE_KOTAK_DATA", "1")
    assert site.get("/api/pairs-market/snapshot").json()["snapshot"]["provider"] == "Kotak Neo"


def test_kotak_rejects_partial_or_stale_same_session_batch():
    now = datetime(2026, 12, 7, 15, 0, tzinfo=market.INDIA_TIME)
    instruments = {"spot1": ("nse_cm", "Nifty 50"), "spot2": ("nse_cm", "Nifty Bank")}
    quotes = [{"exchange": "nse_cm", "exchange_token": "Nifty 50", "ltp": "100",
               "lstup_time": int(now.timestamp()) - 360}]
    with pytest.raises(ValueError, match="fresh quotes"):
        market.kotak_quotes.parse_quotes(quotes, instruments, now)

    quotes[0]["lstup_time"] = "Mon Dec 07 2026 14:59:59 GMT+0530 (India Standard Time)"
    assert market.kotak_quotes.parse_quotes(quotes, {"spot1": instruments["spot1"]}, now) == {"spot1": 100}
    quotes[0]["lstup_time"] = "Mon Jan 01 1900 05:21:10 GMT+0521 (India Standard Time)"
    with pytest.raises(ValueError, match="fresh quotes"):
        market.kotak_quotes.parse_quotes(quotes, {"spot1": instruments["spot1"]}, now)


def test_sync_kotak_monthly_contracts_uses_official_expiry_and_token(site, monkeypatch):
    sign_in(site, "owner")
    rows = ["pSymbol,pSymbolName,pInstType,lExpiryDate"]
    expected = {
        "NSE:NIFTY26DECFUT": "101", "NSE:BANKNIFTY26DECFUT": "201",
        "NSE:NIFTY27JANFUT": "102", "NSE:BANKNIFTY27JANFUT": "202",
    }
    for expiry, nifty, bank in [((2026, 12, 29), "101", "201"), ((2027, 1, 25), "102", "202")]:
        epoch = int(datetime(*expiry, 15, 30, tzinfo=market.INDIA_TIME).timestamp()) - 315511200
        rows += [f"{nifty},NIFTY,FUTIDX,{epoch}", f"{bank},BANKNIFTY,FUTIDX,{epoch}",
                 f"999,NIFTY,OPTIDX,{epoch}"]

    async def instruments():
        return market.kotak_quotes.parse_futures_master("\n".join(rows))

    monkeypatch.setattr(market.kotak_quotes, "fetch_futures_master", instruments)
    for _ in range(2):
        assert asyncio.run(market.sync_kotak_contracts("2026-12-06")) == 4
    with access.database() as db:
        assert dict(db.execute("SELECT symbol, token FROM pairs_kotak_instruments").fetchall()) == expected
        contracts = market.contracts_for(db, "2026-12-06")
    assert contracts["BANKNIFTY"][1] == ("NSE:BANKNIFTY27JANFUT", "2027-01-25")
