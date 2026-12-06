"""FYERS market data used by the DeltaDeck dashboard."""

import asyncio
from datetime import datetime, timedelta, timezone
from math import isfinite

import httpx

from spreads import OptionContract, OptionType


SYMBOLS = {"NIFTY": "NSE:NIFTY50-INDEX", "BANKNIFTY": "NSE:NIFTYBANK-INDEX"}
INDIA_TIME = timezone(timedelta(hours=5, minutes=30))
RESOLUTIONS = {
    "ONE_MINUTE": "1", "THREE_MINUTE": "3", "FIVE_MINUTE": "5",
    "TEN_MINUTE": "10", "FIFTEEN_MINUTE": "15", "THIRTY_MINUTE": "30",
    "ONE_HOUR": "60", "ONE_DAY": "1D",
}


class FyersError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


class FyersClient:
    def __init__(self, app_id, access_token):
        self.http = httpx.AsyncClient(
            base_url="https://api-t1.fyers.in/data/",
            headers={"Authorization": f"{app_id}:{access_token}"},
            timeout=10,
        )

    async def close(self):
        await self.http.aclose()

    async def _get(self, endpoint, **params):
        try:
            response = await self.http.get(endpoint, params=params)
        except httpx.RequestError as exc:
            raise FyersError(502, "Unable to reach FYERS market data.") from exc

        if response.status_code in (401, 403):
            raise FyersError(503, "FYERS authorization failed. Check the access token and Market Data permission.")
        if response.status_code == 429:
            raise FyersError(429, "FYERS rate limit reached. Try again in a moment.")
        try:
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPStatusError, ValueError) as exc:
            raise FyersError(502, "FYERS returned an invalid market-data response.") from exc
        if not isinstance(body, dict) or body.get("s") not in ("ok", "no_data"):
            raise FyersError(502, "FYERS rejected the market-data request. Check the token and Market Data permission.")
        return body

    async def quotes(self):
        data = await self._get("quotes", symbols=",".join(SYMBOLS.values()))
        prices = {}
        names = {ticker: symbol for symbol, ticker in SYMBOLS.items()}
        for quote in data.get("d", []):
            symbol = names.get(quote.get("n"))
            if symbol and quote.get("s") == "ok":
                ltp = quote.get("v", {}).get("lp")
                if isinstance(ltp, (int, float)) and isfinite(ltp) and ltp > 0:
                    prices[symbol] = {"symbol": symbol, "ltp": ltp}
        if not prices:
            raise FyersError(502, "FYERS did not return quotes for the supported indices.")
        return prices

    async def spot_futures_watch(self):
        chains = await asyncio.gather(*(
            self._get("futures-chain", symbol=ticker) for ticker in SYMBOLS.values()
        ))
        watch = {}
        for (symbol, ticker), payload in zip(SYMBOLS.items(), chains):
            spot = None
            futures = []
            for quote in payload.get("data") or []:
                try:
                    name = quote["symbol"]
                    price = float(quote["lp"])
                    if not isfinite(price) or price <= 0:
                        continue
                    expiry = quote.get("expiry")
                    if name == ticker:
                        spot = price
                    elif expiry:
                        date = datetime.fromtimestamp(int(expiry), INDIA_TIME).date()
                        if date >= datetime.now(INDIA_TIME).date():
                            futures.append((date, name, price))
                except (IndexError, KeyError, TypeError, ValueError, OSError, OverflowError):
                    continue
            if spot is None or not futures:
                raise FyersError(502, f"FYERS did not return spot and front-month quotes for {symbol}.")
            expiry, name, price = min(futures)
            watch[symbol.lower()] = {"spot": spot, "futures": price, "contract": name, "expiry": expiry.isoformat()}
        return {"receivedAt": datetime.now(INDIA_TIME).isoformat(), "indices": watch}

    async def option_chain(self, symbol, strike_count):
        if not 1 <= strike_count <= 50:
            raise FyersError(400, "strikes_range must be between 1 and 50 for FYERS.")
        payload = await self._get(
            "options-chain-v3", symbol=SYMBOLS[symbol], strikecount=strike_count,
            timestamp="", greeks="1",
        )
        data = payload.get("data") or {}
        chain = data.get("optionsChain") or []
        try:
            expiry = data["expiryData"][0]["date"]
            spot = float(chain[0]["ltp"])
            if chain[0].get("symbol") != SYMBOLS[symbol] or not isfinite(spot) or spot <= 0:
                raise ValueError("Invalid underlying quote")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise FyersError(502, f"FYERS did not return an active option chain for {symbol}.") from exc

        options = []
        for row in chain[1:]:
            try:
                greeks = row["greeks"]
                strike, premium, delta, gamma, theta, vega, iv = map(float, (
                    row["strike_price"], row["ltp"], greeks["delta"], greeks["gamma"],
                    greeks["theta"], greeks["vega"], greeks["iv"],
                ))
                if not all(map(isfinite, (strike, premium, delta, gamma, theta, vega, iv))):
                    continue
                if strike <= 0 or premium <= 0 or not 0 < abs(delta) <= 1:
                    continue
                options.append(OptionContract(
                    strike=strike, premium=premium, delta=abs(delta), gamma=gamma,
                    theta=theta, vega=vega, implied_volatility=iv,
                    volume=int(row.get("volume") or 0), option_type=OptionType(row["option_type"]),
                    expiry=expiry, symbol=symbol,
                ))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        if not options:
            raise FyersError(502, f"FYERS did not return usable option premiums and Greeks for {symbol}.")
        return spot, options

    async def candles(self, symbol, interval, from_date, to_date):
        resolution = RESOLUTIONS.get(interval)
        if resolution is None:
            raise FyersError(400, f"Unsupported interval: {interval}.")
        end = datetime.now(INDIA_TIME) - timedelta(minutes=1)
        start = end - timedelta(days=7)
        try:
            if from_date:
                start = datetime.strptime(from_date, "%Y-%m-%d %H:%M").replace(tzinfo=INDIA_TIME)
            if to_date:
                end = datetime.strptime(to_date, "%Y-%m-%d %H:%M").replace(tzinfo=INDIA_TIME)
        except ValueError as exc:
            raise FyersError(400, "Use YYYY-MM-DD HH:MM for chart dates.") from exc
        if start > end:
            raise FyersError(400, "from_date must be earlier than or equal to to_date.")
        data = await self._get(
            "history", symbol=SYMBOLS[symbol], resolution=resolution, date_format=0,
            range_from=int(start.timestamp()), range_to=int(end.timestamp()), cont_flag=0,
        )
        return [
            [datetime.fromtimestamp(candle[0], INDIA_TIME).isoformat(), *candle[1:]]
            for candle in data.get("candles", [])
        ]

    async def daily_closes(self, symbol, start, end):
        data = await self._get(
            "history", symbol=SYMBOLS[symbol], resolution="1D", date_format=1,
            range_from=start.isoformat(), range_to=end.isoformat(), cont_flag=0,
        )
        closes = {}
        try:
            for candle in data.get("candles") or []:
                session = datetime.fromtimestamp(candle[0], INDIA_TIME).date()
                close = float(candle[4])
                if not start <= session <= end or not isfinite(close) or close <= 0:
                    raise ValueError("Invalid daily candle")
                if session in closes and closes[session] != close:
                    raise ValueError("Conflicting closes for the same session")
                closes[session] = close
        except (IndexError, KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
            raise FyersError(502, f"FYERS returned an invalid daily candle for {symbol}.") from exc
        return closes
