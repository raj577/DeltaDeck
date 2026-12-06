'use client'

import { useEffect, useMemo, useRef, useState } from 'react'

const legs = ['nifty', 'banknifty']
const names = { nifty: 'Nifty', banknifty: 'Bank Nifty' }
const cash = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const price = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const compact = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 })
const dateLabel = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: '2-digit', timeZone: 'UTC' })
const quoteTime = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' })
const panel = 'rounded-xl border border-slate-200 bg-white'
const control = 'rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus-visible:outline-blue-600'
const events = {
  signal: { label: 'Signal', color: '#b45309', badge: 'bg-amber-100 text-amber-900' },
  reversal: { label: 'Reversal', color: '#7c3aed', badge: 'bg-violet-100 text-violet-900' },
  rolls: { label: 'Roll', color: '#0369a1', badge: 'bg-sky-100 text-sky-900' },
}

const pnl = value => value == null ? '—' : cash.format(value)
const mark = value => value == null ? '—' : price.format(value)
const isoDate = value => dateLabel.format(new Date(`${value}T00:00:00Z`))
const shortContract = contract => contract.replace('NSE:', '')
const pnlTone = value => value > 0 ? 'text-emerald-700' : value < 0 ? 'text-rose-700' : 'text-slate-700'
const hasEvent = (row, key) => key === 'rolls' ? row.events.rolls.length > 0 : Boolean(row.events[key])

function TradeSide({ units, signalOnly = false }) {
  if (!units) return <span className="text-slate-500">Flat</span>
  return <span className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-semibold ${units > 0 ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'}`}>
    {units > 0 ? 'BUY' : 'SELL'}{signalOnly ? ' · signal only' : ''}
  </span>
}

function EventTags({ row }) {
  return <span className="inline-flex flex-wrap gap-1">
    {Object.entries(events).filter(([key]) => hasEvent(row, key)).map(([key, event]) =>
      <span key={key} className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${event.badge}`}>{event.label}</span>
    )}
    {row.events.opened && <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-700">Open</span>}
    {row.events.closed && <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-700">Close</span>}
  </span>
}

export function MarketWatch() {
  const [snapshot, setSnapshot] = useState(null)
  const [notifications, setNotifications] = useState(false)

  useEffect(() => {
    setNotifications(typeof Notification !== 'undefined' && Notification.permission === 'granted')
    const request = new AbortController()
    let timer
    async function update() {
      try {
        const response = await fetch('/api/pairs-market/snapshot', { cache: 'no-store', signal: request.signal })
        const body = response.ok ? await response.json() : null
        if (!request.signal.aborted) setSnapshot(body?.snapshot ?? null)
      } catch {
        if (!request.signal.aborted) setSnapshot(null)
      }
      if (!request.signal.aborted) timer = window.setTimeout(update, 60_000)
    }
    update()
    return () => {
      request.abort()
      window.clearTimeout(timer)
    }
  }, [])

  const alert = snapshot?.signal
  useEffect(() => {
    if (!notifications || alert?.status !== 'reversal') return
    const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata' }).format(new Date())
    if (alert.date !== today) return
    const key = 'deltadeck-pairs-browser-reversal'
    try {
      if (localStorage.getItem(key) === alert.date) return
      new Notification('DeltaDeck reversal signal', {
        body: `${alert.niftySide} Nifty / ${alert.bankniftySide} Bank Nifty. Provisional market snapshot.`,
        tag: `deltadeck-reversal-${alert.date}`,
      })
      localStorage.setItem(key, alert.date)
    } catch {
      // Browsers without desktop notification support still show the alert here.
    }
  }, [alert, notifications])

  return <section className="rounded-xl bg-slate-950 px-5 py-4 text-slate-50">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <h2 className="font-semibold">Market watch</h2>
      <span className="text-xs text-slate-300">
        {snapshot ? `Saved ${snapshot.provider || 'FYERS'} quotes · ${quoteTime.format(new Date(snapshot.receivedAt))} IST` : 'Awaiting the first saved 3:00 PM IST snapshot'}
      </span>
    </div>
    {snapshot && <div className="grid gap-3 sm:grid-cols-2">
      {legs.map(leg => {
        const row = snapshot.indices[leg]
        return <div key={leg} className="rounded-lg border border-slate-700 bg-slate-900 p-3">
          <div className="flex flex-wrap justify-between gap-1.5">
            <h3 className="text-sm font-semibold">{names[leg]}</h3>
            <span className="text-xs text-slate-400">{shortContract(row.contract)}</span>
          </div>
          <dl className="mt-2 grid grid-cols-2 gap-2">
            <div><dt className="text-xs text-slate-400">Spot</dt><dd className="font-mono text-lg">{mark(row.spot)}</dd></div>
            <div><dt className="text-xs text-slate-400">Futures</dt><dd className="font-mono text-lg text-sky-300">{mark(row.futures)}</dd></div>
          </dl>
        </div>
      })}
    </div>}
    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-700 pt-3 text-sm">
      <span className="font-medium text-slate-200">3:00 PM IST reversal check</span>
      <span className={`text-xs ${alert?.status === 'reversal' ? 'font-semibold text-amber-300' : 'text-slate-300'}`}>
        {!alert ? 'Reversal check unavailable' : alert.status === 'reversal'
          ? `${isoDate(alert.date)} · ${alert.niftySide} Nifty / ${alert.bankniftySide} Bank Nifty · provisional`
          : `${isoDate(alert.date)} · No reversal`}
      </span>
      {!notifications && <button type="button" className="text-xs font-medium text-sky-200 hover:underline"
        onClick={async () => {
          if (typeof Notification !== 'undefined') setNotifications(await Notification.requestPermission() === 'granted')
        }}>Enable alerts while this page is open</button>}
    </div>
  </section>
}

function StrategyChart({ rows, series, selectedDate, onSelect, showEvents, showZero, unit, format }) {
  const [hover, setHover] = useState(null)
  const selected = rows.findIndex(row => row.date === selectedDate)
  const index = hover !== null && hover < rows.length ? hover : selected >= 0 ? selected : rows.length - 1
  const active = rows[index]
  const values = series.flatMap(line => rows.map(line.value)).filter(Number.isFinite)
  if (showZero) values.push(0)
  const high = Math.max(...values)
  const low = Math.min(...values)
  const padding = Math.max((high - low) * 0.1, 1)
  const top = high + padding
  const bottom = low - padding
  const width = 1000
  const height = 220
  const x = i => rows.length === 1 ? width / 2 : i * width / (rows.length - 1)
  const y = value => (top - value) / (top - bottom) * height
  const ticks = Array.from({ length: 5 }, (_, i) => top - (top - bottom) * i / 4)

  function pointIndex(event) {
    const rect = event.currentTarget.getBoundingClientRect()
    return Math.max(0, Math.min(rows.length - 1, Math.round((event.clientX - rect.left) / rect.width * (rows.length - 1))))
  }

  function moveSelection(event) {
    const next = {
      ArrowLeft: Math.max(0, index - 1), ArrowRight: Math.min(rows.length - 1, index + 1),
      Home: 0, End: rows.length - 1,
    }[event.key]
    if (next === undefined) return
    event.preventDefault()
    setHover(null)
    onSelect(rows[next].date)
  }

  return <>
    <div className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
      {series.map(line => <span key={line.name} className="inline-flex items-center gap-1.5">
        <span className="inline-block h-2 w-2 rounded-full" style={{ backgroundColor: line.color }} />{line.name}
      </span>)}
      {showEvents && Object.values(events).map(event =>
        <span key={event.label} className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rotate-45" style={{ backgroundColor: event.color }} />{event.label}
        </span>
      )}
    </div>
    <div className="flex">
      <div className="relative w-14 shrink-0 text-[11px] tabular-nums text-slate-500">
        {ticks.map((tick, i) =>
          <span className="absolute right-2 -translate-y-1/2" style={{ top: `${i * 25}%` }} key={i}>
            {unit}{compact.format(tick)}
          </span>
        )}
      </div>
      <svg className="h-[220px] w-full overflow-visible rounded-sm outline-offset-4 focus-visible:outline-blue-600"
        viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none"
        role="slider" tabIndex={0} aria-label="Select a chart session" aria-valuemin={0}
        aria-valuemax={rows.length - 1} aria-valuenow={index} aria-valuetext={isoDate(active.date)}
        onKeyDown={moveSelection} onPointerMove={event => setHover(pointIndex(event))}
        onPointerLeave={() => setHover(null)} onClick={event => onSelect(rows[pointIndex(event)].date)}>
        {ticks.map((tick, i) => <line key={i} x1={0} x2={width} y1={y(tick)} y2={y(tick)} stroke="#e2e8f0" />)}
        {showZero && <line x1={0} x2={width} y1={y(0)} y2={y(0)} stroke="#94a3b8" strokeDasharray="5 5" />}
        {showEvents && rows.flatMap((row, i) => Object.entries(events).map(([key, event], slot) =>
          hasEvent(row, key) && <line key={`${row.date}-${key}`} x1={x(i)} x2={x(i)} y1={slot * 7} y2={slot * 7 + 6}
            stroke={event.color} strokeWidth={2.5} vectorEffect="non-scaling-stroke" />
        ))}
        {series.map(line => <polyline key={line.name} points={rows.map((row, i) => `${x(i)},${y(line.value(row))}`).join(' ')}
          fill="none" stroke={line.color} strokeWidth={2} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />)}
        <line x1={x(index)} x2={x(index)} y1={0} y2={height} stroke="#64748b" strokeDasharray="4 4" />
      </svg>
    </div>
    <div className="ml-14 mt-2 flex justify-between text-[11px] tabular-nums text-slate-500">
      <span>{isoDate(rows[0].date)}</span><span>{isoDate(rows.at(-1).date)}</span>
    </div>
    <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 border-t border-slate-100 pt-3 text-xs text-slate-700">
      <strong>{isoDate(active.date)}</strong>
      {series.map(line => <span key={line.name}>{line.name} <span className="font-semibold tabular-nums">{format(line.value(active))}</span></span>)}
      <EventTags row={active} />
    </div>
  </>
}

function SessionDetail({ row, points, changes, bankOnly, detailRef }) {
  const openedOn = changes.findLast(change => change.date <= row.date)?.date
  const positionRow = row.events.closed ? points.findLast(point => point.date < row.date) : row

  return <section ref={detailRef} className={`${panel} scroll-mt-4 p-4 sm:p-5`}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="font-semibold">Session detail · {isoDate(row.date)}</h2>
      <EventTags row={row} />
    </div>
    <dl className="my-3 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
      {row.signal && <><div><dt className="text-xs text-slate-500">BOTH · daily pair move</dt><dd className={`font-semibold ${pnlTone(row.signal.both)}`}>{pnl(row.signal.both)}</dd></div>
      <div><dt className="text-xs text-slate-500">BN · daily Bank Nifty move</dt><dd className={`font-semibold ${pnlTone(row.signal.bank)}`}>{pnl(row.signal.bank)}</dd></div></>}
      <div><dt className="text-xs text-slate-500">Pair drawdown</dt><dd className="font-semibold">{pnl(row.performance.pair.drawdown)}</dd></div>
      <div><dt className="text-xs text-slate-500">Bank Nifty-only drawdown</dt><dd className="font-semibold">{pnl(row.performance.banknifty.drawdown)}</dd></div>
    </dl>
    {row.events.reversal && <p className="mb-3 text-sm text-violet-800">
      Filled at the close from the {isoDate(row.events.reversal.date)} signal.
    </p>}
    {row.events.closed && <p className="mb-3 text-sm text-slate-600">
      {bankOnly ? 'The Bank Nifty position closed' : 'Both positions closed'} at this session’s close.
    </p>}
    <div className="grid gap-2 sm:grid-cols-2">
      {legs.map(leg => {
        const held = row.marks[leg]
        const signalOnly = bankOnly && leg === 'nifty'
        const rolledOn = points.findLast(point => point.date <= row.date &&
          point.events.rolls.some(roll => roll.leg === leg))?.date
        return <div key={leg} className="rounded-lg bg-slate-50 p-3 text-sm">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="font-semibold">{names[leg]}</h3>
            <span className="text-xs text-slate-500">{shortContract(held.contract)} · {held.lot} units per lot</span>
          </div>
          <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-2 border-b border-slate-200 pb-2">
            <div>
              <dt className="text-xs text-slate-500">{row.events.closed ? 'Side before close' : 'Side after close'}</dt>
              <dd><TradeSide units={positionRow?.marks[leg].units} signalOnly={signalOnly} /></dd>
            </div>
            {openedOn && positionRow && <div>
              <dt className="text-xs text-slate-500">{signalOnly ? 'Signal side since' : 'Position opened'}</dt>
              <dd className="font-medium"><time dateTime={openedOn}>{isoDate(openedOn)}</time></dd>
            </div>}
            {openedOn && rolledOn > openedOn && <div>
              <dt className="text-xs text-slate-500">Contract rolled</dt>
              <dd className="font-medium"><time dateTime={rolledOn}>{isoDate(rolledOn)}</time></dd>
            </div>}
          </dl>
          <dl className="mt-2 grid grid-cols-3 gap-1 tabular-nums">
            <div><dt className="text-xs text-slate-500">Spot close</dt><dd>{mark(row.spot?.[leg])}</dd></div>
            <div><dt className="text-xs text-slate-500">Futures close</dt><dd>{mark(held.close)}</dd></div>
            <div><dt className="text-xs text-slate-500">Leg net P&L</dt><dd className={pnlTone(row.performance[leg].dailyNet)}>{pnl(row.performance[leg].dailyNet)}</dd></div>
          </dl>
          {row.signal && held.priorClose != null && <p className="mt-2 text-xs text-slate-600">
            Signal mark · {held.markedUnits} units × ({mark(held.heldClose)} − {mark(held.priorClose)})
          </p>}
        </div>
      })}
    </div>
  </section>
}

function Ledger({ points, rolls, orders, bankOnly, onSelect, selectedDate }) {
  const [view, setView] = useState('sessions')
  const [filter, setFilter] = useState('all')
  const [page, setPage] = useState(0)
  const pageSize = 20
  const items = (view === 'rolls' ? rolls : view === 'orders' ? orders
    : points.filter(row => filter === 'all' || hasEvent(row, filter))).slice().reverse()
  const pageCount = Math.max(1, Math.ceil(items.length / pageSize))
  const current = Math.min(page, pageCount - 1)
  const visible = items.slice(current * pageSize, (current + 1) * pageSize)
  const columns = ['Session', 'Events', 'Nifty side', 'Bank Nifty side', 'Nifty leg', 'Bank Nifty leg', 'Pair daily net', 'Pair cumulative', 'Bank-only cumulative', 'Pair drawdown', 'Bank-only drawdown']

  return <section className={`${panel} overflow-hidden`}>
    <div className="flex flex-wrap items-center justify-between gap-2 p-4">
      <h2 className="font-semibold">Trade ledger</h2>
      <div className="flex flex-wrap gap-2">
        <select aria-label="Ledger view" className={control} value={view} onChange={event => {
          setView(event.target.value)
          setPage(0)
        }}>
          <option value="sessions">Daily P&L and drawdown</option>
          <option value="rolls">Contract rolls</option>
          <option value="orders">Order fills</option>
        </select>
        {view === 'sessions' && <select aria-label="Filter sessions" className={control} value={filter} onChange={event => {
          setFilter(event.target.value)
          setPage(0)
        }}>
          <option value="all">All sessions</option>
          <option value="signal">Signals</option>
          <option value="reversal">Reversals</option>
          <option value="rolls">Roll days</option>
        </select>}
      </div>
    </div>
    <div className="overflow-x-auto">
      {view === 'sessions' ? <table className="w-full whitespace-nowrap text-left text-sm tabular-nums">
        <thead className="bg-slate-100 text-xs text-slate-600"><tr>{columns.map((heading, i) =>
          <th scope="col" key={heading} className={`px-3 py-2 ${i > 3 ? 'text-right' : ''}`}>{heading}</th>
        )}</tr></thead>
        <tbody>{visible.map(row => <tr key={row.date} className={`border-t border-slate-100 ${row.date === selectedDate ? 'bg-sky-50' : ''}`}>
          <td className="px-3 py-2"><button type="button" className="font-medium text-blue-700 hover:underline"
            onClick={() => onSelect(row.date)}>{isoDate(row.date)}</button></td>
          <td className="px-3 py-2"><EventTags row={row} /></td>
          <td className="px-3 py-2"><TradeSide units={row.marks.nifty.units} signalOnly={bankOnly} /></td>
          <td className="px-3 py-2"><TradeSide units={row.marks.banknifty.units} /></td>
          {[row.performance.nifty.dailyNet, row.performance.banknifty.dailyNet, row.performance.pair.dailyNet,
            row.performance.pair.netPnl, row.performance.banknifty.netPnl, row.performance.pair.drawdown, row.performance.banknifty.drawdown].map((value, i) =>
            <td key={i} className={`px-3 py-2 text-right ${i < 5 ? pnlTone(value) : 'text-slate-700'}`}>{pnl(value)}</td>
          )}
        </tr>)}</tbody>
      </table> : view === 'orders' ? <table className="w-full whitespace-nowrap text-left text-sm tabular-nums">
        <thead className="bg-slate-100 text-xs text-slate-600"><tr>
          {['Fill date', 'Leg', 'Side', 'Contract', 'Units', 'Fill mark'].map(heading =>
            <th scope="col" key={heading} className="px-3 py-2">{heading}</th>
          )}
        </tr></thead>
        <tbody>{visible.map(row => <tr key={`${row.date}-${row.contract}`} className="border-t border-slate-100">
          <td className="px-3 py-2"><button type="button" className="font-medium text-blue-700 hover:underline"
            onClick={() => onSelect(row.date)}>{isoDate(row.date)}</button></td>
          <td className="px-3 py-2">{names[row.leg]}</td>
          <td className="px-3 py-2"><TradeSide units={row.units} /></td>
          <td className="px-3 py-2 font-mono text-xs">{shortContract(row.contract)}</td>
          <td className="px-3 py-2">{Math.abs(row.units)}</td>
          <td className="px-3 py-2">{mark(row.price)}</td>
        </tr>)}</tbody>
      </table> : <table className="w-full whitespace-nowrap text-left text-sm tabular-nums">
        <thead className="bg-slate-100 text-xs text-slate-600"><tr>
          {['Roll date', 'Index', 'Outgoing contract', 'Exit mark', 'Incoming contract', 'Entry mark', 'Price gap', 'Exit → entry orders'].map(heading =>
            <th scope="col" key={heading} className="px-3 py-2">{heading}</th>
          )}
        </tr></thead>
        <tbody>{visible.map(row => <tr key={`${row.date}-${row.leg}`} className="border-t border-slate-100">
          <td className="px-3 py-2"><button type="button" className="font-medium text-blue-700 hover:underline"
            onClick={() => onSelect(row.date)}>{isoDate(row.date)}</button></td>
          <td className="px-3 py-2">{names[row.leg]}</td>
          <td className="px-3 py-2 font-mono text-xs">{shortContract(row.outgoing)}</td>
          <td className="px-3 py-2">{mark(row.exit)}</td>
          <td className="px-3 py-2 font-mono text-xs">{shortContract(row.incoming)}</td>
          <td className="px-3 py-2">{mark(row.entry)}</td>
          <td className="px-3 py-2">{mark(row.entry - row.exit)}</td>
          <td className="px-3 py-2"><TradeSide units={-row.exitUnits} /> {Math.abs(row.exitUnits)}
            {' → '}<TradeSide units={row.entryUnits} /> {Math.abs(row.entryUnits)}</td>
        </tr>)}</tbody>
      </table>}
    </div>
    {view === 'rolls' && <p className="px-4 py-2 text-xs text-slate-500">The entry mark minus the exit mark is the contract price gap. The backtest values each contract separately.</p>}
    {view === 'sessions' && <p className="px-4 py-2 text-xs text-slate-500">Side shows the position after the close. Order fills shows what the simulator bought or sold each day.</p>}
    {!items.length && <p className="px-4 py-3 text-sm text-slate-600">No events for this filter.</p>}
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 p-3 text-xs text-slate-600">
      <span>{items.length ? `${current * pageSize + 1}–${Math.min((current + 1) * pageSize, items.length)} of ${items.length}` : '0 results'}</span>
      <div className="flex gap-2">
        <button type="button" className={`${control} disabled:opacity-40`} disabled={!current} onClick={() => setPage(current - 1)}>Newer</button>
        <button type="button" className={`${control} disabled:opacity-40`} disabled={current >= pageCount - 1} onClick={() => setPage(current + 1)}>Older</button>
      </div>
    </div>
  </section>
}

export default function FuturesDashboard({ result }) {
  const points = result.points
  const [metric, setMetric] = useState('netPnl')
  const [market, setMarket] = useState('nifty')
  const [range, setRange] = useState('all')
  const [selectedDate, setSelectedDate] = useState(points.at(-1).date)
  const detail = useRef(null)
  const latest = points.at(-1)
  const selected = points.find(row => row.date === selectedDate) ?? latest
  const viewingMarks = metric === 'marks'
  const bankOnly = result.execution === 'banknifty'
  const visible = useMemo(() => range === 'all' ? points : points.slice(-Number(range)), [points, range])
  const series = viewingMarks ? [
    { name: 'Spot', color: '#64748b', value: row => row.spot[market] },
    { name: 'Futures', color: '#0284c7', value: row => row.marks[market].close },
  ] : [
    ...(!bankOnly ? [{ name: 'Pair', color: '#1d4ed8', value: row => row.performance.pair[metric] }] : []),
    { name: 'Bank Nifty only', color: '#047857', value: row => row.performance.banknifty[metric] },
    ...(!bankOnly && metric === 'dailyNet' ? [{ name: 'Nifty leg', color: '#64748b', value: row => row.performance.nifty.dailyNet }] : []),
  ]
  function jumpTo(date) {
    if (!visible.some(row => row.date === date)) setRange('all')
    setSelectedDate(date)
    detail.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }
  const summaries = [
    ['Pair net P&L', latest.performance.pair.netPnl],
    ['Bank Nifty-only net P&L', latest.performance.banknifty.netPnl],
    ['Pair max drawdown', latest.performance.pair.maxDrawdown],
    ['Bank Nifty-only max drawdown', latest.performance.banknifty.maxDrawdown],
  ]
  return <div className="space-y-4">
    <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
      {summaries.map(([label, value], i) => <div key={label} className={`${panel} px-4 py-3`}>
        <dt className="text-xs font-medium text-slate-600">{label}</dt>
        <dd className={`mt-1 text-xl font-semibold tabular-nums ${i < 2 ? pnlTone(value) : 'text-slate-900'}`}>{pnl(value)}</dd>
      </div>)}
    </dl>
    <section className={`${panel} p-4 sm:p-5`}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div><h2 className="font-semibold">Strategy timeline</h2>
          <p className="mt-0.5 text-xs text-slate-500">{points.length} sessions · {result.changes.length - 1} reversals · {result.rolls.length} leg rolls</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <select aria-label="Chart series" className={control} value={metric} onChange={event => setMetric(event.target.value)}>
            <option value="netPnl">Cumulative net P&L</option>
            <option value="dailyNet">Daily net P&L</option>
            <option value="drawdown">Drawdown</option>
            <option value="marks">Spot vs futures marks</option>
          </select>
          {viewingMarks && <select aria-label="Market index" className={control} value={market} onChange={event => setMarket(event.target.value)}>
            {legs.map(leg => <option key={leg} value={leg}>{names[leg]}</option>)}
          </select>}
          <select aria-label="Chart range" className={control} value={range} onChange={event => setRange(event.target.value)}>
            <option value="all">All sessions</option>
            <option value="90">Last 90</option>
            <option value="30">Last 30</option>
          </select>
        </div>
      </div>
      <StrategyChart key={`${metric}-${range}`} rows={visible} series={series} selectedDate={selected.date} onSelect={setSelectedDate}
        showEvents showZero={!viewingMarks} unit={viewingMarks ? '' : '₹'} format={viewingMarks ? mark : pnl} />
      {viewingMarks && <p className="mt-2 text-xs text-slate-500">Futures marks switch contracts on roll dates. The P&L calculation uses the outgoing contract for that session.</p>}
    </section>
    <SessionDetail row={selected} points={points} changes={result.changes} bankOnly={bankOnly} detailRef={detail} />
    <Ledger points={points} rolls={result.rolls} orders={result.orders} bankOnly={bankOnly} onSelect={jumpTo} selectedDate={selected.date} />
  </div>
}
