import { useState } from 'react'

const symbols = [
  { ticker: 'NIFTY', name: 'NIFTY 50' },
  { ticker: 'BANKNIFTY', name: 'NIFTY Bank', aliases: 'Bank Nifty' },
]

export default function SymbolSearch({ selectedSymbol, onSelect }) {
  const [query, setQuery] = useState('')
  const term = query.toLowerCase().replace(/\s/g, '')
  const matches = symbols.filter(({ ticker, name, aliases = '' }) =>
    [ticker, name, aliases].some(value => value.toLowerCase().replace(/\s/g, '').includes(term))
  )

  return (
    <form
      role="search"
      className="rounded-lg bg-white/60 px-3 py-2"
      onSubmit={event => {
        event.preventDefault()
        if (matches.length === 1) onSelect(matches[0].ticker)
      }}
    >
      <label htmlFor="symbol-search" className="block text-xs font-semibold text-gray-700">Search symbols</label>
      <input
        id="symbol-search"
        type="search"
        value={query}
        onChange={event => setQuery(event.target.value)}
        placeholder="NIFTY or Bank Nifty"
        className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-sm"
      />
      <div className="mt-1 flex flex-wrap gap-1">
        {matches.map(({ ticker }) => (
          <button
            key={ticker}
            type="button"
            aria-pressed={selectedSymbol === ticker}
            onClick={() => onSelect(ticker)}
            className={`rounded px-2 py-1 text-xs font-semibold ${selectedSymbol === ticker ? 'bg-blue-700 text-white' : 'bg-slate-100 text-slate-800 hover:bg-blue-100'}`}
          >
            {ticker}
          </button>
        ))}
        {matches.length === 0 && <span role="status" className="text-xs text-gray-600">No matching symbols</span>}
      </div>
    </form>
  )
}
