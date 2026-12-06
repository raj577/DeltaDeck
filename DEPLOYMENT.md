# Deployment Guide 🚀

This guide will help you deploy the Option Spreads Analyzer to production using Render (backend) and Vercel (frontend).

## Pairs Simulator at deltadeck.marketmovers.space

Run the FastAPI service on an always-on host with a persistent disk. Put `pairs_history.sqlite3` on that disk using a consistent SQLite backup of the local database. This seeds the historical spot closes, monthly futures and any imported portfolio records. The same file will store site accounts, sessions, encrypted FYERS access tokens and scheduled snapshots. Back up the file through SQLite to include committed writes in the WAL. Keep the database and credentials out of Git and the frontend deployment.

Set these variables on the FastAPI service:

```dotenv
PAIRS_DB_PATH=/var/data/pairs_history.sqlite3
PAIRS_SITE_ORIGIN=https://deltadeck.marketmovers.space
PAIRS_QUOTE_SCHEDULE=1
PAIRS_TOKEN_KEY=<secret-manager value with at least 32 random characters>
FYERS_APP_ID=<your FYERS market-data app ID>
FYERS_APP_SECRET=<your FYERS App Secret>
FYERS_PAIRS_REDIRECT_URI=https://deltadeck.marketmovers.space/api/pairs-market/callback
```

1. In FYERS, register the exact callback URL shown above on the Market Data app. It must match the URL configured on the server. Keep query strings out of request logs at the proxy for this callback because FYERS places a short-lived authorization code there.
2. Set `BACKEND_URL` on the Next.js deployment to the FastAPI service URL and assign `deltadeck.marketmovers.space` as its HTTPS domain. The existing Next.js rewrites keep the browser's API calls and session cookie on this domain. Configure FastAPI's `CORS_ORIGINS` for the same site if other clients need it.
3. Open a private shell on the API host and run `python backend/pairs_access.py <admin-username>` from the repository root. If the shell starts in `backend`, run `python pairs_access.py <admin-username>`. Enter the administrator password at the hidden prompt. This command also resets the existing administrator password and revokes its sessions.
4. Sign in at `/pairs-simulator` and open **Simulator administration**. Create users and choose their views there. FYERS market data and FYERS-derived views remain admin-only by default. If you have written FYERS permission to share that data with users, set `PAIRS_SHARE_FYERS_DATA=1` on the backend to enable those per-user permissions. The workbook guide stays admin-only.
5. Use **Sign in to FYERS** after 6:30 AM IST each trading day. The server makes one batched market-data request in the 3:00 PM IST minute on weekdays. It stores both spot quotes and two monthly contracts per index so it has both sides of a roll. Keep the listed contract months and expiry dates current using **Monthly futures contracts**. Set the expiry from the exchange contract listing, including holiday adjustments.

The schedule needs the API process running at 3:00 PM IST. A sleeping free service can miss the capture. SQLite prevents a second market-data request for the same day even across restarts. The market watch reads the last stored snapshot and shows its capture time. Historical backtests continue to use daily closes. The reversal check uses 3:00 PM observations after the historical seed and is provisional. Browser notifications appear for signed-in users with market watch access and browser permission while the page is open.

Use only one server with a durable SQLite volume. Multiple API processes on that server can share the same database file. Do not use independent database files on separate instances. For the hosted feed, use the server schedule as the collector instead of running the old local Windows alert collector against the same feed.

### Kotak Neo quote fallback

Set `KOTAK_NEO_CONSUMER_KEY` in the API host's secret settings to the same consumer key used by Sanket for Kotak Neo REST market data. DeltaDeck also accepts Sanket's `KOTAK_CONSUMER_KEY` variable name. Both apps use Kotak's production REST endpoint by default. Set `KOTAK_NEO_BASE_URL` only if your setup uses a different Kotak HTTPS API base URL. The integration needs the consumer key for quotes and the NSE F&O instrument list.

In **Simulator administration → Monthly futures contracts**, click **Sync contracts from Kotak** to import the current monthly expiries and tokens into SQLite. Run this when new months are listed. The form also accepts a manual `pSymbol` from the NSE F&O scrip master. The spot index names are built in. See the [Kotak instrument reference](https://github.com/Kotak-Neo/Kotak-Neo/blob/main/docs/market-data-apis/instruments.md).

At 3:00 PM IST the server tries Kotak when FYERS sign-in is missing or the FYERS request cannot supply a complete current batch. Kotak receives one batched quote request. The server records the supplying broker with the snapshot and uses the same saved-data signal calculation. Kotak-sourced market watch results default to administrator-only. Set `PAIRS_SHARE_KOTAK_DATA=1` if your Kotak data permissions allow you to share those results through user accounts.

## 📋 Prerequisites

- GitHub account
- Render account (free tier available)
- Vercel account (free tier available)
- Angel One API credentials
- Gemini AI API key

## 🔧 Backend Deployment (Render)

### Step 1: Prepare Your Repository

1. **Push to GitHub** (if not already done):
   ```bash
   git add .
   git commit -m "Prepare for deployment"
   git push origin main
   ```

### Step 2: Deploy to Render

1. **Go to [Render Dashboard](https://dashboard.render.com/)**
2. **Click "New +" → "Web Service"**
3. **Connect your GitHub repository**
4. **Configure the service:**
   - **Name**: `option-spreads-api`
   - **Region**: Oregon (US West)
   - **Branch**: `main`
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r backend/requirements.txt`
   - **Start Command**: `cd backend && uvicorn main:app --host 0.0.0.0 --port $PORT`

### Step 3: Set Environment Variables

In Render dashboard, add these environment variables:

```bash
# Angel One API Configuration (values come from the broker dashboard)
ANGEL_API_KEY=your_angel_api_key
ANGEL_SECRET_KEY=your_angel_secret_key
ANGEL_CLIENT_CODE=your_angel_client_code
ANGEL_PASSWORD=your_angel_pin
ANGEL_TOTP_TOKEN=your_angel_totp_secret

# Gemini AI Configuration
GEMINI_API_KEY=your_gemini_api_key

# Application Configuration
CORS_ORIGINS=https://your-frontend-domain.vercel.app,http://localhost:3000,http://localhost:5173
PORT=10000
LOG_LEVEL=INFO
```

Add secrets only in the Render dashboard (or your secret manager). Never commit real credentials to the repository.

### Step 4: Deploy

1. **Click "Create Web Service"**
2. **Wait for deployment** (5-10 minutes)
3. **Your API will be available** at: `https://option-spreads-api.onrender.com`

## 🌐 Frontend Deployment (Vercel)

1. Import the repository in Vercel and choose `frontend` as the root directory.
2. Select the **Next.js** framework preset and keep the default output directory.
3. Set `BACKEND_URL` to the deployed FastAPI origin in Vercel's environment variables before building.

### Step 4: Deploy

1. **Click "Deploy"**
2. **Wait for deployment** (2-3 minutes)
3. **Your app will be available** at: `https://your-project-name.vercel.app`

## 🔄 Update CORS Origins

After frontend deployment, update the backend CORS_ORIGINS:

1. **Go to Render dashboard**
2. **Update CORS_ORIGINS** environment variable:
   ```
   https://your-actual-vercel-domain.vercel.app,http://localhost:3000,http://localhost:5173
   ```
3. **Redeploy the backend**

## ✅ Verification Checklist

### Backend Health Check
- [ ] Visit `https://option-spreads-api.onrender.com/health`
- [ ] Should return: `{"status":"healthy","message":"Option Spreads Analyzer API is running",...}`

### API Endpoints Test
- [ ] `GET /api/status` - Check Angel One connection
- [ ] `GET /api/prices` - Get current NIFTY/BANKNIFTY prices
- [ ] `GET /api/recommendations/NIFTY` - Get spread recommendations
- [ ] `POST /api/gemini-chat` - Test AI chat functionality

### Frontend Functionality
- [ ] Real-time price updates working
- [ ] WebSocket connection established
- [ ] Spread recommendations loading
- [ ] AI chat responding to questions
- [ ] Mobile responsive design

## 🐛 Troubleshooting

### Common Issues

#### Backend Issues:
1. **Build Failures**:
   - Check `requirements.txt` is in backend folder
   - Verify Python version compatibility

2. **Angel One API Errors**:
   - Verify all API credentials are correct
   - Check if TOTP token is valid

3. **WebSocket Issues**:
   - Ensure WebSocket URL uses `wss://` for HTTPS
   - Check CORS configuration

#### Frontend Issues:
1. **API Connection Errors**:
   - Verify BACKEND_URL is correct
   - Check CORS origins in backend

2. **Build Failures**:
   - Ensure all dependencies are in package.json
   - Check for TypeScript errors

### Performance Optimization

#### Backend:
- **Free tier limitations**: 512MB RAM, sleeps after 15min inactivity
- **Upgrade to paid plan** for better performance
- **Add Redis caching** for frequently accessed data

#### Frontend:
- **Vercel automatically optimizes** builds
- **Enable compression** for static assets
- **Use CDN** for better global performance

## 📊 Monitoring

### Backend Monitoring:
- **Render Dashboard**: View logs, metrics, and deployment status
- **Health endpoint**: Monitor API availability
- **Error tracking**: Check logs for API errors

### Frontend Monitoring:
- **Vercel Analytics**: Track page views and performance
- **Browser DevTools**: Monitor WebSocket connections
- **User feedback**: Monitor chat functionality

## 🔒 Security Best Practices

### Environment Variables:
- ✅ Never commit API keys to Git
- ✅ Use environment variables for all secrets
- ✅ Rotate API keys regularly

### CORS Configuration:
- ✅ Restrict origins to your domains only
- ✅ Don't use wildcard (*) in production
- ✅ Update origins when domains change

### API Security:
- ✅ Implement rate limiting
- ✅ Add request validation
- ✅ Monitor for unusual activity

## 🚀 Going Live

### Final Steps:
1. **Test all functionality** in production
2. **Update README.md** with live URLs
3. **Share your app** with users
4. **Monitor performance** and user feedback

### Live URLs:
- **Backend API**: `https://option-spreads-api.onrender.com`
- **Frontend App**: `https://your-project-name.vercel.app`
- **API Documentation**: `https://option-spreads-api.onrender.com/docs`

## 🎉 Congratulations!

Your Option Spreads Analyzer is now live and accessible to users worldwide! 

### Features Available:
- ✅ Real-time NIFTY & BANKNIFTY price streaming
- ✅ AI-powered option spread recommendations
- ✅ Interactive chat for trading education
- ✅ Professional trading interface
- ✅ Mobile-responsive design

---

**Need help?** Check the troubleshooting section or create an issue in the GitHub repository.
