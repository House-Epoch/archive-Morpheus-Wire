/**
 * useKeyboardShortcuts — Centralized keyboard shortcut handler
 *
 * Implements all shortcuts from master spec Section 25.
 * Automatically maps Cmd (Mac) to Ctrl (Windows/Linux).
 * Suppresses shortcuts when focus is inside input, textarea, or
 * contentEditable elements (unless the shortcut explicitly opts in).
 */

import { useState, useEffect, useCallback, useRef } from 'react'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

/** Which center-pane view is currently active. */
export type ActiveView =
  | 'script'
  | 'chronograph'
  | 'pointSummary'
  | 'entityProfile'
  | 'board'

/** Callbacks the consumer can supply. Every key is optional. */
export interface KeyboardShortcutHandlers {
  // ── Global (all views) ──────────────────────────────────────────────
  /** Cmd+1 … Cmd+5  —  switch center pane */
  onSwitchView?: (view: ActiveView) => void
  /** Cmd+S  —  explicit save */
  onSave?: () => void
  /** Cmd+\  —  toggle left pane */
  onToggleLeftPane?: () => void
  /** Cmd+Shift+\  —  toggle right pane */
  onToggleRightPane?: () => void
  /** Cmd+Shift+Z  —  toggle zen mode (Script View only) */
  onToggleZenMode?: () => void
  /** Cmd+K  —  quick entity search palette */
  onQuickSearch?: () => void

  // ── Script View ─────────────────────────────────────────────────────
  /** Enter in staging area  —  accept generated prose */
  onAcceptStagedProse?: () => void
  /** Esc in staging area  —  reject generated prose */
  onRejectStagedProse?: () => void
  /** Cmd+Shift+A  —  open Ask Actor sidebar */
  onOpenAskActor?: () => void
  /** Cmd+Shift+R  —  open Pending Review sweep panel */
  onOpenPendingReview?: () => void

  // ── Ask Actor Margin Card ───────────────────────────────────────────
  /** Enter  —  insert reaction to draft */
  onInsertReaction?: () => void
  /** Tab  —  move to Morpheus sidebar */
  onMoveToMorpheus?: () => void
  /** Esc  —  dismiss card */
  onDismissCard?: () => void

  // ── Chronograph ─────────────────────────────────────────────────────
  /** +/−  or scroll wheel handled externally — semantic zoom */
  onChronoZoomIn?: () => void
  onChronoZoomOut?: () => void
  /** Arrow keys  —  navigate cells/cards */
  onChronoNavigate?: (direction: 'up' | 'down' | 'left' | 'right') => void
  /** E  —  execute outline block (Lite) */
  onChronoExecuteLite?: () => void
  /** Shift+E  —  execute with Heavy LLM */
  onChronoExecuteHeavy?: () => void
  /** W  —  write manually */
  onChronoWriteManually?: () => void
  /** S  —  solo/unsolo thread lane */
  onChronoSoloLane?: () => void
  /** N  —  new outline block in empty cell */
  onChronoNewBlock?: () => void

  // ── Board View ──────────────────────────────────────────────────────
  /** Space  —  play/pause timeline */
  onBoardPlayPause?: () => void
  /** G  —  generate */
  onBoardGenerate?: () => void
  /** Left/Right arrow  —  scrub timeline */
  onBoardScrub?: (direction: 'left' | 'right') => void
}

export interface UseKeyboardShortcutsOptions {
  /** Current center-pane view so we know which shortcuts are active. */
  activeView: ActiveView
  /** All shortcut callbacks. */
  handlers: KeyboardShortcutHandlers
  /**
   * Whether the staging area is focused (Script View).
   * When true, bare Enter/Esc route to accept/reject prose.
   */
  isStagingFocused?: boolean
  /**
   * Whether an Ask Actor margin card is open.
   * When true, bare Enter/Tab/Esc route to margin-card actions.
   */
  isAskActorCardOpen?: boolean
  /** Master enable/disable flag (e.g. disable while a modal is open). */
  enabled?: boolean
}

export interface UseKeyboardShortcutsReturn {
  /** Whether Zen Mode is currently active. */
  zenMode: boolean
  /** Programmatically set zen mode (e.g. from a toolbar button). */
  setZenMode: (value: boolean) => void
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const isMac =
  typeof navigator !== 'undefined' && /Mac|iPod|iPhone|iPad/.test(navigator.platform)

/** True when the modifier key (Cmd on Mac, Ctrl otherwise) is held. */
function hasModifier(e: KeyboardEvent): boolean {
  return isMac ? e.metaKey : e.ctrlKey
}

/** True when the *other* modifier is NOT also held (avoid Ctrl+Cmd combos). */
function onlyModifier(e: KeyboardEvent): boolean {
  return hasModifier(e) && !(isMac ? e.ctrlKey : e.metaKey)
}

/** Returns true if the event target is an editable element. */
function isEditableTarget(e: KeyboardEvent): boolean {
  const target = e.target as HTMLElement | null
  if (!target) return false
  const tag = target.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true
  if (target.isContentEditable) return true
  // Check ancestors (e.g. ProseMirror wraps contenteditable in a div)
  if (target.closest('[contenteditable="true"]')) return true
  return false
}

// View index mapping for Cmd+1…5
const VIEW_BY_INDEX: Record<string, ActiveView> = {
  '1': 'script',
  '2': 'chronograph',
  '3': 'pointSummary',
  '4': 'entityProfile',
  '5': 'board',
}

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

export function useKeyboardShortcuts(
  options: UseKeyboardShortcutsOptions,
): UseKeyboardShortcutsReturn {
  const {
    activeView,
    handlers,
    isStagingFocused = false,
    isAskActorCardOpen = false,
    enabled = true,
  } = options

  const [zenMode, setZenMode] = useState(false)

  // Keep a ref so the event handler always sees the latest values without
  // needing to re-register the listener on every render.
  const stateRef = useRef({
    activeView,
    handlers,
    isStagingFocused,
    isAskActorCardOpen,
    enabled,
    zenMode,
  })
  stateRef.current = {
    activeView,
    handlers,
    isStagingFocused,
    isAskActorCardOpen,
    enabled,
    zenMode,
  }

  // Stable setter that also updates the ref
  const setZenModeStable = useCallback((value: boolean) => {
    setZenMode(value)
    stateRef.current.zenMode = value
  }, [])

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      const {
        activeView: view,
        handlers: h,
        isStagingFocused: staging,
        isAskActorCardOpen: actorCard,
        enabled: on,
        zenMode: zen,
      } = stateRef.current

      if (!on) return

      const mod = hasModifier(e)
      const modOnly = onlyModifier(e)
      const shift = e.shiftKey
      const editable = isEditableTarget(e)

      // ────────────────────────────────────────────────────────────────
      // GLOBAL shortcuts (fire regardless of editable state)
      // ────────────────────────────────────────────────────────────────

      // Cmd+1 … Cmd+5  —  switch center pane view
      if (modOnly && !shift && !e.altKey && VIEW_BY_INDEX[e.key]) {
        e.preventDefault()
        h.onSwitchView?.(VIEW_BY_INDEX[e.key])
        return
      }

      // Cmd+S  —  explicit save
      if (modOnly && !shift && !e.altKey && e.key.toLowerCase() === 's') {
        // Only intercept Cmd+S at the global level (not bare 's' in chrono)
        e.preventDefault()
        h.onSave?.()
        return
      }

      // Cmd+\  —  toggle left pane
      if (modOnly && !shift && !e.altKey && e.key === '\\') {
        e.preventDefault()
        h.onToggleLeftPane?.()
        return
      }

      // Cmd+Shift+\  —  toggle right pane
      if (modOnly && shift && !e.altKey && e.key === '\\') {
        e.preventDefault()
        h.onToggleRightPane?.()
        return
      }

      // Cmd+Shift+Z  —  toggle zen mode (only in Script View)
      if (modOnly && shift && !e.altKey && e.key.toLowerCase() === 'z' && view === 'script') {
        e.preventDefault()
        const next = !zen
        setZenMode(next)
        stateRef.current.zenMode = next
        h.onToggleZenMode?.()
        return
      }

      // Cmd+K  —  quick entity search palette
      if (modOnly && !shift && !e.altKey && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        h.onQuickSearch?.()
        return
      }

      // Cmd+Shift+A  —  Ask Actor sidebar (Script View)
      if (modOnly && shift && !e.altKey && e.key.toLowerCase() === 'a' && view === 'script') {
        e.preventDefault()
        h.onOpenAskActor?.()
        return
      }

      // Cmd+Shift+R  —  Pending Review sweep panel (Script View)
      if (modOnly && shift && !e.altKey && e.key.toLowerCase() === 'r' && view === 'script') {
        e.preventDefault()
        h.onOpenPendingReview?.()
        return
      }

      // ────────────────────────────────────────────────────────────────
      // Below this point: skip when the user is typing in an editable
      // ────────────────────────────────────────────────────────────────
      if (editable && !staging && !actorCard) return

      // ── Ask Actor Margin Card shortcuts ─────────────────────────────
      if (actorCard) {
        if (e.key === 'Enter') {
          e.preventDefault()
          h.onInsertReaction?.()
          return
        }
        if (e.key === 'Tab') {
          e.preventDefault()
          h.onMoveToMorpheus?.()
          return
        }
        if (e.key === 'Escape') {
          e.preventDefault()
          h.onDismissCard?.()
          return
        }
      }

      // ── Script View staging area shortcuts ──────────────────────────
      if (view === 'script' && staging) {
        if (e.key === 'Enter' && !mod) {
          e.preventDefault()
          h.onAcceptStagedProse?.()
          return
        }
        if (e.key === 'Escape') {
          e.preventDefault()
          h.onRejectStagedProse?.()
          return
        }
      }

      // Skip remaining bare-key shortcuts if in an editable
      if (editable) return

      // ── Chronograph shortcuts ───────────────────────────────────────
      if (view === 'chronograph') {
        // +/−  semantic zoom
        if ((e.key === '=' || e.key === '+') && !mod) {
          e.preventDefault()
          h.onChronoZoomIn?.()
          return
        }
        if (e.key === '-' && !mod) {
          e.preventDefault()
          h.onChronoZoomOut?.()
          return
        }

        // Arrow keys  —  navigate cells/cards
        if (e.key === 'ArrowUp') {
          e.preventDefault()
          h.onChronoNavigate?.('up')
          return
        }
        if (e.key === 'ArrowDown') {
          e.preventDefault()
          h.onChronoNavigate?.('down')
          return
        }
        if (e.key === 'ArrowLeft') {
          e.preventDefault()
          h.onChronoNavigate?.('left')
          return
        }
        if (e.key === 'ArrowRight') {
          e.preventDefault()
          h.onChronoNavigate?.('right')
          return
        }

        // E  —  execute outline block (Lite)
        if (e.key.toLowerCase() === 'e' && !mod && !shift) {
          e.preventDefault()
          h.onChronoExecuteLite?.()
          return
        }
        // Shift+E  —  execute with Heavy LLM
        if (e.key.toLowerCase() === 'e' && !mod && shift) {
          e.preventDefault()
          h.onChronoExecuteHeavy?.()
          return
        }

        // W  —  write manually
        if (e.key.toLowerCase() === 'w' && !mod && !shift) {
          e.preventDefault()
          h.onChronoWriteManually?.()
          return
        }

        // S  —  solo/unsolo thread lane
        // (bare S without modifier — Cmd+S is handled above)
        if (e.key.toLowerCase() === 's' && !mod && !shift) {
          e.preventDefault()
          h.onChronoSoloLane?.()
          return
        }

        // N  —  new outline block in empty cell
        if (e.key.toLowerCase() === 'n' && !mod && !shift) {
          e.preventDefault()
          h.onChronoNewBlock?.()
          return
        }
      }

      // ── Board View shortcuts ────────────────────────────────────────
      if (view === 'board') {
        // Space  —  play/pause timeline
        if (e.key === ' ' && !mod) {
          e.preventDefault()
          h.onBoardPlayPause?.()
          return
        }

        // G  —  generate
        if (e.key.toLowerCase() === 'g' && !mod && !shift) {
          e.preventDefault()
          h.onBoardGenerate?.()
          return
        }

        // Left/Right  —  scrub timeline
        if (e.key === 'ArrowLeft' && !mod) {
          e.preventDefault()
          h.onBoardScrub?.('left')
          return
        }
        if (e.key === 'ArrowRight' && !mod) {
          e.preventDefault()
          h.onBoardScrub?.('right')
          return
        }
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, []) // stable — everything read from stateRef

  return { zenMode, setZenMode: setZenModeStable }
}
