# DeltaDeck 📊

DeltaDeck is a self-hosted market analytics and backtesting workbench for **NIFTY** and **BANKNIFTY**. It combines a real-time option-spread dashboard, a Nifty/Bank-Nifty pairs-trading simulator, and a hosted market watch with account-based access.

The frontend is a Next.js App Router app. It talks to a FastAPI backend that reads market data from **Angel One SmartAPI**, **FYERS**, or **Kotak Neo** and stores research data in SQLite.

## 🚀 What's inside

| Area | Page | What it does |
| --- | --- | --- |
| Option spread dashboard | `/` | Live NIFTY/BANKNIFTY quotes and Bull Call / Bear Put spread candidates |
| Pairs simulator | `/pairs-simulator` | Backtests the workbook reversal rule on index closes or monthly futures |
| Market watch | `/pairs-simulator` | Hosted 3:00 PM IST snapshot with a provisional reversal check |
| Research tools | CLI | FYERS history sync, portfolio import, signal study, Windows alerts |

## 🏗️ Architecture

```
┌────────────────────┐   /api, /health, /ws   ┌────────────────────┐
│  Next.js (App      │◄──────────────────────►│  FastAPI backend   │
│  Router, React 19) │   server-side rewrites  │  (uvicorn)         │
└────────────────────┘                         └─────────┬──────────┘
                                                         │
                       ┌─────────────────────────────────┼──────────────────────────────┐
                       │                                 │                              │
              ┌────────▼────────┐              ┌─────────▼─────────┐          ┌─────────▼─────────┐
              │  Angel One      │              │  FYERS            │          │  Kotak Neo        │
              │  SmartAPI       │              │  Market Data      │          │  REST quotes      │
              └─────────────────┘              └───────────────────┘          └───────────────────┘
                                                         │
                                                ┌────────▼────────┐
                                                │  SQLite         │
                                                │  pairs_history  │
                                                └─────────────────┘
```

- **Angel One** supplies index quotes, option chains with Greeks, historical candles, the gainers/losers feed, and the WebSocket price stream.
- **FYERS** supplies index quotes, option premiums/Greeks, historical candles, daily index closes, and monthly futures history.
- **Kotak Neo** is an optional fallback for the hosted 3:00 PM quote snapshot.
- **SQLite** stores imported history, accounts, sessions, encrypted FYERS tokens, and saved snapshots.

## 🛠️ Tech stack

### Backend
- **FastAPI** + **uvicorn** — HTTP and WebSocket API
- **Pydantic** — request/response models
- **httpx** / **websockets** — broker and streaming clients
- **SQLite** — local and hosted research data
- **pycryptodome** — AES-GCM sealing of the hosted FYERS token
- **pytest** — test suite

### Frontend
- **Next.js 16 (App Router)** and **React 19**
- **TailwindCSS** — styling
- **Plotly.js** / `react-plotly.js` — market charts
- **Axios** — API client
- **@heroicons/react** — icons

## 📋 Prerequisites

- **Python 3.11** (3.9+ works; Render uses 3.11)
- **Node.js 22 LTS** (see `.nvmrc`)
- A market-data account with API access: **Angel One** or **FYERS**
- Optional: a **Gemini API key** for the AI chat panel
- Optional: a **Kotak Neo consumer key** for the hosted quote fallback

## 🚀 Quick start

### 1. Clone the repository

```bash
git clone https://github.com/raj577/DeltaDeck.git
cd DeltaDeck
```

### 2. Backend setup

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate

pip install -r backend/requirements.txt
```

Create `backend/.env` and choose one market-data provider.

**Angel One:**

```dotenv
MARKET_DATA_PROVIDER=angel
ANGEL_API_KEY=your_api_key
ANGEL_CLIENT_CODE=your_client_code
ANGEL_PASSWORD=your_password
ANGEL_TOTP_TOKEN=your_totp_secret
```

**FYERS:**

```dotenv
MARKET_DATA_PROVIDER=fyers
FYERS_APP_ID=your_fyers_app_id
FYERS_ACCESS_TOKEN=your_fyers_access_token
```

Generate the FYERS token with the [FYERS authentication flow](https://fyers.in/api-docs/v3/getting-started/) or the built-in `python backend/pairs_simulator.py auth` command. FYERS expires access tokens daily; replace the token and restart FastAPI when it expires.

Start the API:

```bash
# Windows helper
start_backend.bat

# Or manually
cd backend
python main.py
```

### 3. Frontend setup

```bash
cd frontend
npm ci
npm run dev
```

Next.js serves the app on **http://localhost:5173** and forwards `/api/*`, `/health`, and `/ws` to FastAPI on port **8000**. Set `BACKEND_URL` in `frontend/.env.local` if the backend runs elsewhere. The dashboard and symbol search load even before broker credentials are configured; market-data panels report the missing configuration instead.

### 4. Open the app

- **Dashboard**: http://localhost:5173
- **Pairs simulator**: http://localhost:5173/pairs-simulator
- **Backend API**: http://localhost:8000
- **API docs**: http://localhost:8000/docs

## 🔧 Configuration

### Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `MARKET_DATA_PROVIDER` | `angel` | `angel` or `fyers` |
| `ANGEL_API_KEY` | — | Angel One SmartAPI key |
| `ANGEL_CLIENT_CODE` | — | Angel One client code |
| `ANGEL_PASSWORD` | — | Angel One PIN |
| `ANGEL_TOTP_TOKEN` | — | Angel One TOTP secret |
| `FYERS_APP_ID` | — | FYERS app ID |
| `FYERS_ACCESS_TOKEN` | — | Dashboard market-data token |
| `FYERS_APP_SECRET` | — | Hosted FYERS login and local `auth` command |
| `FYERS_REDIRECT_URI` | FYERS default | Local `auth` redirect URL |
| `FYERS_PAIRS_REDIRECT_URI` | `<site>/api/pairs-market/callback` | Hosted FYERS callback |
| `GEMINI_API_KEY` | — | Gemini chat |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Allowed browser origins |
| `PORT` | `8000` | API port |
| `PAIRS_DB_PATH` | `backend/pairs_history.sqlite3` | SQLite database |
| `PAIRS_SITE_ORIGIN` | — | Hosted site origin for cookies and FYERS redirects |
| `PAIRS_QUOTE_SCHEDULE` | — | Set `1` to enable the 3:00 PM IST capture |
| `PAIRS_TOKEN_KEY` | — | ≥32-character key that encrypts the hosted FYERS token |
| `PAIRS_SHARE_FYERS_DATA` | — | Set `1` to let non-admins use FYERS views |
| `PAIRS_SHARE_KOTAK_DATA` | — | Set `1` to share Kotak-sourced market watch |
| `KOTAK_NEO_CONSUMER_KEY` / `KOTAK_CONSUMER_KEY` | — | Kotak Neo quotes |
| `KOTAK_NEO_BASE_URL` | `https://mis.kotaksecurities.com` | Kotak API base override |
| `BACKEND_URL` (frontend) | `http://127.0.0.1:8000` | Rewrite target for Next.js |

Never commit `.env` files. The repository ignores `backend/.env`, `frontend/.env`, databases, and SQLite WAL/SHM sidecars.

### Angel One setup

1. Create an account at [Angel One](https://angelone.in).
2. Generate an API key in the API section.
3. Enable TOTP 2FA and copy the TOTP secret.
4. Add the credentials to `backend/.env` and restart FastAPI.

## 📊 API reference

### Health and status
- `GET /health` — service health
- `GET /api/status` — provider and connection status

### Market data
- `GET /api/prices` — current NIFTY/BANKNIFTY quotes (FYERS or Angel One)
- `GET /api/chart-data?symbol=NIFTY&interval=ONE_MINUTE&from_date=…&to_date=…` — OHLC candles
- `GET /api/gainers-losers?data_type=PercOIGainers&expiry_type=NEAR` — Angel One only (501 with FYERS)
- `WS /ws` — Angel One price stream (unavailable with FYERS)
- `GET /api/websocket-info` — connection details

### Option spreads
- `POST /api/recommendations` — body `{"symbol": "NIFTY", "strikes_range": 8}`
- `GET /api/recommendations/{symbol}` — quick GET variant

### AI chat
- `POST /api/gemini-chat` — body `{"question": "…"}`; answers are restricted to option-spread topics

### Pairs simulator
Requires a signed-in pairs account (`deltadeck_pairs_session` cookie).

- `GET /api/pairs-simulator` — run a backtest
  - `source`: `portfolio` | `fyers` | `fyers-futures`
  - `mode`: `two-day` | `replay` | `ratio`
  - `quantity`: `0`–`3` (50/25, 100/45, 25/15, 50/30)
  - `basis`: `daily` (workbook) | `trade` (admin only)
  - `execution`: `pair` | `banknifty`
  - `entry`: `random` | `long-nifty` | `short-nifty`
  - `seed`: reproducible random opening
  - `fill`: `next-close` | `same-close` (futures only)
  - `slippage_bps`: `0`–`100` (futures only)
- `GET /api/pairs-simulator/watch` — latest saved snapshot summary
- `GET /api/pairs-simulator/alert` — latest reversal check

### Accounts (`/api/pairs-access`)
- `POST /login`, `POST /logout`, `GET /me`
- `GET /workbook` — administrator only
- `GET /users`, `POST /users`, `PUT /users/{id}` — administrator only

### Hosted market (`/api/pairs-market`)
- `POST /login` — start hosted FYERS sign-in (admin)
- `GET /callback` — FYERS OAuth callback
- `GET /admin` — provider, token expiry, contracts, last run (admin)
- `POST /contracts` — register monthly futures symbols (admin)
- `POST /contracts/sync-kotak` — import monthly contracts and tokens (admin)
- `GET /snapshot` — saved 3:00 PM IST snapshot

## 🖥️ Dashboard (`/`)

- NIFTY/BANKNIFTY quote cards poll every 30 seconds while the tab is visible.
- With **Angel One**, the page also opens the `/ws` WebSocket for streaming updates.
- Symbol search switches the spread recommendations between NIFTY and BANKNIFTY.
- Spread candidates keep the **buy leg at the money** and the **sell leg out of the money**, filtered to a delta difference of **0.15–0.26**.
- The AI panel answers option-spread questions only; on small screens it opens as a floating chat modal.

## 📈 Nifty / Bank Nifty pairs simulator (`/pairs-simulator`)

The simulator implements the workbook's reversal rule:

> Hold opposite positions in Nifty and Bank Nifty. Reverse after **two consecutive sessions** where both the combined P&L change (`BOTH`) and the Bank Nifty leg change (`BN`) are negative.

### Price sources

| Source | Data | Notes |
| --- | --- | --- |
| **Portfolio CSV marks** | Imported `Copy of KD Arbitrage - Portfolio.csv` | Replays recorded dates, sides, and marks |
| **FYERS daily index closes** | SQLite cache from `pairs_simulator.py sync` | Same dated sides applied to index closes |
| **FYERS monthly futures** | Actual NSE contracts and rolls | Applies lot sizes, costs, and slippage |

### Signals and execution

- **Workbook signals** uses the day-over-day `BOTH`/`BN` change. Administrators can switch to the since-entry comparison.
- **Recorded positions** replays the CSV's dated long/short sides.
- **Ratio moving average** is an exploratory Nifty/Bank-Nifty ratio rule.
- The opening Nifty side is drawn at random by default; use **Draw again** or pick a side to compare both paths. The seed keeps a draw reproducible.
- **Trade** can follow the pair or **Bank Nifty only**. The pair signal still determines reversals; only the traded leg's P&L is booked.
- Futures fills default to the **next session's close**; the signal-day close is available for comparison.

### Futures costs and rolls

- Each leg holds one historical NSE lot, sized by contract month.
- Legs roll at the close **one trading session before expiry**.
- Gross P&L, estimated net P&L, and net drawdown are shown separately.
- Charges include date-based STT, estimated FYERS fees, exchange/clearing/SEBI charges, and configurable slippage (default **1 bp per order**), plus a closing order on the final session.
- The backtest models closing prices only; it excludes margin calls and funding costs.

[FYERS charges](https://fyers.in/charges-list) · [April 2026 STT rates](https://fyers.in/notice-board/revision-in-securities-transaction-tax-stt-effective-april-01-2026)

### Dashboard views

- Chart spot vs. futures marks, cumulative P&L, or drawdown.
- Signal, reversal, and roll markers identify separate events.
- The daily ledger details each leg and both execution modes.
- The roll ledger shows outgoing and incoming contract prices.
- The order-fills view lists every individual fill, including both sides of a roll.
- When a quote snapshot is unavailable, the watch uses saved closes.

## 🔐 Hosted market watch and accounts

The hosted simulator uses administrator-managed accounts:

- The administrator assigns access to portfolio, spot, futures, and market-watch views.
- The workbook guide stays administrator-only.
- FYERS and Kotak-derived views are administrator-only unless `PAIRS_SHARE_FYERS_DATA=1` / `PAIRS_SHARE_KOTAK_DATA=1`.
- The server makes **one batched quote request at 3:00 PM IST** on weekdays and stores spot plus two monthly contracts per index.
- FYERS is tried first; Kotak Neo is the fallback when FYERS sign-in is missing or cannot supply a complete current batch.
- SQLite prevents duplicate captures for the same session, even across restarts.
- Browser notifications appear for signed-in users with watch access while the page is open.

See [DEPLOYMENT.md](DEPLOYMENT.md#pairs-simulator-at-deltadeckmarketmoversspace) for the volume, administrator bootstrap, and FYERS callback setup.

## 🧰 Command-line tools

Run these from the repository root with the project's Python environment.

### Import history and sign in to FYERS

```bash
python backend/pairs_simulator.py auth
python backend/pairs_simulator.py import-portfolio "C:/path/to/Copy of KD Arbitrage  - Portfolio.csv"
python backend/pairs_simulator.py sync
```

- `auth` reads `FYERS_APP_ID`, prompts for the App Secret in a local terminal, opens FYERS in the browser, and saves the access token to `backend/.env`.
- `sync` requests ten years of daily closes through yesterday in India. Use `--start YYYY-MM-DD` and `--end YYYY-MM-DD` for a shorter range. Completed windows are kept on retry, and missing coverage is reported.
- `import-portfolio` writes the ignored local database `backend/pairs_history.sqlite3`.

FYERS lists five years of daily history on Standard and longer history on Prime. [FYERS history plan limits](https://support.fyers.in/portal/en/kb/articles/what-are-the-fyers-api-rate-limits-for-standard-and-prime-plans)

### Local Windows reversal alert

Reads the just-completed five-minute spot and futures candles, compares them with the prior completed session, and posts one Windows notification per date when the rule triggers.

```bash
python backend/pairs_alerts.py run
python backend/pairs_alerts.py status
```

Run `auth` in a private terminal after 6:30 AM IST on trading days. FYERS expires access tokens daily, and the alert needs a current token.

### Study the KD reversal signal

```bash
python backend/kd_reversal_study.py --json-output kd_reversal_study.json
```

- `--refresh` fetches spot and contract-level futures history first (defaults: five years of spot, two years of futures).
- `--spot-start` / `--futures-start` override those ranges.
- `--sheet-csv "C:/path/to/KD Arbitrage - Portfolio.csv"` audits the exported `BOTH`/`BN` values against recorded reversals.
- The study tests both starting orientations, compares spot and futures, and measures 1-, 5-, and 10-session moves around signals.

### Create or reset the hosted administrator

```bash
python backend/pairs_access.py <admin-username>
```

Enter the password at the hidden prompt. The command also revokes the administrator's existing sessions.

## 🗄️ Data storage

The SQLite file (`PAIRS_DB_PATH`) holds:

- `daily_closes` — FYERS daily index closes
- `portfolio_sessions`, `portfolio_pnl` — imported CSV positions and displayed P&L
- `futures_contracts`, `futures_daily_candles`, `futures_candle_variants` — monthly futures history
- `pairs_users`, `pairs_sessions`, `pairs_login_attempts` — accounts, sessions, throttling
- `pairs_fyers_login`, `pairs_fyers_token` — single-use OAuth state and the encrypted token
- `pairs_market_runs` — one snapshot per session
- `pairs_kotak_instruments` — Kotak token mapping

Back up the file through SQLite so committed WAL writes are included. Keep databases and credentials out of Git.

## 🧪 Testing

```bash
# Backend
cd backend
pytest

# Frontend production build
cd frontend
npm run build
```

The backend suite covers spread calculations, Angel One error handling, the two-day rule, futures rolls and lot sizes, the KD study, local alerts, hosted accounts, OAuth state, and Kotak fallback. Broker responses are mocked, so the suite runs offline.

CI runs `pytest` and `next build` on pushes to `main`/`develop` and pull requests to `main` (`.github/workflows/ci.yml`).

## 📁 Project structure

```
DeltaDeck/
├── backend/
│   ├── main.py                 # FastAPI app, routes, WebSocket, Gemini proxy
│   ├── angel_api.py            # Angel One SmartAPI client
│   ├── fyers_api.py            # FYERS quotes, options, candles
│   ├── kotak_quotes.py         # Kotak Neo batch quotes
│   ├── spreads.py              # Spread analysis engine
│   ├── pairs_simulator.py      # CSV import, FYERS sync, workbook simulation
│   ├── futures_simulator.py    # Monthly futures backtest, costs, rolls
│   ├── kd_reversal_study.py    # Signal study and sheet audit
│   ├── fyers_futures.py        # Contract-level futures history
│   ├── pairs_alerts.py         # Local 3 PM reversal alert
│   ├── pairs_access.py         # Accounts, sessions, permissions
│   ├── pairs_hosted_market.py  # Hosted FYERS login, 3 PM capture, snapshots
│   ├── test_*.py               # pytest suite
│   └── requirements.txt
├── frontend/
│   ├── src/app/
│   │   ├── page.jsx            # Dashboard route
│   │   ├── pairs-simulator/    # Simulator route
│   │   └── layout.jsx
│   ├── src/components/         # Spread cards, futures dashboard, accounts, chat
│   ├── src/services/apiService.js
│   ├── next.config.mjs         # /api, /health, /ws rewrites
│   └── package.json
├── .github/workflows/ci.yml
├── render.yaml                 # Render backend service
├── DEPLOYMENT.md               # Hosted deployment guide
├── start_backend.bat
└── start_frontend.bat
```

## 🚀 Deployment

- **Backend**: deploy the repository root to Render using `render.yaml` (build: `pip install -r backend/requirements.txt`, start: `cd backend && uvicorn main:app --host 0.0.0.0 --port $PORT`).
- **Frontend**: deploy `frontend` to Vercel with the Next.js preset and set `BACKEND_URL` to the API origin.
- **Hosted simulator**: use one always-on API instance with a persistent SQLite volume. Follow [DEPLOYMENT.md](DEPLOYMENT.md) for `PAIRS_*` variables, the administrator bootstrap, the FYERS callback, and the Kotak fallback.

## 🔒 Security notes

- Keep `backend/.env` and `frontend/.env*` out of Git; rotate any credential that has ever been committed.
- Hosted pair routes send `Cache-Control: no-store` and `Referrer-Policy: no-referrer`, validate the request origin on writes, and use an HttpOnly, SameSite=Lax session cookie.
- Passwords use `scrypt`; login attempts are throttled per username.
- The hosted FYERS token is sealed with AES-GCM using `PAIRS_TOKEN_KEY`; changing the key requires a fresh FYERS sign-in.
- Restrict `CORS_ORIGINS` to the domains you actually serve.

## ⚠️ Disclaimer

This application is for educational and research purposes only. Trading in financial markets involves substantial risk of loss. The authors are not responsible for any financial losses incurred through the use of this software.

## 📝 License

MIT — see [LICENSE](LICENSE).

## 🙏 Acknowledgments

- [Angel One](https://angelone.in) for SmartAPI
- [FYERS](https://fyers.in) for market data
- [Kotak Neo](https://www.kotaksecurities.com) for the quote fallback
- [FastAPI](https://fastapi.tiangolo.com/), [Next.js](https://nextjs.org/), [React](https://react.dev/), and [Plotly.js](https://plotly.com/javascript/)
