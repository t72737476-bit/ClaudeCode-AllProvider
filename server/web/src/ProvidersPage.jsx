import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, Eye, EyeOff, KeyRound, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { api } from './api.js'
import { useToast } from './Toast.jsx'

const STATUS_STYLES = {
  valid: 'bg-ok/15 text-ok border-ok/30',
  invalid: 'bg-bad/15 text-bad border-bad/30',
  untested: 'bg-warn/10 text-warn border-warn/30',
}

function KeyRow({ pid, entry, index, onSaved, disabled }) {
  const toast = useToast()
  const qc = useQueryClient()
  const del = useMutation({
    mutationFn: () => api.deleteKey(pid, index),
    onSuccess: () => {
      toast('Key removed', 'success')
      qc.invalidateQueries({ queryKey: ['config'] })
      onSaved?.()
    },
    onError: (e) => toast(e.message, 'error'),
  })
  return (
    <div className="flex items-center gap-2 rounded-lg border border-edge bg-base/60 px-2.5 py-2 text-xs">
      <KeyRound className="h-3.5 w-3.5 shrink-0 text-muted" />
      <span className="flex-1 font-mono">{entry.masked}</span>
      <span className={`rounded border px-1.5 py-0.5 text-[10px] ${STATUS_STYLES[entry.status] || STATUS_STYLES.untested}`}>
        {entry.status}
      </span>
      <button
        disabled={disabled || del.isPending}
        onClick={() => del.mutate()}
        className="rounded p-1 text-muted hover:text-bad disabled:opacity-40"
        aria-label="Delete key"
      >
        <Trash2 className="h-3.5 w-3.5" />
      </button>
    </div>
  )
}

function AddKeyForm({ pid, onSaved, disabled }) {
  const [value, setValue] = useState('')
  const [show, setShow] = useState(false)
  const toast = useToast()
  const qc = useQueryClient()
  const add = useMutation({
    mutationFn: (key) => api.addKey(pid, { key, validate: true }),
    onSuccess: (res) => {
      setValue('')
      if (res.status === 'valid') toast('Key valid — saved', 'success')
      else toast(`Key saved but invalid: ${res.error}`, 'error')
      qc.invalidateQueries({ queryKey: ['config'] })
      onSaved?.()
    },
    onError: (e) => toast(e.message, 'error'),
  })
  return (
    <div className="flex gap-2">
      <div className="relative flex-1">
        <input
          type={show ? 'text' : 'password'}
          placeholder="Paste API key"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="w-full rounded-lg border border-edge bg-base px-3 py-2 pr-9 font-mono text-xs outline-none focus:border-brand"
        />
        <button
          type="button"
          onClick={() => setShow((s) => !s)}
          className="absolute right-2 top-1/2 -translate-y-1/2 text-muted hover:text-ink"
          aria-label="Toggle visibility"
        >
          {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
      <button
        disabled={disabled || add.isPending || !value.trim()}
        onClick={() => add.mutate(value.trim())}
        className="rounded-lg bg-brand px-3 py-2 text-xs font-semibold text-black disabled:opacity-40"
      >
        {add.isPending ? 'Validating…' : 'Validate & Save'}
      </button>
    </div>
  )
}

export function ProviderCard({ p, serverDown }) {
  const toast = useToast()
  const qc = useQueryClient()
  const invalidate = () => qc.invalidateQueries({ queryKey: ['config'] })

  const toggle = useMutation({
    mutationFn: () => api.toggleProvider(p.id, !p.enabled),
    onSuccess: (_, enabled) => {
      toast(`${p.label} ${enabled ? 'enabled' : 'disabled'}`, 'success')
      invalidate()
    },
    onError: (e) => toast(e.message, 'error'),
  })
  const test = useMutation({
    mutationFn: () => api.testProvider(p.id),
    onSuccess: (res) => {
      if (res.ok) toast(`${p.label} reachable · ${res.models.length} models · ${res.latency_ms} ms`, 'success')
      else toast(`${p.label} test failed: ${res.error}`, 'error')
      invalidate()
    },
    onError: (e) => toast(e.message, 'error'),
  })
  const del = useMutation({
    mutationFn: () => api.deleteCustom(p.id),
    onSuccess: () => {
      toast(`${p.label} removed`, 'success')
      invalidate()
    },
    onError: (e) => toast(e.message, 'error'),
  })

  const statusPill = !p.enabled
    ? { text: 'disabled', cls: 'bg-edge/60 text-muted border-edge' }
    : p.ready
      ? { text: 'ready', cls: 'bg-ok/15 text-ok border-ok/30' }
      : { text: p.ready_reason, cls: 'bg-warn/10 text-warn border-warn/30' }
  const breakerOpen = p.breaker?.open

  return (
    <div className={`rounded-xl border bg-surface p-4 ${p.enabled ? 'border-edge' : 'border-edge/50 opacity-70'}`}>
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-edge bg-base p-1.5">
          <img src={p.logo} alt="" className="h-full w-full object-contain" style={{ filter: p.color ? undefined : 'invert(1)' }} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold">{p.label}</h3>
            <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase ${statusPill.cls}`}>
              {statusPill.text}
            </span>
            <span className="rounded border border-edge px-1.5 py-0.5 text-[10px] uppercase text-muted">{p.kind}</span>
            {breakerOpen && (
              <span className="rounded border border-bad/30 bg-bad/15 px-1.5 py-0.5 text-[10px] text-bad">
                cooling down {Math.ceil((p.breaker.open_until * 1000 - Date.now()) / 1000)}s
              </span>
            )}
          </div>
          <p className="mt-0.5 truncate font-mono text-[11px] text-muted">{p.base_url}</p>
          {p.notes && <p className="mt-1 text-[11px] text-muted">{p.notes}</p>}
        </div>
        <button
          role="switch"
          aria-checked={p.enabled}
          disabled={serverDown || toggle.isPending}
          onClick={() => toggle.mutate()}
          className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-40 ${
            p.enabled ? 'bg-brand' : 'bg-edge'
          }`}
        >
          <span
            className={`absolute top-0.5 h-5 w-5 rounded-full bg-base transition-all ${
              p.enabled ? 'left-[22px]' : 'left-0.5'
            }`}
          />
        </button>
      </div>

      {p.signup_url && (
        <a
          href={p.signup_url}
          target="_blank"
          rel="noreferrer"
          className="mt-3 inline-flex items-center gap-1 text-xs text-brand hover:underline"
        >
          Get an API key <ExternalLink className="h-3 w-3" />
        </a>
      )}

      <div className="mt-3 space-y-2">
        {p.keys.map((entry, i) => (
          <KeyRow key={i} pid={p.id} entry={entry} index={i} disabled={serverDown} />
        ))}
        {p.kind !== 'local' && <AddKeyForm pid={p.id} disabled={serverDown} />}
        {p.kind === 'local' && (
          <div className="rounded-lg border border-edge bg-base/60 px-2.5 py-2 text-[11px] text-muted">
            No key needed · health {p.health.ok === true ? 'ok' : p.health.ok === false ? p.health.error || 'unreachable' : 'unknown'}
          </div>
        )}
      </div>

      {p.models.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer text-[11px] text-muted hover:text-ink">
            {p.models.length} models available
          </summary>
          <div className="mt-1.5 max-h-40 space-y-0.5 overflow-y-auto rounded-lg border border-edge bg-base/60 p-2 font-mono text-[11px] text-muted">
            {p.models.map((m) => (
              <div key={m} className="truncate">{m}</div>
            ))}
          </div>
        </details>
      )}

      <div className="mt-3 flex gap-2">
        <button
          disabled={serverDown || test.isPending}
          onClick={() => test.mutate()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-edge px-3 py-1.5 text-xs text-ink hover:border-brand disabled:opacity-40"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${test.isPending ? 'animate-spin' : ''}`} />
          Test
        </button>
        {p.custom && (
          <button
            disabled={serverDown || del.isPending}
            onClick={() => {
              if (confirm(`Remove custom provider "${p.label}"?`)) del.mutate()
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-bad/30 px-3 py-1.5 text-xs text-bad hover:bg-bad/10 disabled:opacity-40"
          >
            <Trash2 className="h-3.5 w-3.5" /> Remove
          </button>
        )}
      </div>
    </div>
  )
}

export default function ProvidersPage({ serverDown }) {
  const config = useQuery({ queryKey: ['config'], queryFn: api.getConfig })
  const [showAdd, setShowAdd] = useState(false)

  if (config.isLoading) return <p className="text-sm text-muted breathe">Loading providers…</p>
  if (config.isError) return <p className="text-sm text-bad">{config.error.message}</p>

  const providers = Object.values(config.data.providers || {})

  return (
    <div className="space-y-4">
      <button
        disabled={serverDown}
        onClick={() => setShowAdd((s) => !s)}
        className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-brand/50 bg-brand-dim/20 py-3 text-sm font-semibold text-brand disabled:opacity-40"
      >
        <Plus className="h-4 w-4" /> Add custom provider
      </button>
      {showAdd && <AddCustomForm onDone={() => setShowAdd(false)} />}
      {providers.map((p) => (
        <ProviderCard key={p.id} p={p} serverDown={serverDown} />
      ))}
    </div>
  )
}

function AddCustomForm({ onDone }) {
  const [form, setForm] = useState({
    id: '',
    label: '',
    base_url: '',
    api_format: 'openai',
    keys: '',
    model_ids: '',
  })
  const toast = useToast()
  const qc = useQueryClient()
  const add = useMutation({
    mutationFn: () =>
      api.addCustom({
        id: form.id,
        label: form.label,
        base_url: form.base_url,
        api_format: form.api_format,
        keys: form.keys ? form.keys.split('\n').map((s) => s.trim()).filter(Boolean) : [],
        model_ids: form.model_ids ? form.model_ids.split('\n').map((s) => s.trim()).filter(Boolean) : [],
      }),
    onSuccess: () => {
      toast('Custom provider added', 'success')
      qc.invalidateQueries({ queryKey: ['config'] })
      onDone()
    },
    onError: (e) => toast(e.message, 'error'),
  })
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const input = 'w-full rounded-lg border border-edge bg-base px-3 py-2 text-sm outline-none focus:border-brand'

  return (
    <div className="space-y-3 rounded-xl border border-brand/40 bg-surface p-4">
      <div className="grid grid-cols-2 gap-3">
        <label className="space-y-1 text-xs text-muted">
          ID (unique)
          <input className={input} value={form.id} onChange={set('id')} placeholder="my_provider" />
        </label>
        <label className="space-y-1 text-xs text-muted">
          Label
          <input className={input} value={form.label} onChange={set('label')} placeholder="My Provider" />
        </label>
      </div>
      <label className="block space-y-1 text-xs text-muted">
        Base URL
        <input className={input} value={form.base_url} onChange={set('base_url')} placeholder="https://api.example.com/v1" />
      </label>
      <label className="block space-y-1 text-xs text-muted">
        API format
        <select className={input} value={form.api_format} onChange={set('api_format')}>
          <option value="openai">OpenAI-compatible (/chat/completions)</option>
          <option value="anthropic">Anthropic-compatible (/messages)</option>
        </select>
      </label>
      <label className="block space-y-1 text-xs text-muted">
        API keys (one per line, optional)
        <textarea className={`${input} font-mono`} rows={2} value={form.keys} onChange={set('keys')} />
      </label>
      <label className="block space-y-1 text-xs text-muted">
        Model IDs (one per line, optional — auto-discovered if empty)
        <textarea className={`${input} font-mono`} rows={2} value={form.model_ids} onChange={set('model_ids')} />
      </label>
      <div className="flex gap-2">
        <button
          disabled={add.isPending}
          onClick={() => add.mutate()}
          className="flex-1 rounded-lg bg-brand py-2.5 text-sm font-semibold text-black disabled:opacity-40"
        >
          {add.isPending ? 'Saving…' : 'Save provider'}
        </button>
        <button onClick={onDone} className="rounded-lg border border-edge px-4 py-2.5 text-sm text-muted">
          Cancel
        </button>
      </div>
    </div>
  )
}
