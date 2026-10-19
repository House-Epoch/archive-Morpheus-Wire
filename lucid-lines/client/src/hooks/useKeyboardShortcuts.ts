import { useEffect } from 'react'

export interface KeyboardShortcut {
  key: string
  meta?: boolean
  ctrl?: boolean
  shift?: boolean
  action: () => void
  description?: string
}

/**
 * Register global keyboard shortcuts.
 * meta = Cmd on Mac, Ctrl on Windows/Linux.
 * Call this once at the top-level component (e.g. Workspace).
 */
export function useKeyboardShortcuts(shortcuts: KeyboardShortcut[]) {
  useEffect(() => {
    function handler(e: KeyboardEvent) {
      // Don't fire when typing in inputs/textareas (unless explicitly allowed)
      const tag = (e.target as HTMLElement)?.tagName
      const isTyping = tag === 'INPUT' || tag === 'TEXTAREA' || (e.target as HTMLElement)?.isContentEditable

      for (const shortcut of shortcuts) {
        const metaMatch = shortcut.meta ? (e.metaKey || e.ctrlKey) : true
        const ctrlMatch = shortcut.ctrl ? e.ctrlKey : true
        const shiftMatch = shortcut.shift ? e.shiftKey : !e.shiftKey
        // Default: skip if typing, unless it's Escape
        const skipIfTyping = shortcut.key !== 'Escape' && shortcut.key !== 'esc'

        if (
          e.key === shortcut.key ||
          e.key.toLowerCase() === shortcut.key.toLowerCase() ||
          e.code === shortcut.key
        ) {
          if (!metaMatch || !ctrlMatch || !shiftMatch) continue
          if (isTyping && skipIfTyping) continue
          e.preventDefault()
          shortcut.action()
          return
        }
      }
    }

    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [shortcuts])
}
