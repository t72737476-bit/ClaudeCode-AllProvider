import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { api, setToken } from './api.js'
import { useToast } from './Toast.jsx'

export default function SettingsPage({ onReauth, serverDown }) {
  const config = useQuery({ queryKey: ['config'], queryFn: api.getConfig })
  const toast = useToast()
  const qc = useQueryClient()
  const [proxyToken, setProxyToken] = useState('')
  const [adminToken, setAdminToken] = useState('')

  const save = useMutation({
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

  if (config.isLoading) return <p className="text-sm text-muted breathe">Loading…</p>
  if (config.isError) return <p className="text-sm text-bad">{config.error.message}</p>
  const cfg = config.data
  const input = 'w-full rounded-lg border border-edge bg-base px-3 py-2 font-mono text-xs outline-none focus:border-brand'

  return (
    <div className="space-y-6">
      <section className="space-y-3 rounded-xl border border-edge bg-surface p-4">
        <h2 className="text-sm font-semibold">Server</h2>
        <div className="rounded-lg border border-edge bg-base/60 px-3 py-2.5 text-xs">
          <div className="flex justify-between">
            <span className="text-muted">Address</span>
            <span className="font-mono">http://{cfg.host}:{cfg.port}</span>
          </div>
          <div className="mt-1 flex justify-between">
            <span className="text-muted">Proxy auth</span>
            <span className={cfg.proxy_auth_enabled ? 'text-ok' : 'text-muted'}>
              {cfg.proxy_auth_enabled ? 'enabled' : 'disabled'}
            </span>
          </div>
          <div className="mt-1 flex justify-between">
            <span className="text-muted">Admin auth</span>
            <span className={cfg.admin_auth_enabled ? 'text-ok' : 'text-warn'}>
              {cfg.admin_auth_enabled ? 'enabled' : 'disabled (open)'}
            </span>
          </div>
        </div>
        <p className="text-[11px] text-muted">
          The proxy listens on 127.0.0.1 only. Claude Code is pointed at it automatically by the
          <code className="mx-1 text-brand">claude</code> launcher.
        </p>
      </section>

      <section className="space-y-3 rounded-xl border border-edge bg-surface p-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <ShieldCheck className="h-4 w-4 text-brand" /> Access tokens
        </h2>
        <label className="block space-y-1 text-xs text-muted">
          New proxy token (Claude Code → PocketClaude). Blank keeps current; empty string disables.
          <input
            className={input}
            type="password"
            value={proxyToken}
            onChange={(e) => setProxyToken(e.target.value)}
            placeholder="••••••"
          />
        </label>
        <label className="block space-y-1 text-xs text-muted">
          New admin token (this UI). You will need to log in again after changing it.
          <input
            className={input}
            type="password"
            value={adminToken}
            onChange={(e) => setAdminToken(e.target.value)}
            placeholder="••••••"
          />
        </label>
        <button
          disabled={serverDown || save.isPending || (!proxyToken && !adminToken)}
          onClick={() => {
            const patch = {}
            if (proxyToken) patch.proxy_auth_token = proxyToken
            if (adminToken) {
              patch.admin_token = adminToken
              setToken(adminToken)
            }
            save.mutate(patch)
            setProxyToken('')
            setAdminToken('')
          }}
          className="rounded-lg bg-brand px-4 py-2 text-xs font-semibold text-black disabled:opacity-40"
        >
          {save.isPending ? 'Saving…' : 'Update tokens'}
        </button>
      </section>

      <section className="rounded-xl border border-edge bg-surface p-4">
        <h2 className="text-sm font-semibold">Session</h2>
        <div className="mt-2 flex gap-2">
          <button
            onClick={() => {
              setToken('')
              onReauth()
            }}
            className="rounded-lg border border-edge px-4 py-2 text-xs text-muted hover:text-ink"
          >
            Log out of Admin UI
          </button>
        </div>
      </section>
    </div>
  )
}
