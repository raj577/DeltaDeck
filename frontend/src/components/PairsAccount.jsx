'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'

export const VIEW = { portfolio: 1, fyers: 2, 'fyers-futures': 4, watch: 8 }
const views = [
  [VIEW.portfolio, 'Portfolio CSV simulation'],
  [VIEW.fyers, 'FYERS spot simulation'],
  [VIEW['fyers-futures'], 'FYERS futures simulation and ledger'],
  [VIEW.watch, '3:00 PM market watch and reversal signals'],
]
const input = 'w-full rounded-lg border border-slate-300 px-3 py-2 text-sm'
const button = 'rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50'

export async function accountRequest(url, options = {}) {
  const response = await fetch(url, {
    cache: 'no-store', ...options,
    headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
  })
  const body = await response.json()
  if (!response.ok) throw Object.assign(new Error(body.detail || 'The request failed.'), { status: response.status })
  return body
}

export function PairsSignIn({ onLogin }) {
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  async function signIn(event) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setMessage('')
    try {
      onLogin(await accountRequest('/api/pairs-access/login', {
        method: 'POST', body: JSON.stringify(Object.fromEntries(fields)),
      }))
    } catch (error) {
      setMessage(error.message)
    } finally {
      setBusy(false)
    }
  }
  return <main className="grid min-h-screen place-items-center bg-slate-50 px-4 text-slate-900 [color-scheme:light]">
    <section className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
      <Link href="/" className="text-sm font-semibold text-blue-700 hover:underline">← DeltaDeck</Link>
      <h1 className="mt-4 text-2xl font-bold">Sign in to the Pairs Simulator</h1>
      <p className="mt-2 text-sm text-slate-600">Use the account created by your DeltaDeck administrator.</p>
      <form onSubmit={signIn} className="mt-6 space-y-4">
        <label className="block space-y-1 text-sm font-medium"><span>Username</span>
          <input name="username" autoComplete="username" required className={input} />
        </label>
        <label className="block space-y-1 text-sm font-medium"><span>Password</span>
          <input name="password" type="password" autoComplete="current-password" required className={input} />
        </label>
        {message && <p role="alert" className="text-sm text-red-700">{message}</p>}
        <button className={button} disabled={busy}>Sign in</button>
      </form>
    </section>
  </main>
}

function ViewOptions({ selected, onChange, sharing, watchSharing }) {
  return <div className="grid gap-2 text-sm sm:grid-cols-2">
    {views.map(([flag, label]) => <label key={flag} className="flex items-start gap-2">
      <input type="checkbox" checked={Boolean(selected & flag)}
        disabled={flag === VIEW.watch ? !watchSharing : flag !== VIEW.portfolio && !sharing}
        onChange={event => onChange(event.target.checked ? selected | flag : selected & ~flag)} />
      <span>{label}</span>
    </label>)}
  </div>
}

function AccountEditor({ user, sharing, watchSharing, onSave }) {
  const [permissions, setPermissions] = useState(user.permissions)
  const [active, setActive] = useState(user.active)
  return <form className="space-y-3 rounded-xl border border-slate-200 p-4" onSubmit={event => {
    event.preventDefault()
    const form = event.currentTarget
    const password = new FormData(form).get('password')
    onSave(`/api/pairs-access/users/${user.id}`, 'PUT',
      { permissions, active, ...(password ? { password } : {}) }, form)
  }}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-semibold">{user.username}</h3>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={active}
        onChange={event => setActive(event.target.checked)} /> Account enabled</label>
    </div>
    <ViewOptions selected={permissions} onChange={setPermissions} sharing={sharing} watchSharing={watchSharing} />
    <label className="block space-y-1 text-sm font-medium">
      <span>New password</span>
      <input name="password" type="password" minLength={12} maxLength={128}
        autoComplete="new-password" placeholder="Leave blank to keep the current password" className={input} />
    </label>
    <button className={button}>Save access</button>
  </form>
}

export function PairsAdmin() {
  const [accounts, setAccounts] = useState(null)
  const [market, setMarket] = useState(null)
  const [permissions, setPermissions] = useState(VIEW.portfolio)
  const [message, setMessage] = useState('')
  const [status, setStatus] = useState('')

  async function load() {
    const [users, broker] = await Promise.all([
      accountRequest('/api/pairs-access/users'), accountRequest('/api/pairs-market/admin'),
    ])
    setAccounts(users)
    setMarket(broker)
  }

  useEffect(() => {
    load().catch(error => setMessage(error.message))
    const result = new URLSearchParams(window.location.search).get('fyers')
    if (result) {
      setStatus(result === 'connected' ? 'FYERS sign-in saved.' : 'FYERS sign-in did not complete. Start a fresh sign-in.')
      window.history.replaceState(null, '', window.location.pathname)
    }
  }, [])

  async function save(url, method, data, form) {
    setMessage('')
    setStatus('')
    try {
      await accountRequest(url, { method, body: JSON.stringify(data) })
      if (form?.elements.password) form.elements.password.value = ''
      await load()
      setStatus('Saved.')
    } catch (error) {
      setMessage(error.message)
    }
  }

  async function connectFyers() {
    setMessage('')
    try {
      const { url } = await accountRequest('/api/pairs-market/login', { method: 'POST' })
      window.location.assign(url)
    } catch (error) {
      setMessage(error.message)
    }
  }

  return <details open className="rounded-xl border border-slate-200 bg-white p-5">
    <summary className="cursor-pointer font-semibold">Simulator administration</summary>
    <div className="mt-4 space-y-5">
      {message && <p role="alert" className="text-sm text-red-700">{message}</p>}
      {status && <p role="status" className="text-sm text-green-700">{status}</p>}
      {market && <section className="space-y-3">
        <h2 className="font-semibold">Market data providers</h2>
        <p className="text-sm text-slate-700">
          {market.connectedUntil ? `Connected until ${new Date(market.connectedUntil).toLocaleString('en-IN', {
            dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata',
          })} IST.` : 'Sign in after 6:30 AM IST on each trading day.'}
          {' '}{market.scheduled ? 'The 3:00 PM IST schedule is enabled.' : 'The server schedule is disabled.'}
        </p>
        <button onClick={connectFyers} className={button} disabled={!market.configured}>Sign in to FYERS</button>
        <p className="break-all text-sm text-slate-600">Registered redirect URL <code>{market.redirectUri}</code></p>
        <p className="text-sm text-slate-700">Kotak Neo fallback · {market.kotakConfigured
          ? 'Consumer key configured.'
          : 'Set the Kotak Neo consumer key on the server.'}</p>
        {market.lastRun && <p className="text-sm text-slate-700">
          Last check {market.lastRun.session} · {market.lastRun.status}{market.lastRun.detail && ` · ${market.lastRun.detail}`}
        </p>}
        <details>
          <summary className="cursor-pointer text-sm font-medium">Monthly futures contracts</summary>
          {market.kotakConfigured && <button type="button" className={`${button} mt-3`}
            onClick={() => save('/api/pairs-market/contracts/sync-kotak', 'POST', {})}>Sync contracts from Kotak</button>}
          <ul className="my-2 space-y-1 text-sm text-slate-600">
            {market.contracts.map(row => <li key={row.symbol}>
              {row.symbol} · {row.expiry}{row.kotakToken && ` · Kotak token ${row.kotakToken}`}
            </li>)}
          </ul>
          <form className="space-y-2" onSubmit={event => {
            event.preventDefault()
            const fields = Object.fromEntries(new FormData(event.currentTarget))
            save('/api/pairs-market/contracts', 'POST', Object.fromEntries(
              Object.entries(fields).filter(([, value]) => value.trim())
            ))
          }}>
            <div className="grid gap-2 sm:grid-cols-3">
              <label className="text-sm">Expiry date<input className={input} name="expiry" type="date" required /></label>
              <label className="text-sm">Nifty symbol<input className={input} name="nifty" placeholder="NSE:NIFTY27MARFUT" required /></label>
              <label className="text-sm">Bank Nifty symbol<input className={input} name="banknifty" placeholder="NSE:BANKNIFTY27MARFUT" required /></label>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              <label className="text-sm">Kotak Nifty instrument token (optional)
                <input className={input} name="kotakNiftyToken" inputMode="numeric" pattern="[0-9]{1,18}" />
              </label>
              <label className="text-sm">Kotak Bank Nifty instrument token (optional)
                <input className={input} name="kotakBankNiftyToken" inputMode="numeric" pattern="[0-9]{1,18}" />
              </label>
            </div>
            <button className={button}>Save contracts</button>
          </form>
        </details>
      </section>}
      {accounts && <section className="space-y-3 border-t border-slate-200 pt-4">
        <h2 className="font-semibold">User access</h2>
        {!accounts.fyersSharing && <p className="text-sm text-slate-600">FYERS views are available to the administrator. User sharing requires provider permission.</p>}
        <form className="space-y-3" onSubmit={event => {
          event.preventDefault()
          save('/api/pairs-access/users', 'POST',
            { ...Object.fromEntries(new FormData(event.currentTarget)), permissions }, event.currentTarget)
        }}>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="text-sm">Username<input className={input} name="username" minLength={3} maxLength={64} required /></label>
            <label className="text-sm">Password<input className={input} name="password" type="password" minLength={12} maxLength={128} autoComplete="new-password" required /></label>
          </div>
          <ViewOptions selected={permissions} onChange={setPermissions} sharing={accounts.fyersSharing}
            watchSharing={accounts.fyersSharing || accounts.kotakSharing} />
          <button className={button}>Create user</button>
        </form>
        {accounts.users.filter(user => !user.admin).map(user =>
          <AccountEditor key={user.id} user={user} sharing={accounts.fyersSharing}
            watchSharing={accounts.fyersSharing || accounts.kotakSharing} onSave={save} />)}
      </section>}
    </div>
  </details>
}
