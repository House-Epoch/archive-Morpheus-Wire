import React, { createContext, useContext, useState, useCallback, type ReactNode } from 'react'

export type ToastType = 'success' | 'error' | 'info' | 'warning'

export interface Toast {
  id: string
  message: string
  type: ToastType
}

interface ToastContextValue {
  toasts: Toast[]
  addToast: (message: string, type?: ToastType) => void
  removeToast: (id: string) => void
}

const ToastContext = createContext<ToastContextValue | null>(null)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])

  const addToast = useCallback((message: string, type: ToastType = 'info') => {
    const id = Math.random().toString(36).slice(2)
    setToasts((prev) => [...prev, { id, message, type }])
    // Auto-dismiss after 4s
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 4000)
  }, [])

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  return (
    <ToastContext.Provider value={{ toasts, addToast, removeToast }}>
      {children}
      <ToastContainer toasts={toasts} onDismiss={removeToast} />
    </ToastContext.Provider>
  )
}

export function useToast() {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast must be used inside ToastProvider')
  return ctx
}

// ── Minimal inline toast renderer (no external lib needed) ──

function ToastIcon({ type }: { type: ToastType }) {
  if (type === 'success') return <span className="text-green-400">✓</span>
  if (type === 'error') return <span className="text-red-400">✕</span>
  if (type === 'warning') return <span className="text-yellow-400">⚠</span>
  return <span className="text-blue-400">ℹ</span>
}

const TOAST_STYLES: Record<ToastType, string> = {
  success: 'bg-green-950 border-green-800 text-green-100',
  error: 'bg-red-950 border-red-800 text-red-100',
  warning: 'bg-yellow-950 border-yellow-800 text-yellow-100',
  info: 'bg-blue-950 border-blue-800 text-blue-100',
}

function ToastContainer({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: string) => void }) {
  if (toasts.length === 0) return null
  return (
    <div className="fixed bottom-4 right-4 z-[9999] flex flex-col gap-2 pointer-events-none">
      {toasts.map((toast) => (
        <div
          key={toast.id}
          className={`flex items-center gap-3 px-4 py-3 rounded-lg border shadow-xl pointer-events-auto min-w-64 max-w-96 ${TOAST_STYLES[toast.type]}`}
        >
          <ToastIcon type={toast.type} />
          <span className="text-sm flex-1">{toast.message}</span>
          <button
            onClick={() => onDismiss(toast.id)}
            className="text-xs opacity-60 hover:opacity-100 ml-2 shrink-0"
          >
            ✕
          </button>
        </div>
      ))}
    </div>
  )
}
