'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import FuturesDashboard, { MarketWatch } from '../../components/FuturesDashboard'
import { accountRequest, PairsAdmin, PairsSignIn, VIEW } from '../../components/PairsAccount'

const portfolios = ['50 / 25', '100 / 45', '25 / 15', '50 / 30']
const money = new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', maximumFractionDigits: 0
})
const indexPrice = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const fieldClass = 'mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900'
const sources = {
  'fyers-futures': 'FYERS monthly futures',
  portfolio: 'Portfolio CSV marks',
  fyers: 'FYERS daily index closes',
}

function showPnl(value) {
  return value == null ? '—' : money.format(value)
}

function drawSeed() {
  return crypto.getRandomValues(new Uint32Array(1))[0]
}

function position(side, bankOnly) {
  if (bankOnly && side === 1) return 'Long Bank Nifty'
  if (bankOnly && side === -1) return 'Short Bank Nifty'
  if (side === 1) return 'Long Nifty / Short Bank Nifty'
  if (side === -1) return 'Short Nifty / Long Bank Nifty'
  return 'Flat'
}

function EquityChart({ points, net }) {
  const width = 860
  const height = 230
  const pad = 14
  const values = points.map(point => point.pnl)
  const low = Math.min(0, ...values)
  const high = Math.max(0, ...values)
  const y = value => high === low ? height / 2 : height - pad - (height - 2 * pad) * (value - low) / (high - low)
  const x = index => pad + (width - 2 * pad) * index / Math.max(1, points.length - 1)
  const line = values.map((value, index) => `${x(index)},${y(value)}`).join(' ')

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">{net ? 'Cumulative net P&L' : 'Cumulative P&L'}</h2>
        <span className="text-sm text-slate-500">{points.length.toLocaleString()} paired sessions</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="my-2 w-full" role="img"
        aria-label={`Cumulative profit and loss from ${money.format(low)} to ${money.format(high)}`}>
        <line x1={pad} x2={width - pad} y1={y(0)} y2={y(0)} stroke="#94a3b8" strokeDasharray="5 5" />
        <polyline points={line} fill="none" stroke="#1d4ed8" strokeWidth="2.5" strokeLinejoin="round" />
        <circle cx={x(values.length - 1)} cy={y(values.at(-1))} r="4" fill="#1d4ed8" />
      </svg>
      <div className="flex justify-between text-xs tabular-nums text-slate-500">
        <span>{points[0].date}</span>
        <span>{points.at(-1).date}</span>
      </div>
    </section>
  )
}

function Verification({ verification, basis }) {
  const matches = verification.recorded.filter(row => row.matched).length
  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="space-y-1 px-5 py-4">
        <h2 className="font-semibold">Check against the portfolio CSV</h2>
        <p className="text-sm text-slate-700">
          {matches} of {verification.recorded.length} recorded side changes match the second negative session.
          {' '}{verification.extraSignals.length} additional rule signals occur while following the recorded positions.
        </p>
        <p className="text-sm text-slate-600">
          {basis === 'daily'
            ? 'BOTH is the change in combined P&L. BN is the change in Bank Nifty leg P&L from the previous session.'
            : 'BOTH and BN are combined and Bank Nifty leg P&L since entry.'}
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <thead className="bg-slate-100 text-slate-600">
            <tr>
              <th className="px-5 py-2">Recorded change</th>
              <th className="px-4 py-2">Previous session · BOTH / BN</th>
              <th className="px-4 py-2">Change date · BOTH / BN</th>
              <th className="px-5 py-2">Rule signal</th>
            </tr>
          </thead>
          <tbody>
            {verification.recorded.map(row => (
              <tr key={row.date} className="border-t border-slate-100 tabular-nums">
                <td className="px-5 py-2">{row.date}{!row.closeRecorded && ' (side labels only)'}</td>
                <td className="px-4 py-2">{showPnl(row.previousBoth)} / {showPnl(row.previousBank)}</td>
                <td className="px-4 py-2">{showPnl(row.both)} / {showPnl(row.bank)}</td>
                <td className="px-5 py-2">{row.matched ? 'Match' : row.both == null || row.bank == null ? 'Missing P&L' : 'No match'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {verification.extraSignals.length > 0 && (
        <p className="border-t border-slate-100 px-5 py-3 text-sm text-slate-600">
          Additional signal dates · {verification.extraSignals.join(', ')}
        </p>
      )}
    </section>
  )
}

export default function PairsSimulator() {
  const [user, setUser] = useState(undefined)
  const [error, setError] = useState('')
  useEffect(() => {
    const request = new AbortController()
    async function checkSession() {
      try {
        const loggedIn = await accountRequest('/api/pairs-access/me', { signal: request.signal })
        if (!request.signal.aborted) setUser(loggedIn)
      } catch (error) {
        if (request.signal.aborted) return
        setUser(null)
        if (error.status !== 401) setError(error.message)
      }
    }
    checkSession()
    const timer = window.setInterval(checkSession, 60_000)
    return () => {
      request.abort()
      window.clearInterval(timer)
    }
  }, [])
  async function signOut() {
    try {
      await accountRequest('/api/pairs-access/logout', { method: 'POST' })
      setUser(null)
    } catch (error) {
      setError(error.message)
    }
  }
  if (user === undefined) return <p role="status" className="p-6">Checking your session…</p>
  if (!user) return <>
    {error && <p role="alert" className="bg-red-50 p-3 text-center text-sm text-red-800">{error}</p>}
    <PairsSignIn onLogin={loggedIn => { setError(''); setUser(loggedIn) }} />
  </>
  const allowed = Object.keys(sources).filter(source => user.permissions & VIEW[source])
  return <main className="min-h-screen bg-slate-50 text-slate-900 [color-scheme:light]">
    <div className="mx-auto max-w-6xl space-y-5 px-4 py-8 sm:px-8">
      <header>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href="/" className="text-sm font-semibold text-blue-700 hover:underline">← DeltaDeck</Link>
          <div className="flex items-center gap-3 text-sm">
            <span className="text-slate-600">{user.username}</span>
            <button className="font-semibold text-blue-700 hover:underline" onClick={signOut}>Sign out</button>
          </div>
        </div>
        <h1 className="mt-3 text-3xl font-bold tracking-tight">Nifty / Bank Nifty simulator</h1>
      </header>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {user.admin && <PairsAdmin />}
      {Boolean(user.permissions & VIEW.watch) && <MarketWatch />}
      {allowed.length > 0
        ? <Simulator key={`${user.id}:${user.permissions}`} user={user} allowed={allowed} />
        : !(user.permissions & VIEW.watch) && <p className="rounded-xl border border-slate-200 bg-white p-5 text-sm">
          Your administrator hasn’t enabled any simulator views for this account.
        </p>}
    </div>
  </main>
}

function Simulator({ user, allowed }) {
  const [source, setSource] = useState(allowed[0])
  const [mode, setMode] = useState('two-day')
  const [quantity, setQuantity] = useState('0')
  const [lookback, setLookback] = useState('9')
  const [basis, setBasis] = useState('daily')
  const [execution, setExecution] = useState('pair')
  const [entry, setEntry] = useState('random')
  const [seed, setSeed] = useState(null)
  const [fill, setFill] = useState('next-close')
  const [slippageBps, setSlippageBps] = useState('1')
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [guide, setGuide] = useState(null)
  const futures = source === 'fyers-futures'

  useEffect(() => {
    setSeed(drawSeed())
  }, [])

  async function loadGuide(event) {
    if (!event.currentTarget.open || guide) return
    try {
      setGuide((await accountRequest('/api/pairs-access/workbook')).steps)
    } catch {
      setGuide(null)
    }
  }

  useEffect(() => {
    if (mode === 'two-day' && entry === 'random' && seed === null) return
    const request = new AbortController()
    const params = new URLSearchParams({ source, mode, quantity, execution })
    if (mode === 'ratio') params.set('lookback', lookback)
    if (mode === 'two-day') {
      params.set('basis', basis)
      params.set('entry', entry)
      if (entry === 'random') params.set('seed', seed)
    }
    setResult(null)
    setError(null)
    if (futures) {
      const slippage = Number(slippageBps)
      if (slippageBps === '' || !Number.isFinite(slippage) || slippage < 0 || slippage > 100) {
        setError('Enter slippage from 0 to 100 basis points per order.')
        return
      }
      params.set('fill', fill)
      params.set('slippage_bps', slippageBps)
    }
    if (mode === 'ratio' && (!Number.isInteger(Number(lookback)) || Number(lookback) < 2 || Number(lookback) > 250)) {
      setError('Enter a lookback from 2 to 250 sessions.')
      return
    }
    fetch(`/api/pairs-simulator?${params}`, { signal: request.signal, cache: 'no-store' })
      .then(async response => {
        const body = await response.json()
        if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'The simulator request failed.')
        return body
      })
      .then(setResult)
      .catch(error => {
        if (!request.signal.aborted) setError(error.message)
      })
    return () => request.abort()
  }, [source, mode, quantity, lookback, basis, execution, entry, seed, futures, fill, slippageBps])

  const bankOnly = result?.execution === 'banknifty'
  const points = result?.points ?? []
  const latest = points.at(-1)
  const metrics = latest && [
    [futures ? 'Net P&L' : 'Gross P&L', money.format(result.pnl)],
    futures ? ['Gross P&L', money.format(result.grossPnl)]
      : [bankOnly ? 'Return on reference capital' : 'Return on capital', `${result.returnPct}%`],
    ['Maximum drawdown', money.format(result.maxDrawdown)],
    ['Reversals', Math.max(0, result.changes.length - 1)]
  ]

  return (
    <>
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="grid gap-4 text-sm font-medium sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
            <label>Price source
              <select className={fieldClass} value={source} onChange={event => {
                setSource(event.target.value)
                if (event.target.value === 'fyers-futures' || mode === 'replay') {
                  setMode('two-day')
                  setBasis('daily')
                }
              }}>
                {allowed.map(key => <option key={key} value={key}>{sources[key]}</option>)}
              </select>
            </label>
            {!futures && <label>Reversal rule
              <select className={fieldClass} value={mode} onChange={event => setMode(event.target.value)}>
                <option value="two-day">Workbook signals</option>
                {allowed.includes('portfolio') && <option value="replay">Recorded positions</option>}
                <option value="ratio">Ratio moving average (hypothesis)</option>
              </select>
            </label>}
            <label>{futures ? 'Dashboard view' : 'Trade'}
              <select className={fieldClass} value={execution} onChange={event => setExecution(event.target.value)}>
                <option value="pair">{futures ? 'Compare pair and Bank Nifty only' : 'Nifty + Bank Nifty'}</option>
                <option value="banknifty">Bank Nifty only</option>
              </select>
            </label>
            {user.admin && mode === 'two-day' && !futures && <label>P&L used for the signal
              <select className={fieldClass} value={basis} onChange={event => setBasis(event.target.value)}>
                <option value="daily">Day-over-day change (sheet)</option>
                <option value="trade">Since trade entry (comparison)</option>
              </select>
            </label>}
            {mode === 'two-day' && <label>Opening position
              <select className={fieldClass} value={entry} onChange={event => setEntry(event.target.value)}>
                <option value="random">Random draw</option>
                <option value="long-nifty">Long Nifty / Short Bank Nifty</option>
                <option value="short-nifty">Short Nifty / Long Bank Nifty</option>
              </select>
            </label>}
            {!futures && <label>{execution === 'banknifty' ? 'Signal quantities (Nifty / Bank Nifty)' : 'Nifty / Bank Nifty quantity'}
              <select className={fieldClass} value={quantity} onChange={event => setQuantity(event.target.value)}>
                {portfolios.map((label, index) => <option key={label} value={index}>{label}</option>)}
              </select>
            </label>}
            {futures && <>
              <label>Reversal fill
                <select className={fieldClass} value={fill} onChange={event => setFill(event.target.value)}>
                  <option value="next-close">Next session close</option>
                  <option value="same-close">Signal session close</option>
                </select>
              </label>
              <label>Slippage per order (bps)
                <input className={fieldClass} type="number" min="0" max="100" step="0.1"
                  value={slippageBps} onChange={event => setSlippageBps(event.target.value)} />
              </label>
            </>}
            {mode === 'ratio' && <label>Moving average sessions
              <input className={fieldClass} type="number" min="2" max="250" step="1"
                value={lookback} onChange={event => setLookback(event.target.value)} />
            </label>}
          </div>
          <p className="mt-4 text-sm text-slate-600">
            {futures
              ? 'Net P&L includes estimated charges, entered slippage, and a closing order on the last session.'
              : 'P&L excludes fees, slippage and contract rolls.'}
          </p>
          {user.admin && <details onToggle={loadGuide} className="mt-3 text-sm text-slate-600">
            <summary className="cursor-pointer font-medium text-slate-800">How the workbook rule and rolls work</summary>
            <ol className="mt-2 list-decimal space-y-1 pl-5">
              {guide?.map(step => <li key={step}>{step}</li>)}
            </ol>
          </details>}
          {mode === 'two-day' && result?.opening && (
            <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-slate-600">
              <span>Opening signal · {position(result.opening.niftyDirection, false)}</span>
              {entry === 'random' && (
                <button type="button" onClick={() => setSeed(drawSeed())}
                  className="rounded-md border border-slate-300 px-2 py-1 font-medium text-blue-700 hover:bg-blue-50">
                  Draw again
                </button>
              )}
            </div>
          )}
          {result && source === 'fyers' && (
            <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-600">
              {result.coverage.map(row => <span key={row.symbol}>{row.symbol} cache · {row.start} to {row.end} · {row.sessions} sessions</span>)}
            </div>
          )}
        </section>

        {error && <p role="alert" className="rounded-lg bg-red-50 p-4 text-sm text-red-800">{error}</p>}
        {!result && !error && <p role="status" className="text-sm text-slate-600">Loading simulation…</p>}
        {result && !latest && <p role="status" className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-700">
          {source === 'fyers'
            ? 'No paired FYERS closes for this view. Run the local FYERS sync to populate the SQLite cache. Recorded positions also require the portfolio CSV.'
            : 'No portfolio sessions have been imported into the local SQLite database.'}
        </p>}
        {latest && futures && <FuturesDashboard result={result} />}
        {latest && !futures && <>
          <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {metrics.map(([label, value]) => (
              <div key={label} className="rounded-xl border border-slate-200 bg-white px-4 py-3">
                <dt className="text-sm text-slate-600">{label}</dt>
                <dd className="mt-1 text-xl font-semibold tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <EquityChart points={points} />
          {user.admin && mode === 'two-day' && source === 'portfolio' && (result.verification
            ? <Verification verification={result.verification} basis={basis} />
            : <p className="text-sm text-slate-600">Reimport the portfolio CSV to compare against its displayed P&L.</p>)}
          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            <div className="flex flex-wrap justify-between gap-2 px-5 py-4">
              <h2 className="font-semibold">Position changes</h2>
              <p className="text-sm text-slate-600">
                {`${bankOnly ? 'Reference capital' : 'Capital'} ${money.format(result.capital)} · `}
                {bankOnly ? `Last Bank Nifty mark ${indexPrice.format(latest.banknifty)}`
                  : `Last marks ${indexPrice.format(latest.nifty)} / ${indexPrice.format(latest.banknifty)}`}
              </p>
            </div>
            <div className="max-h-80 overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 bg-slate-100 text-slate-600">
                  <tr>
                    <th className="px-5 py-2">Date</th>
                    <th className="px-5 py-2">Position after close</th>
                    <th className="px-5 py-2 text-right">Cumulative P&L</th>
                  </tr>
                </thead>
                <tbody>
                  {[...result.changes].reverse().map(change => (
                    <tr key={change.date} className="border-t border-slate-100">
                      <td className="whitespace-nowrap px-5 py-2 tabular-nums">{change.date}</td>
                      <td className="px-5 py-2">{position(change.direction, bankOnly)}</td>
                      <td className="px-5 py-2 text-right tabular-nums">{money.format(change.pnl)}</td>
                    </tr>
                  ))}
                  {result.changes.length === 0 && <tr><td colSpan={3} className="px-5 py-3 text-slate-600">No entries for this lookback and date range.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        </>}
    </>
  )
}
