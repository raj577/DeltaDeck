"""Read-only Kotak Neo batch quotes for the pairs simulator."""

import csv
import io
import os
import re
from datetime import datetime, timedelta
from math import isfinite
from urllib.parse import quote, urlsplit

import httpx

from fyers_api import INDIA_TIME, SYMBOLS


SPOT = {SYMBOLS["NIFTY"]: ("nse_cm", "Nifty 50"),
        SYMBOLS["BANKNIFTY"]: ("nse_cm", "Nifty Bank")}
PROD_BASE_URL = "https://mis.kotaksecurities.com"
SCRIP_EXPIRY_EPOCH_OFFSET = 315511200


def config():
    return ((os.environ.get("KOTAK_NEO_BASE_URL") or PROD_BASE_URL).strip().rstrip("/"),
            (os.environ.get("KOTAK_NEO_CONSUMER_KEY") or os.environ.get("KOTAK_CONSUMER_KEY", "")).strip())


def validate_url(url):
    origin = urlsplit(url)
    if (origin.scheme != "https" or not (origin.hostname or "").endswith(".kotaksecurities.com")
            or origin.username or origin.password or origin.query or origin.fragment):
        raise ValueError("Kotak Neo returned or was configured with an invalid HTTPS URL.")


def parse_futures_master(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    columns = {name.strip().lower(): name for name in (reader.fieldnames or ())}
    required = ("psymbol", "psymbolname", "pinsttype", "lexpirydate")
    if any(name not in columns for name in required):
        raise ValueError("Kotak's NSE F&O instrument list has unexpected columns.")
    contracts = {}
    for row in reader:
        token, index, kind, raw_expiry = ((row.get(columns[name]) or "").strip() for name in required)
        if index not in SYMBOLS or kind != "FUTIDX" or not re.fullmatch(r"[0-9]{1,18}", token):
            continue
        try:
            expiry = datetime.fromtimestamp(int(raw_expiry) + SCRIP_EXPIRY_EPOCH_OFFSET, INDIA_TIME).date()
        except (ValueError, OverflowError, OSError):
            continue
        symbol = f"NSE:{index}{expiry:%y%b}FUT".upper()
        if symbol in contracts and contracts[symbol] != (index, expiry.isoformat(), token):
            raise ValueError("Kotak listed conflicting tokens for a monthly futures contract.")
        contracts[symbol] = (index, expiry.isoformat(), token)
    if not contracts:
        raise ValueError("Kotak's instrument list contained no Nifty or Bank Nifty monthly futures.")
    return contracts


async def fetch_futures_master():
    base_url, key = config()
    if not key:
        raise ValueError("Configure the Kotak Neo consumer key on the server.")
    validate_url(base_url)
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
            response = await client.get(f"{base_url}/script-details/1.0/masterscrip/file-paths",
                                        headers={"Authorization": key})
            response.raise_for_status()
            urls = response.json()["data"]["filesPaths"]
            url = next((item for item in urls if urlsplit(item).path.lower().endswith("/nse_fo.csv")), None)
            if not url:
                raise ValueError("Kotak did not return an NSE F&O instrument list.")
            validate_url(url)
            master = await client.get(url)
            master.raise_for_status()
    except (httpx.HTTPError, KeyError, TypeError) as exc:
        raise ValueError("Could not download Kotak's NSE F&O instrument list.") from exc
    return parse_futures_master(master.text)


def quote_timestamp(raw):
    try:
        timestamp = datetime.fromtimestamp(int(raw), INDIA_TIME)
    except ValueError:
        # Kotak also returns a JavaScript-style date string in live responses.
        value = str(raw).split(" (", 1)[0]
        timestamp = datetime.strptime(value, "%a %b %d %Y %H:%M:%S GMT%z").astimezone(INDIA_TIME)
    if timestamp.year < 2000:
        raise ValueError("Kotak quote has a placeholder timestamp.")
    return timestamp


def parse_quotes(body, instruments, now):
    if isinstance(body, dict):
        body = body.get("data")
    if not isinstance(body, list):
        raise ValueError("Kotak Neo rejected the quote batch.")

    lookup = {(exchange, token.casefold()): symbol for symbol, (exchange, token) in instruments.items()}
    prices = {}
    previous = set()
    for row in body:
        try:
            symbol = lookup.get((row["exchange"], str(row["exchange_token"]).casefold()))
            if symbol is None:
                continue
            timestamp = quote_timestamp(row["lstup_time"])
            price = float(row["ltp"])
            if not isfinite(price) or price <= 0:
                continue
            if timestamp.date() < now.date():
                previous.add(symbol)
            elif now - timedelta(minutes=5) <= timestamp <= now + timedelta(minutes=1):
                prices[symbol] = price
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
    if prices.keys() == instruments.keys():
        return prices
    if not prices and previous == instruments.keys():
        return {}
    raise ValueError("Kotak Neo did not return fresh quotes for every required instrument.")


async def fetch_quotes(tokens, now):
    base_url, key = config()
    if not (base_url and key):
        raise ValueError("Kotak Neo fallback is not configured.")
    validate_url(base_url)

    instruments = {**SPOT, **{symbol: ("nse_fo", token) for symbol, token in tokens.items()}}
    query = ",".join(f"{exchange}|{quote(token, safe='')}" for exchange, token in instruments.values())
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            response = await client.get(f"{base_url}/script-details/1.0/quotes/neosymbol/{query}/all",
                                        headers={"Authorization": key})
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as exc:
        raise ValueError(f"Kotak Neo quotes returned HTTP {exc.response.status_code}.") from exc
    except (httpx.RequestError, ValueError) as exc:
        raise ValueError("Kotak Neo quotes are unavailable.") from exc
    return parse_quotes(body, instruments, now)
