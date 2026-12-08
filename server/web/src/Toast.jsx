import React, { createContext, useCallback, useContext, useRef, useState } from 'react'
import { CheckCircle2, AlertTriangle, Info, X } from 'lucide-react'

const ToastCtx = createContext(() => {})

export function useToast() {
  return useContext(ToastCtx)
}

const STYLES = {
  success: { icon: CheckCircle2, cls: 'border-ok/40 text-ok' },
  error: { icon: AlertTriangle, cls: 'border-bad/40 text-bad' },
  info: { icon: Info, cls: 'border-brand/40 text-brand' },
}

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([])
  const idRef = useRef(0)

  const push = useCallback((message, kind = 'info') => {
    const id = ++idRef.current
    setToasts((t) => [...t, { id, message, kind }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500)
  }, [])

  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 left-1/2 z-50 flex w-[92vw] max-w-md -translate-x-1/2 flex-col gap-2">
        {toasts.map((t) => {
          const S = STYLES[t.kind] || STYLES.info
          const Icon = S.icon
          return (
            <div
              key={t.id}
              className={`toast-in flex items-start gap-2 rounded-lg border bg-surface/95 px-3 py-2.5 text-sm shadow-lg backdrop-blur ${S.cls}`}
            >
              <Icon className="mt-0.5 h-4 w-4 shrink-0" />
              <span className="flex-1 text-ink">{t.message}</span>
              <button
                className="text-muted hover:text-ink"
                onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))}
                aria-label="Dismiss"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )
        })}
      </div>
    </ToastCtx.Provider>
  )
}
