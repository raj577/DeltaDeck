# Option Spreads Analyzer 📊

A real-time option spreads analysis application for NIFTY and BANKNIFTY indices using Angel One SmartAPI or FYERS. The Next.js dashboard uses a FastAPI backend and supports symbol search for both indices.

## 🚀 Features

- **Real-time Price Streaming** - NIFTY and BANKNIFTY prices via Angel One WebSocket or FYERS quote polling
- **Option Spread Analysis** - Bull Call and Bear Put spread recommendations
- **Delta-based Filtering** - Spreads filtered by delta difference (0.15-0.26)
- **Interactive Charts** - Historical OHLC data visualization with Plotly.js
- **Professional UI** - Modern trading interface with responsive design
- **Auto-reconnection** - Robust WebSocket connection management
- **Risk Metrics** - P&L calculations, risk-reward ratios, breakeven analysis

## 🏗️ Architecture

```
┌─────────────────┐    WebSocket    ┌──────────────────┐    REST API    ┌─────────────────┐
│   React App     │◄──────────────►│   FastAPI        │◄──────────────►│   Angel One     │
│   (Frontend)    │                 │   (Backend)      │                 │   SmartAPI      │
└─────────────────┘                 └──────────────────┘                 └─────────────────┘
```

## 🛠️ Tech Stack

### Backend
- **FastAPI** - Modern Python web framework
- **WebSocket** - Real-time data streaming
- **Angel One SmartAPI** - Market data integration
- **Pydantic** - Data validation and serialization
- **Asyncio** - Asynchronous programming

### Frontend
- **Next.js App Router and React 19** - Dashboard and same-origin API routing
- **TailwindCSS** - Utility-first CSS framework
- **Plotly.js** - Interactive charts and graphs
- **Axios** - HTTP client for API calls

## 📋 Prerequisites

- Python 3.9+
- Node.js 22 LTS or newer
- A data-enabled Angel One or FYERS account for market data

## 🚀 Quick Start

### 1. Clone the Repository
```bash
git clone https://github.com/yourusername/option-spreads-analyzer.git
cd option-spreads-analyzer
```

### 2. Backend Setup

#### Create Virtual Environment
```bash
python -m venv venv
```

#### Activate Virtual Environment
```bash
# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```

#### Install Dependencies
```bash
pip install -r backend/requirements.txt
```

#### Configure Environment Variables
```bash
# Create backend/.env and choose one provider. For Angel One:
MARKET_DATA_PROVIDER=angel
ANGEL_API_KEY=your_api_key
ANGEL_CLIENT_CODE=your_client_code
ANGEL_PASSWORD=your_password
ANGEL_TOTP_TOKEN=your_totp_secret
```

For a FYERS app with Market Data permission, put these values in `backend/.env` instead:

```dotenv
MARKET_DATA_PROVIDER=fyers
FYERS_APP_ID=your_fyers_app_id
FYERS_ACCESS_TOKEN=your_fyers_access_token
```

Generate an access token using the [FYERS authentication flow](https://fyers.in/api-docs/v3/getting-started/). Replace the token and restart FastAPI when it expires. FYERS supplies index quotes, option premiums and Greeks, and historical candles. The dashboard polls FYERS quotes every 30 seconds while the page is visible. The gainers and losers endpoint and broker WebSocket integration are Angel One features in this app.

#### Start Backend Server
```bash
# Using batch file (Windows)
start_backend.bat

# Or manually
cd backend
python main.py
```

### 3. Frontend Setup

#### Install Dependencies
```bash
cd frontend
npm ci
```

#### Start Development Server

Next.js forwards `/api/*` and `/health` to FastAPI on port 8000. Set `BACKEND_URL` in `frontend/.env.local` if the backend uses a different origin. The dashboard and symbol search can open before broker credentials are configured.

### Nifty / Bank Nifty pairs simulator

Open the **Pairs simulator** from the DeltaDeck header. Use the commands below from the repository root with the Python environment for this project.

**FYERS monthly futures** uses the workbook's BOTH and BN rule on the actual contracts held. It starts with one NSE lot on either side of the pair, uses historical market lots, and rolls each leg at the close one trading session before expiry. Each day's signal uses the change in marked P&L on the contract held since the prior close. The default fills confirmed reversals at the next session's close. You can select signal-day closing fills for comparison.

The futures view shows gross P&L, estimated net P&L and net drawdown. It applies date-based STT, estimated FYERS fees, configurable slippage, and closing costs on the last day. The default slippage assumption is one basis point per order. Bank Nifty-only tracks the same pair signal and books orders and costs for Bank Nifty. The backtest models closing prices and does not include margin calls or funding costs. [FYERS charges](https://fyers.in/charges-list) · [April 2026 STT rates](https://fyers.in/notice-board/revision-in-securities-transaction-tax-stt-effective-april-01-2026)

The futures dashboard displays quote snapshots alongside the historical timeline. Use the chart to compare spot and futures marks, P&L, or drawdown. Signal, reversal, and rollover markers identify separate events. The daily ledger details each leg and both execution modes. The roll ledger shows the outgoing and incoming contract prices. When the quote snapshot is unavailable, the watch uses saved closes.

The trade ledger shows the BUY or SELL side held after each close. Its **Order fills** view shows the action for each individual fill, including both sides of a rollover.

### Hosted market watch and site accounts

The hosted Pairs Simulator uses administrator-managed accounts. The administrator chooses access to portfolio, spot, futures and saved market watch views. The workbook guide is available only to the administrator. The hosted market watch reads SQLite and the server collects one batched FYERS snapshot at 3:00 PM IST. See [deployment setup](DEPLOYMENT.md#pairs-simulator-at-deltadeckmarketmoversspace) for the database volume, administrator bootstrap and FYERS callback.

### Local Windows reversal alert

The local command reads the just-completed five-minute spot and futures candles. It compares the provisional futures values with the prior completed trading session, starting short Nifty and long Bank Nifty. A Windows notification is posted once per date when the rule triggers.

```powershell
python backend/pairs_simulator.py auth
python backend/pairs_alerts.py run
```

Run `auth` in a private local terminal after 6:30 AM IST on trading days. Complete FYERS sign-in in the browser and paste the redirect address into the terminal prompt. FYERS expires access tokens daily, and the local check needs a current token.

```powershell
python backend/pairs_simulator.py import-portfolio "C:/path/to/Copy of KD Arbitrage  - Portfolio.csv"
python backend/pairs_simulator.py auth
python backend/pairs_simulator.py sync
```

The `auth` command reads `FYERS_APP_ID` and prompts for the App Secret in a local terminal. It opens FYERS in your browser and asks you to paste the complete post-login redirect URL into that terminal. It saves the access token in `backend/.env`. If your app uses a custom redirect URL, set `FYERS_REDIRECT_URI` to the exact URL registered with FYERS.

The import and sync commands write to the ignored local database `backend/pairs_history.sqlite3`. The FYERS sync reads `FYERS_APP_ID` and `FYERS_ACCESS_TOKEN` from the environment or `backend/.env`, regardless of the dashboard's selected provider. It requests ten years through yesterday in India, keeps completed downloads on retry, and reports missing coverage. Use `--start YYYY-MM-DD` and `--end YYYY-MM-DD` to request a shorter range. FYERS lists five years of daily history on Standard and longer history on Prime. [FYERS history plan limits](https://support.fyers.in/portal/en/kb/articles/what-are-the-fyers-api-rate-limits-for-standard-and-prime-plans)

**Recorded positions** replays the CSV's dated long/short sides using one price per session. Select **Portfolio CSV marks** for a replay without FYERS credentials, or **FYERS daily index closes** to apply the same dated sides to index closes. Prices and execution timing can differ from the spreadsheet, especially when it records separate closing and opening marks on the same day.

**BOTH + BN for two days** draws the opening Nifty side at random and opens the opposite side in Bank Nifty. The same opening draw is reused when changing price sources, quantities, or the traded legs. Use **Draw again** for a new draw or choose a specific opening side to compare both paths. The default follows the workbook. BOTH is the change in combined marked P&L since the prior session, and BN is the corresponding change in Bank Nifty leg P&L. The pair reverses at the second consecutive close when both changes are strictly negative. Select **Since trade entry (comparison)** for the running-P&L variant.

Set **Trade** to **Bank Nifty only** to follow the pair's Bank Nifty side while calculating P&L and drawdown from that leg. Both indices and the selected quantities still determine the signal. The selected pair's capital is the reference for the return percentage.

For the legacy portfolio CSV, the app's verification table reconstructs the signal from recorded combined and Bank Nifty leg P&L. Its signal dates can differ from the independent simulation, which follows its own positions. For the newer export with BOTH and BN columns, the Python study can audit the displayed signals directly.

**Ratio moving average** is an exploratory rule. It compares the Nifty-to-Bank-Nifty ratio against its trailing average and acts at the next paired close. P&L uses fixed quantities and excludes fees, slippage and contract rolls.

### Study the KD reversal signal

Run this from the repository root to use the cached FYERS history and save per-signal results.

```powershell
python backend/kd_reversal_study.py --json-output kd_reversal_study.json
```

Add `--refresh` to fetch spot and contract-level futures history with the local FYERS credentials before running. The refresh defaults to five years of spot and two years of futures. Use `--spot-start` and `--futures-start` if your FYERS plan provides a different range.

Add `--sheet-csv "C:/path/to/KD Arbitrage - Portfolio.csv"` to compare the exported BOTH and BN values directly with the recorded reversals. The study counts same-session and next-session matches separately and audits the first position row on each date so same-day re-entry rows do not count as a second trading session.

The study tests both starting orientations separately, using the pair's signal for both pair and Bank Nifty-only execution. It compares the full spot history, spot and futures on matched dates, and signals measured from futures P&L. Futures roll at the close one session before expiry. The backtest defaults to the next session's close after a signal, using fixed quantities and gross P&L. The event study measures 1-, 5- and 10-session price moves from the signal close, and compares trend reversals around signals with those on other dates.
```bash
# Using batch file (Windows)
start_frontend.bat

# Or manually
npm run dev
```

### 4. Access the Application

- **Frontend**: http://localhost:5173
- **Backend API**: http://localhost:8000
- **API Documentation**: http://localhost:8000/docs

## 🔧 Configuration

### Angel One API Setup

1. **Create Angel One Account** - Sign up at [Angel One](https://angelone.in)
2. **Generate API Key** - Go to API section in your account
3. **Enable TOTP** - Set up 2FA and get TOTP secret
4. **Configure Environment** - Add credentials to `.env` file

### Environment Variables

```bash
# Angel One API Configuration
ANGEL_API_KEY=your_api_key_here
ANGEL_CLIENT_CODE=your_client_code_here
ANGEL_PASSWORD=your_password_here
ANGEL_TOTP_TOKEN=your_totp_secret_here

# Server Configuration
PORT=8000
CORS_ORIGINS=http://localhost:3000,http://localhost:5173
```

## 📊 API Endpoints

### Health & Status
- `GET /health` - Health check
- `GET /api/status` - API and Angel One connection status

### Market Data
- `GET /api/prices` - Current NIFTY & BANKNIFTY prices
- `GET /api/chart-data` - Historical OHLC data
- `GET /api/gainers-losers` - Top gainers/losers

### Option Spreads
- `POST /api/recommendations` - Get spread recommendations
- `GET /api/recommendations/{symbol}` - Quick recommendations

### WebSocket
- `WS /ws` - Real-time price streaming
- `GET /api/websocket-info` - WebSocket connection info

## 🔄 Real-time Features

### WebSocket Integration
- **Live Price Updates** - NIFTY & BANKNIFTY prices every 2 seconds
- **Connection Status** - Visual indicators for connection state
- **Auto-reconnection** - Automatic reconnection on connection loss
- **Heartbeat Mechanism** - Keeps connection alive

### Spread Analysis
- **Delta Filtering** - Options filtered by delta difference (0.15-0.26)
- **ATM Buy Legs** - Always uses At-The-Money strikes as buy legs
- **Risk Calculations** - Max profit/loss, breakeven, risk-reward ratios
- **P&L Projections** - Profit/loss per 100 points movement

## 🚀 Deployment

### Backend (Render)
```yaml
# render.yaml
services:
  - type: web
    name: option-spreads-api
    env: python
    buildCommand: pip install -r backend/requirements.txt
    startCommand: uvicorn backend.main:app --host 0.0.0.0 --port $PORT
```

### Frontend (Vercel)

Set the project root to `frontend`, select the **Next.js** framework preset, and set the server-side `BACKEND_URL` environment variable to the deployed FastAPI origin before building.

## 🧪 Testing

### Backend Tests
```bash
cd backend
pytest
```

### Frontend Tests
```bash
cd frontend
npm run build
```

## 📁 Project Structure

```
option-spreads-analyzer/
├── backend/
│   ├── main.py              # FastAPI application
│   ├── angel_api.py         # Angel One API client
│   ├── spreads.py           # Spread analysis engine
│   ├── requirements.txt     # Python dependencies
│   └── fyers_api.py         # FYERS market-data client
├── frontend/
│   ├── src/
│   │   ├── components/      # React components
│   │   ├── services/        # API services
│   │   └── App.jsx          # Main application
│   ├── package.json         # Node.js dependencies
│   └── next.config.mjs      # Local and deployed API routing
├── .gitignore              # Git ignore rules
├── README.md               # This file
├── start_backend.bat       # Backend startup script
└── start_frontend.bat      # Frontend startup script
```

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📝 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## ⚠️ Disclaimer

This application is for educational and research purposes only. Trading in financial markets involves substantial risk of loss. The authors are not responsible for any financial losses incurred through the use of this software.

## 🙏 Acknowledgments

- [Angel One](https://angelone.in) for providing the SmartAPI
- [FastAPI](https://fastapi.tiangolo.com/) for the excellent web framework
- [React](https://reactjs.org/) for the frontend framework
- [Plotly.js](https://plotly.com/javascript/) for interactive charts

## 📞 Support

If you encounter any issues or have questions:

1. Check the [Issues](https://github.com/yourusername/option-spreads-analyzer/issues) page
2. Create a new issue with detailed description
3. Include logs and error messages

---

**Happy Trading! 📈**
