import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Activity, ScrollText } from 'lucide-react'
import { api } from './api.js'

function fmtTokens(n) {
  if (!n) return '0'
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`
  return String(n)
}

function UsagePanel({ serverDown }) {
  const [days, setDays] = useState(7)
  const usage = useQuery({ queryKey: ['usage', days], queryFn: () => api.getUsage(days), enabled: !serverDown })

  if (serverDown || usage.isLoading) return <p className="text-xs text-muted breathe">Loading usage…</p>
  if (usage.isError) return <p className="text-xs text-bad">{usage.error.message}</p>

  const dayKeys = Object.keys(usage.data.days || {}).sort().reverse()
  const totals = {}
  for (const d of dayKeys) {
    for (const [pid, entry] of Object.entries(usage.data.days[d] || {})) {
      const t = (totals[pid] ||= { requests: 0, errors: 0, rate_limited: 0, input_tokens: 0, output_tokens: 0 })
      t.requests += entry.requests
      t.errors += entry.errors
      t.rate_limited += entry.rate_limited
      t.input_tokens += entry.input_tokens
      t.output_tokens += entry.output_tokens
    }
  }
  const pids = Object.keys(totals).sort()

  return (
    <div className="space-y-3">
      <div className="flex gap-1">
        {[1, 7, 0].map((d) => (
          <button
            key={d}
            onClick={() => setDays(d)}
            className={`rounded-lg px-3 py-1.5 text-xs ${days === d ? 'bg-brand-dim text-brand' : 'text-muted hover:text-ink'}`}
          >
            {d === 0 ? 'All time' : d === 1 ? 'Today' : '7 days'}
          </button>
        ))}
      </div>
      {pids.length === 0 ? (
        <p className="rounded-lg border border-edge bg-base/60 px-3 py-3 text-xs text-muted">
          No usage yet. Start a <code className="text-brand">claude</code> session.
        </p>
      ) : (
        <div className="overflow-hidden rounded-lg border border-edge">
          <table className="w-full text-left text-xs">
            <thead className="bg-base/80 text-muted">
              <tr>
                <th className="px-3 py-2 font-medium">Provider</th>
                <th className="px-2 py-2 font-medium">Req</th>
                <th className="px-2 py-2 font-medium">429</th>
                <th className="px-2 py-2 font-medium">Err</th>
                <th className="px-2 py-2 font-medium">In tok</th>
                <th className="px-2 py-2 font-medium">Out tok</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-edge">
              {pids.map((pid) => {
                const t = totals[pid]
                return (
                  <tr key={pid} className="bg-surface/60">
                    <td className="px-3 py-2 font-mono">{pid}</td>
                    <td className="px-2 py-2">{t.requests}</td>
                    <td className={`px-2 py-2 ${t.rate_limited ? 'text-warn' : ''}`}>{t.rate_limited}</td>
                    <td className={`px-2 py-2 ${t.errors ? 'text-bad' : ''}`}>{t.errors}</td>
                    <td className="px-2 py-2 font-mono">{fmtTokens(t.input_tokens)}</td>
                    <td className="px-2 py-2 font-mono">{fmtTokens(t.output_tokens)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

const LEVEL_CLS = {
  warn: 'text-warn',
  error: 'text-bad',
  info: 'text-muted',
}

function EventsPanel({ serverDown }) {
  const events = useQuery({
    queryKey: ['events'],
    queryFn: () => api.getEvents(200),
    enabled: !serverDown,
    refetchInterval: 5000,
  })
  if (serverDown || events.isLoading) return <p className="text-xs text-muted breathe">Loading events…</p>
  if (events.isError) return <p className="text-xs text-bad">{events.error.message}</p>
  const list = events.data.events || []
  if (list.length === 0) return <p className="text-xs text-muted">No events yet.</p>
  return (
    <div className="max-h-72 space-y-1 overflow-y-auto rounded-lg border border-edge bg-base/60 p-2 font-mono text-[11px]">
      {list.map((e, i) => (
        <div key={i} className="flex gap-2">
          <span className="shrink-0 text-muted/60">
            {new Date(e.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
          </span>
          <span className={LEVEL_CLS[e.level] || 'text-muted'}>{e.msg}</span>
        </div>
      ))}
    </div>
  )
}

export default function DashboardPage({ serverDown }) {
  return (
    <div className="space-y-6">
      <section className="space-y-3 rounded-xl border border-edge bg-surface p-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Activity className="h-4 w-4 text-brand" /> Usage per provider
        </h2>
        <UsagePanel serverDown={serverDown} />
      </section>
      <section className="space-y-3 rounded-xl border border-edge bg-surface p-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <ScrollText className="h-4 w-4 text-brand" /> Recent events
        </h2>
        <EventsPanel serverDown={serverDown} />
      </section>
    </div>
  )
}
