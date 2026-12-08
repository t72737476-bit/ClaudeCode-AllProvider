import React, { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Trash2, TriangleAlert } from 'lucide-react'
import { api } from './api.js'
import { useToast } from './Toast.jsx'

function useConfigMutation() {
  const toast = useToast()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (patch) => {
      const current = qc.getQueryData(['config'])
      return api.putConfig({ ...patch, expected_config_version: current?.config_version })
    },
    onSuccess: (res) => {
      toast('Saved', 'success')
      qc.setQueryData(['config'], res)
    },
    onError: (e) => {
      if (e.status === 409) toast('Config changed elsewhere — reloading latest', 'error')
      else toast(e.message, 'error')
      qc.invalidateQueries({ queryKey: ['config'] })
    },
  })
}

function TierRow({ label, value, options, onChange, disabled }) {
  return (
    <label className="block space-y-1 text-xs text-muted">
      {label}
      <select
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg border border-edge bg-base px-3 py-2 font-mono text-xs outline-none focus:border-brand disabled:opacity-40"
      >
        <option value="">— default model —</option>
        {options.map((m) => (
          <option key={m} value={m}>{m}</option>
        ))}
      </select>
    </label>
  )
}

export default function RoutingPage({ serverDown }) {
  const config = useQuery({ queryKey: ['config'], queryFn: api.getConfig })
  const save = useConfigMutation()
  const toast = useToast()
  const [fallbacks, setFallbacks] = useState(null)

  useEffect(() => {
    if (config.data && fallbacks === null) setFallbacks(config.data.fallbacks || [])
  }, [config.data, fallbacks])

  if (config.isLoading) return <p className="text-sm text-muted breathe">Loading…</p>
  if (config.isError) return <p className="text-sm text-bad">{config.error.message}</p>

  const cfg = config.data
  const allModels = []
  for (const [pid, p] of Object.entries(cfg.providers || {})) {
    if (!p.enabled) continue
    for (const m of p.models || []) allModels.push(`${pid}/${m}`)
  }
  if (fallbacks === null) return null

  const commitFallbacks = (next) => {
    setFallbacks(next)
    save.mutate({ fallbacks: next })
  }
  const move = (i, dir) => {
    const next = [...fallbacks]
    const j = i + dir
    if (j < 0 || j >= next.length) return
    ;[next[i], next[j]] = [next[j], next[i]]
    commitFallbacks(next)
  }

  const chainPreview = [cfg.model_default, ...fallbacks].filter(Boolean)
  const notReady = new Map(
    Object.values(cfg.providers)
      .filter((p) => !p.ready)
      .map((p) => [p.id, p.ready_reason]),
  )

  return (
    <div className="space-y-6">
      <section className="space-y-3 rounded-xl border border-edge bg-surface p-4">
        <h2 className="text-sm font-semibold">Default model</h2>
        <select
          value={cfg.model_default}
          disabled={serverDown || save.isPending}
          onChange={(e) => save.mutate({ model_default: e.target.value })}
          className="w-full rounded-lg border border-edge bg-base px-3 py-2.5 font-mono text-xs outline-none focus:border-brand disabled:opacity-40"
        >
          <option value="">— pick a model —</option>
          {allModels.map((m) => (
            <option key={m} value={m}>{m}</option>
          ))}
        </select>
        {allModels.length === 0 && (
          <p className="flex items-center gap-1.5 text-[11px] text-warn">
            <TriangleAlert className="h-3.5 w-3.5" /> No models yet — add an API key in Providers first.
          </p>
        )}
      </section>

      <section className="space-y-3 rounded-xl border border-edge bg-surface p-4">
        <h2 className="text-sm font-semibold">Tier routing</h2>
        <p className="text-[11px] text-muted">
          Maps Claude Code's model tiers to your models. Empty tiers fall back to the default model.
        </p>
        {['fable', 'opus', 'sonnet', 'haiku'].map((tier) => (
          <TierRow
            key={tier}
            label={tier.toUpperCase()}
            value={cfg.tiers?.[tier] || ''}
            options={allModels}
            disabled={serverDown || save.isPending}
            onChange={(v) => save.mutate({ tiers: { ...cfg.tiers, [tier]: v } })}
          />
        ))}
      </section>

      <section className="space-y-3 rounded-xl border border-edge bg-surface p-4">
        <h2 className="text-sm font-semibold">Fallback chain</h2>
        <p className="text-[11px] text-muted">
          Tried in order when the active provider fails (rate limit, outage, invalid key).
        </p>
        <div className="space-y-2">
          {chainPreview.length === 0 && (
            <p className="rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn">
              Chain is empty — set a default model.
            </p>
          )}
          {chainPreview.map((model, i) => {
            const pid = model.split('/')[0]
            const reason = notReady.get(pid)
            const isDefault = i === 0
            return (
              <div
                key={`${model}-${i}`}
                className="flex items-center gap-2 rounded-lg border border-edge bg-base/60 px-3 py-2"
              >
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-brand-dim text-[10px] font-bold text-brand">
                  {i + 1}
                </span>
                <span className="flex-1 truncate font-mono text-xs">{model}</span>
                {isDefault && <span className="rounded border border-brand/30 px-1.5 py-0.5 text-[10px] text-brand">default</span>}
                {reason && (
                  <span className="rounded border border-warn/30 bg-warn/10 px-1.5 py-0.5 text-[10px] text-warn">
                    will skip: {reason}
                  </span>
                )}
                {!isDefault && (
                  <>
                    <button disabled={serverDown || save.isPending} onClick={() => move(i, -1)} className="rounded p-1 text-muted hover:text-ink disabled:opacity-30" aria-label="Move up">
                      <ArrowUp className="h-3.5 w-3.5" />
                    </button>
                    <button disabled={serverDown || save.isPending} onClick={() => move(i, 1)} className="rounded p-1 text-muted hover:text-ink disabled:opacity-30" aria-label="Move down">
                      <ArrowDown className="h-3.5 w-3.5" />
                    </button>
                    <button
                      disabled={serverDown || save.isPending}
                      onClick={() => commitFallbacks(fallbacks.filter((_, j) => j !== i - 1))}
                      className="rounded p-1 text-muted hover:text-bad disabled:opacity-30"
                      aria-label="Remove"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </>
                )}
              </div>
            )
          })}
        </div>
        <select
          value=""
          disabled={serverDown || save.isPending || allModels.length === 0}
          onChange={(e) => {
            if (!e.target.value) return
            commitFallbacks([...fallbacks, e.target.value])
          }}
          className="w-full rounded-lg border border-dashed border-edge bg-base px-3 py-2 text-xs text-muted outline-none focus:border-brand disabled:opacity-40"
        >
          <option value="">+ add model to fallback chain…</option>
          {allModels
            .filter((m) => !chainPreview.includes(m))
            .map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
        </select>
      </section>
    </div>
  )
}
