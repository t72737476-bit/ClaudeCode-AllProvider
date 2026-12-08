import React, { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { LayoutDashboard, PlugZap, Route, Settings, ShieldAlert } from 'lucide-react'
import { api, getToken, setToken } from './api.js'
import { useToast } from './Toast.jsx'
import ProvidersPage from './ProvidersPage.jsx'
import RoutingPage from './RoutingPage.jsx'
import DashboardPage from './DashboardPage.jsx'
import SettingsPage from './SettingsPage.jsx'

const TABS = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'providers', label: 'Providers', icon: PlugZap },
  { id: 'routing', label: 'Routing', icon: Route },
  { id: 'settings', label: 'Settings', icon: Settings },
]

function LoginGate({ onDone }) {
  const [value, setValue] = useState('')
  const toast = useToast()
  const submit = async (e) => {
    e.preventDefault()
    setToken(value.trim())
    try {
      await api.getConfig()
      onDone()
    } catch (err) {
      setToken('')
      toast(err.message, 'error')
    }
  }
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-6 px-6">
      <img src="/logo.png" alt="PocketClaude" className="w-40 breathe" />
      <h1 className="text-2xl font-bold tracking-tight">
        Pocket<span className="text-brand">Claude</span>
      </h1>
      <form onSubmit={submit} className="w-full max-w-sm space-y-3">
        <input
          type="password"
          inputMode="text"
          placeholder="Admin token (empty if auth disabled)"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="w-full rounded-lg border border-edge bg-surface px-4 py-3 text-sm outline-none focus:border-brand"
        />
        <button
          type="submit"
          className="w-full rounded-lg bg-brand py-3 text-sm font-semibold text-black active:brightness-90"
        >
          Open Admin
        </button>
      </form>
    </div>
  )
}

export default function App() {
  const [authed, setAuthed] = useState(false)
  const [tab, setTab] = useState('dashboard')
  const [checked, setChecked] = useState(false)
  const toast = useToast()
  const qc = useQueryClient()

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const t = params.get('t')
    if (t) {
      setToken(t)
      params.delete('t')
      const qs = params.toString()
      window.history.replaceState({}, '', window.location.pathname + (qs ? `?${qs}` : ''))
    }
    if (getToken()) {
      api.getConfig().then(() => setAuthed(true)).catch(() => setToken('')).finally(() => setChecked(true))
    } else {
      setChecked(true)
    }
  }, [])

  const health = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const res = await fetch('/healthz')
      if (!res.ok) throw new Error('down')
      return res.json()
    },
    refetchInterval: 5000,
    retry: false,
  })

  if (!checked) return null
  if (!authed) return <LoginGate onDone={() => setAuthed(true)} />

  const serverDown = health.isError

  return (
    <div className="mx-auto min-h-dvh w-full max-w-3xl px-4 pb-24 pt-6">
      <header className="mb-6 flex items-center gap-3">
        <img src="/logo.png" alt="" className="h-9 w-auto" />
        <div className="flex-1">
          <h1 className="text-lg font-bold leading-tight tracking-tight">
            Pocket<span className="text-brand">Claude</span>
          </h1>
          <p className="text-xs text-muted">
            v{health.data?.version || '…'} · config v{health.data?.config_version ?? '…'}
          </p>
        </div>
      </header>

      {serverDown && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2.5 text-sm text-warn">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span className="flex-1">Server unreachable — retrying every 5 s. Actions are paused.</span>
        </div>
      )}

      <nav className="mb-6 grid grid-cols-4 gap-1 rounded-xl border border-edge bg-surface p-1">
        {TABS.map((t) => {
          const Icon = t.icon
          return (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`flex flex-col items-center gap-1 rounded-lg py-2 text-[11px] font-medium ${
                tab === t.id ? 'bg-brand-dim text-brand' : 'text-muted hover:text-ink'
              }`}
            >
              <Icon className="h-4 w-4" />
              {t.label}
            </button>
          )
        })}
      </nav>

      {tab === 'dashboard' && <DashboardPage serverDown={serverDown} />}
      {tab === 'providers' && <ProvidersPage serverDown={serverDown} />}
      {tab === 'routing' && <RoutingPage serverDown={serverDown} />}
      {tab === 'settings' && <SettingsPage onReauth={() => setAuthed(false)} serverDown={serverDown} />}

      <footer className="mt-10 text-center text-[11px] text-muted">
        PocketClaude · independent, not affiliated with Anthropic
      </footer>
    </div>
  )
}
