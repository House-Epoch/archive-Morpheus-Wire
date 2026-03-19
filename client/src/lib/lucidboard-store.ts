/**
 * Lucidboard state store — ported from Project Greenlight (Zustand).
 * Adapted to Lucid Lines pattern: React Context + useReducer.
 *
 * Exposes the same API surface as Greenlight's useAppStore() for
 * lucidboard-related state, so ported components require minimal changes.
 */

import React, {
  createContext,
  useContext,
  useReducer,
  useRef,
  useCallback,
  type ReactNode,
  type RefObject,
} from 'react';
import type { TimelineCard, CardGenStatus } from './lucidboard-types';

// ── Continuity sweep types (mirrors backend) ────────────────────────────────

export interface ContinuityIssue {
  type: 'remove' | 'alter' | 'missing' | 'extra' | 'spelling';
  description: string;
  severity: 'low' | 'medium' | 'high';
  entity?: string;
  linkedFrames: string[];
}

export interface BeatContinuityReport {
  beatShotId: string;
  pointId: string;
  breadcrumb: string;
  label: string;
  imageUrl: string;
  isaacDescription: string;
  beatText: string;
  issues: ContinuityIssue[];
  score: number;
  matchRatio: number;
}

export interface ContinuitySweepResult {
  sourceId: string;
  totalFrames: number;
  analyzedFrames: number;
  issues: ContinuityIssue[];
  reports: BeatContinuityReport[];
  summary: {
    removes: number;
    alters: number;
    missing: number;
    extra: number;
    spelling: number;
    avgScore: number;
    avgMatchRatio: number;
  };
}

// ── Audio track types ─────────────────────────────────────────────────────

export interface AudioSegment {
  frameComponentId: string;
  entityId: string;
  speaker: string | null;
  content: string;
  audioUrl: string;
  /** Offset within the beat's combined audio, in ms */
  offsetMs: number;
  /** Duration of this segment, in ms */
  durationMs: number;
  /** Which beat (pointId) this segment belongs to */
  pointId: string;
}

// ── Utility ────────────────────────────────────────────────────────────────

/** Tailwind class concatenation utility. */
export function cn(...classes: (string | undefined | null | false)[]): string {
  return classes.filter(Boolean).join(' ');
}

// ── State ──────────────────────────────────────────────────────────────────

export type LoopMode = 'none' | 'clip' | 'all';
export type BoardMode = 'draft' | 'build';

export interface LucidboardState {
  lucidboardCards: TimelineCard[];
  lucidboardSelectedId: string | null;
  /** Multi-select — Ctrl+click toggle, Shift+click range, Ctrl+A select all */
  lucidboardSelectedIds: string[];
  lucidboardGenStatus: Record<string, CardGenStatus>;
  lucidboardGeneratingAll: boolean;
  isPlaying: boolean;
  playbackTimeSec: number;
  playbackSpeed: number;
  loopMode: LoopMode;
  playheadPosition: number;
  timelineZoom: number;
  /** Draft = PImage fast NL, Build = nano banana + entity refs */
  boardMode: BoardMode;
  /** When true, plain clicks on timeline clips toggle multi-select */
  multiSelectMode: boolean;
  // Scroll ref is held as a plain ref — not in reducer state
  /** Undo/redo history stacks for card state */
  _undoStack: TimelineCard[][];
  _redoStack: TimelineCard[][];
}

const initialState: LucidboardState = {
  lucidboardCards: [],
  lucidboardSelectedId: null,
  lucidboardSelectedIds: [],
  lucidboardGenStatus: {},
  lucidboardGeneratingAll: false,
  isPlaying: false,
  playbackTimeSec: 0,
  playbackSpeed: 1,
  loopMode: 'none',
  playheadPosition: 0,
  timelineZoom: 1.0,
  boardMode: (localStorage.getItem('lucidboard_boardMode') as BoardMode) || 'draft',
  multiSelectMode: false,
  _undoStack: [],
  _redoStack: [],
};

const MAX_UNDO = 50;

// ── Actions ────────────────────────────────────────────────────────────────

type Action =
  | { type: 'SET_CARDS'; cards: TimelineCard[] }
  | { type: 'UPDATE_CARD_IMAGE_URL'; cardId: string; imageUrl: string; generatedAt: string; newCardId?: string }
  | { type: 'UPDATE_CARD_PROMPT'; cardId: string; prompt: string }
  | { type: 'UPDATE_CARD_FIELD'; cardId: string; field: keyof TimelineCard; value: unknown }
  | { type: 'SET_SELECTED_ID'; id: string | null }
  | { type: 'MULTI_SELECT'; id: string; mode: 'toggle' | 'range' }
  | { type: 'SELECT_ALL' }
  | { type: 'SELECT_NEXT' }
  | { type: 'SELECT_PREV' }
  | { type: 'DELETE_CARD'; cardId: string }
  | { type: 'INSERT_CARD_AFTER'; cardId: string; newCard: TimelineCard }
  | { type: 'SET_GEN_STATUS'; cardId: string; status: CardGenStatus }
  | { type: 'CLEAR_GEN_STATUSES' }
  | { type: 'SET_GENERATING_ALL'; generating: boolean }
  | { type: 'SET_IS_PLAYING'; playing: boolean }
  | { type: 'SET_PLAYBACK_TIME'; time: number }
  | { type: 'SET_PLAYBACK_SPEED'; speed: number }
  | { type: 'CYCLE_LOOP_MODE' }
  | { type: 'SET_PLAYHEAD_POSITION'; pos: number }
  | { type: 'SET_TIMELINE_ZOOM'; zoom: number }
  | { type: 'SET_BOARD_MODE'; mode: BoardMode }
  | { type: 'SET_MULTI_SELECT_MODE'; enabled: boolean }
  | { type: 'UNDO' }
  | { type: 'REDO' };

// ── Reducer ────────────────────────────────────────────────────────────────

/** Push current cards onto undo stack, clear redo. */
function pushUndo(state: LucidboardState): Pick<LucidboardState, '_undoStack' | '_redoStack'> {
  const stack = [...state._undoStack, state.lucidboardCards];
  return {
    _undoStack: stack.length > MAX_UNDO ? stack.slice(stack.length - MAX_UNDO) : stack,
    _redoStack: [],
  };
}

function reducer(state: LucidboardState, action: Action): LucidboardState {
  switch (action.type) {
    case 'SET_CARDS':
      return { ...state, lucidboardCards: action.cards, ...pushUndo(state) };

    case 'UPDATE_CARD_IMAGE_URL': {
      const undo = pushUndo(state);
      const newCards = state.lucidboardCards.map((c) =>
        c.id === action.cardId
          ? { ...c, id: action.newCardId ?? c.id, imageUrl: action.imageUrl, generatedAt: action.generatedAt }
          : c
      );
      // If the selected card ID changed, update selection too
      const newSelectedId = state.lucidboardSelectedId === action.cardId && action.newCardId
        ? action.newCardId
        : state.lucidboardSelectedId;
      const newSelectedIds = action.newCardId
        ? state.lucidboardSelectedIds.map(id => id === action.cardId ? action.newCardId! : id)
        : state.lucidboardSelectedIds;
      return {
        ...state,
        ...undo,
        lucidboardCards: newCards,
        lucidboardSelectedId: newSelectedId,
        lucidboardSelectedIds: newSelectedIds,
      };
    }

    case 'UPDATE_CARD_PROMPT': {
      const undo = pushUndo(state);
      return {
        ...state,
        ...undo,
        lucidboardCards: state.lucidboardCards.map((c) =>
          c.id === action.cardId ? { ...c, imagePrompt: action.prompt } : c
        ),
      };
    }

    case 'UPDATE_CARD_FIELD': {
      const undo = pushUndo(state);
      return {
        ...state,
        ...undo,
        lucidboardCards: state.lucidboardCards.map((c) =>
          c.id === action.cardId ? { ...c, [action.field]: action.value } : c
        ),
      };
    }

    case 'SET_SELECTED_ID':
      return { ...state, lucidboardSelectedId: action.id, lucidboardSelectedIds: action.id ? [action.id] : [] };

    case 'MULTI_SELECT': {
      const { id, mode } = action;
      const { lucidboardCards, lucidboardSelectedIds, lucidboardSelectedId } = state;
      if (mode === 'toggle') {
        const has = lucidboardSelectedIds.includes(id);
        const next = has
          ? lucidboardSelectedIds.filter((i) => i !== id)
          : [...lucidboardSelectedIds, id];
        return { ...state, lucidboardSelectedId: id, lucidboardSelectedIds: next };
      }
      // range — select from anchor (lucidboardSelectedId) to id
      if (!lucidboardSelectedId) {
        return { ...state, lucidboardSelectedId: id, lucidboardSelectedIds: [id] };
      }
      const startIdx = lucidboardCards.findIndex((c) => c.id === lucidboardSelectedId);
      const endIdx = lucidboardCards.findIndex((c) => c.id === id);
      if (startIdx === -1 || endIdx === -1) return state;
      const lo = Math.min(startIdx, endIdx);
      const hi = Math.max(startIdx, endIdx);
      const rangeIds = lucidboardCards.slice(lo, hi + 1).map((c) => c.id);
      return { ...state, lucidboardSelectedId: id, lucidboardSelectedIds: rangeIds };
    }

    case 'SELECT_ALL':
      return {
        ...state,
        lucidboardSelectedIds: state.lucidboardCards.map((c) => c.id),
        lucidboardSelectedId: state.lucidboardCards[0]?.id ?? null,
      };

    case 'SELECT_NEXT': {
      const { lucidboardCards, lucidboardSelectedId } = state;
      if (lucidboardCards.length === 0) return state;
      const idx = lucidboardCards.findIndex((c) => c.id === lucidboardSelectedId);
      const next = idx < lucidboardCards.length - 1 ? idx + 1 : 0;
      return { ...state, lucidboardSelectedId: lucidboardCards[next].id };
    }

    case 'SELECT_PREV': {
      const { lucidboardCards, lucidboardSelectedId } = state;
      if (lucidboardCards.length === 0) return state;
      const idx = lucidboardCards.findIndex((c) => c.id === lucidboardSelectedId);
      const prev = idx > 0 ? idx - 1 : lucidboardCards.length - 1;
      return { ...state, lucidboardSelectedId: lucidboardCards[prev].id };
    }

    case 'DELETE_CARD': {
      const idx = state.lucidboardCards.findIndex((c) => c.id === action.cardId);
      if (idx === -1) return state;
      const undo = pushUndo(state);
      const cards = state.lucidboardCards.filter((c) => c.id !== action.cardId);
      const newSelected =
        cards.length === 0
          ? null
          : idx < cards.length
          ? cards[idx].id
          : cards[cards.length - 1].id;
      return { ...state, ...undo, lucidboardCards: cards, lucidboardSelectedId: newSelected };
    }

    case 'INSERT_CARD_AFTER': {
      const idx = state.lucidboardCards.findIndex((c) => c.id === action.cardId);
      if (idx === -1) return state;
      const undo = pushUndo(state);
      const cards = [...state.lucidboardCards];
      cards.splice(idx + 1, 0, action.newCard);
      return { ...state, ...undo, lucidboardCards: cards, lucidboardSelectedId: action.newCard.id };
    }

    case 'SET_GEN_STATUS':
      return {
        ...state,
        lucidboardGenStatus: { ...state.lucidboardGenStatus, [action.cardId]: action.status },
      };

    case 'CLEAR_GEN_STATUSES':
      return { ...state, lucidboardGenStatus: {} };

    case 'SET_GENERATING_ALL':
      return { ...state, lucidboardGeneratingAll: action.generating };

    case 'SET_IS_PLAYING':
      return { ...state, isPlaying: action.playing };

    case 'SET_PLAYBACK_TIME':
      return { ...state, playbackTimeSec: action.time };

    case 'SET_PLAYBACK_SPEED':
      return { ...state, playbackSpeed: action.speed };

    case 'CYCLE_LOOP_MODE': {
      const modes: LoopMode[] = ['none', 'clip', 'all'];
      const idx = modes.indexOf(state.loopMode);
      return { ...state, loopMode: modes[(idx + 1) % 3] };
    }

    case 'SET_PLAYHEAD_POSITION':
      return { ...state, playheadPosition: action.pos };

    case 'SET_TIMELINE_ZOOM':
      return { ...state, timelineZoom: Math.min(4.0, Math.max(0.25, action.zoom)) };

    case 'SET_BOARD_MODE':
      localStorage.setItem('lucidboard_boardMode', action.mode);
      return { ...state, boardMode: action.mode };

    case 'SET_MULTI_SELECT_MODE':
      return { ...state, multiSelectMode: action.enabled };

    case 'UNDO': {
      if (state._undoStack.length === 0) return state;
      const stack = [...state._undoStack];
      const prevCards = stack.pop()!;
      const validIds = new Set(prevCards.map(c => c.id));
      const reconciledIds = state.lucidboardSelectedIds.filter(id => validIds.has(id));
      const reconciledId = state.lucidboardSelectedId && validIds.has(state.lucidboardSelectedId)
        ? state.lucidboardSelectedId
        : reconciledIds[0] ?? prevCards[0]?.id ?? null;
      return {
        ...state,
        _undoStack: stack,
        _redoStack: [...state._redoStack, state.lucidboardCards],
        lucidboardCards: prevCards,
        lucidboardSelectedId: reconciledId,
        lucidboardSelectedIds: reconciledId ? (reconciledIds.length > 0 ? reconciledIds : [reconciledId]) : [],
      };
    }

    case 'REDO': {
      if (state._redoStack.length === 0) return state;
      const stack = [...state._redoStack];
      const nextCards = stack.pop()!;
      const validIds = new Set(nextCards.map(c => c.id));
      const reconciledIds = state.lucidboardSelectedIds.filter(id => validIds.has(id));
      const reconciledId = state.lucidboardSelectedId && validIds.has(state.lucidboardSelectedId)
        ? state.lucidboardSelectedId
        : reconciledIds[0] ?? nextCards[0]?.id ?? null;
      return {
        ...state,
        _redoStack: stack,
        _undoStack: [...state._undoStack, state.lucidboardCards],
        lucidboardCards: nextCards,
        lucidboardSelectedId: reconciledId,
        lucidboardSelectedIds: reconciledId ? (reconciledIds.length > 0 ? reconciledIds : [reconciledId]) : [],
      };
    }

    default:
      return state;
  }
}

// ── Context ────────────────────────────────────────────────────────────────

interface LucidboardContextValue {
  state: LucidboardState;
  dispatch: React.Dispatch<Action>;
  /** Stable ref to latest state — safe to read inside animation loops. */
  stateRef: RefObject<LucidboardState>;
  /** Stable ref to timeline scroll container. */
  timelineScrollRef: RefObject<HTMLDivElement | null>;
  /**
   * Optional cross-navigation callback — set by Workspace via
   * useLucidboard().setOnCardClick(fn). Called when user activates
   * "Go to Beat" on the selected card in the DetailPanel.
   */
  onCardClickRef: React.MutableRefObject<((card: TimelineCard) => void) | null>;
  onSelectionChangeRef: React.MutableRefObject<((selectedIds: string[]) => void) | null>;
  /** Persisted continuity sweep result — survives panel open/close. */
  continuityResultRef: React.MutableRefObject<ContinuitySweepResult | null>;
  /** Audio segments keyed by pointId — persists across card switches. */
  audioSegmentsRef: React.MutableRefObject<Record<string, AudioSegment[]>>;
}

const LucidboardContext = createContext<LucidboardContextValue | null>(null);

// ── Provider ───────────────────────────────────────────────────────────────

export function LucidboardProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const stateRef = useRef<LucidboardState>(state);
  const timelineScrollRef = useRef<HTMLDivElement | null>(null);
  const onCardClickRef = useRef<((card: TimelineCard) => void) | null>(null);
  const onSelectionChangeRef = useRef<((selectedIds: string[]) => void) | null>(null);
  const continuityResultRef = useRef<ContinuitySweepResult | null>(null);
  const audioSegmentsRef = useRef<Record<string, AudioSegment[]>>({});

  // Keep stateRef in sync — runs synchronously after every render
  stateRef.current = state;

  const value: LucidboardContextValue = { state, dispatch, stateRef, timelineScrollRef, onCardClickRef, onSelectionChangeRef, continuityResultRef, audioSegmentsRef };

  return React.createElement(LucidboardContext.Provider, { value }, children);
}

// ── Hook ───────────────────────────────────────────────────────────────────

/**
 * useLucidboard — access board state and dispatch actions.
 * Provides the same API surface as Greenlight's useAppStore() for lucidboard state.
 */
export function useLucidboard() {
  const ctx = useContext(LucidboardContext);
  if (!ctx) throw new Error('useLucidboard must be used within <LucidboardProvider>');
  const { state, dispatch, stateRef, timelineScrollRef, onCardClickRef, onSelectionChangeRef, continuityResultRef, audioSegmentsRef } = ctx;

  // ── Stable action creators ─────────────────────────────────────────────

  const setLucidboardCards = useCallback(
    (cards: TimelineCard[]) => dispatch({ type: 'SET_CARDS', cards }),
    [dispatch]
  );
  const updateCardImageUrl = useCallback(
    (cardId: string, imageUrl: string, newCardId?: string) =>
      dispatch({ type: 'UPDATE_CARD_IMAGE_URL', cardId, imageUrl, generatedAt: new Date().toISOString(), newCardId }),
    [dispatch]
  );
  const updateCardPrompt = useCallback(
    (cardId: string, prompt: string) => dispatch({ type: 'UPDATE_CARD_PROMPT', cardId, prompt }),
    [dispatch]
  );
  const updateCardField = useCallback(
    (cardId: string, field: keyof TimelineCard, value: unknown) =>
      dispatch({ type: 'UPDATE_CARD_FIELD', cardId, field, value }),
    [dispatch]
  );
  const setLucidboardSelectedId = useCallback(
    (id: string | null) => dispatch({ type: 'SET_SELECTED_ID', id }),
    [dispatch]
  );
  const multiSelect = useCallback(
    (id: string, mode: 'toggle' | 'range') => dispatch({ type: 'MULTI_SELECT', id, mode }),
    [dispatch]
  );
  const selectAll = useCallback(() => dispatch({ type: 'SELECT_ALL' }), [dispatch]);
  const selectNextCard = useCallback(() => dispatch({ type: 'SELECT_NEXT' }), [dispatch]);
  const selectPrevCard = useCallback(() => dispatch({ type: 'SELECT_PREV' }), [dispatch]);
  const deleteCardById = useCallback(
    (cardId: string) => dispatch({ type: 'DELETE_CARD', cardId }),
    [dispatch]
  );
  const insertCardAfter = useCallback(
    (cardId: string, newCard: TimelineCard) =>
      dispatch({ type: 'INSERT_CARD_AFTER', cardId, newCard }),
    [dispatch]
  );
  const setCardGenStatus = useCallback(
    (cardId: string, status: CardGenStatus) =>
      dispatch({ type: 'SET_GEN_STATUS', cardId, status }),
    [dispatch]
  );
  const clearGenStatuses = useCallback(
    () => dispatch({ type: 'CLEAR_GEN_STATUSES' }),
    [dispatch]
  );
  const setLucidboardGeneratingAll = useCallback(
    (generating: boolean) => dispatch({ type: 'SET_GENERATING_ALL', generating }),
    [dispatch]
  );
  const setIsPlaying = useCallback(
    (playing: boolean) => dispatch({ type: 'SET_IS_PLAYING', playing }),
    [dispatch]
  );
  const setPlaybackTimeSec = useCallback(
    (time: number) => dispatch({ type: 'SET_PLAYBACK_TIME', time }),
    [dispatch]
  );
  const setPlaybackSpeed = useCallback(
    (speed: number) => dispatch({ type: 'SET_PLAYBACK_SPEED', speed }),
    [dispatch]
  );
  const cycleLoopMode = useCallback(() => dispatch({ type: 'CYCLE_LOOP_MODE' }), [dispatch]);
  const setPlayheadPosition = useCallback(
    (pos: number) => dispatch({ type: 'SET_PLAYHEAD_POSITION', pos }),
    [dispatch]
  );
  const setTimelineZoom = useCallback(
    (zoom: number) => dispatch({ type: 'SET_TIMELINE_ZOOM', zoom }),
    [dispatch]
  );
  const setBoardMode = useCallback(
    (mode: BoardMode) => dispatch({ type: 'SET_BOARD_MODE', mode }),
    [dispatch]
  );
  const setMultiSelectMode = useCallback(
    (enabled: boolean) => dispatch({ type: 'SET_MULTI_SELECT_MODE', enabled }),
    [dispatch]
  );
  const undo = useCallback(() => dispatch({ type: 'UNDO' }), [dispatch]);
  const redo = useCallback(() => dispatch({ type: 'REDO' }), [dispatch]);
  const canUndo = state._undoStack.length > 0;
  const canRedo = state._redoStack.length > 0;
  const setTimelineScrollRef = useCallback(
    (ref: RefObject<HTMLDivElement | null>) => {
      // Assign the external ref's current into our internal ref
      (timelineScrollRef as React.MutableRefObject<HTMLDivElement | null>).current = ref.current;
    },
    [timelineScrollRef]
  );

  const setOnCardClick = useCallback(
    (fn: ((card: TimelineCard) => void) | null) => {
      onCardClickRef.current = fn;
    },
    [onCardClickRef]
  );

  const setOnSelectionChange = useCallback(
    (fn: ((selectedIds: string[]) => void) | null) => {
      onSelectionChangeRef.current = fn;
    },
    [onSelectionChangeRef]
  );

  const setContinuityResult = useCallback(
    (result: ContinuitySweepResult | null) => {
      continuityResultRef.current = result;
    },
    [continuityResultRef]
  );

  const getContinuityResult = useCallback(
    (): ContinuitySweepResult | null => continuityResultRef.current,
    [continuityResultRef]
  );

  const setAudioSegments = useCallback(
    (pointId: string, segments: AudioSegment[]) => {
      audioSegmentsRef.current = { ...audioSegmentsRef.current, [pointId]: segments };
    },
    [audioSegmentsRef]
  );

  const getAudioSegments = useCallback(
    (): Record<string, AudioSegment[]> => audioSegmentsRef.current,
    [audioSegmentsRef]
  );

  return {
    // State
    ...state,
    // Refs for animation loops
    stateRef,
    timelineScrollRef,
    // Actions
    setLucidboardCards,
    updateCardImageUrl,
    updateCardPrompt,
    updateCardField,
    setLucidboardSelectedId,
    multiSelect,
    selectAll,
    selectNextCard,
    selectPrevCard,
    deleteCardById,
    insertCardAfter,
    setCardGenStatus,
    clearGenStatuses,
    setLucidboardGeneratingAll,
    setIsPlaying,
    setPlaybackTimeSec,
    setPlaybackSpeed,
    cycleLoopMode,
    setPlayheadPosition,
    setTimelineZoom,
    setBoardMode,
    setMultiSelectMode,
    setTimelineScrollRef,
    setOnCardClick,
    onCardClickRef,
    setOnSelectionChange,
    onSelectionChangeRef,
    setContinuityResult,
    getContinuityResult,
    setAudioSegments,
    getAudioSegments,
    undo,
    redo,
    canUndo,
    canRedo,
    dispatch,
  };
}

// ── Beat-shot API helper ────────────────────────────────────────────────────

/**
 * Thin wrapper around the Lucid Lines API pattern for /beat-shots/* routes.
 * Mirrors the request() function in lib/api.ts.
 */
export async function beatShotRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = localStorage.getItem('token');
  const headers: Record<string, string> = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers as Record<string, string> || {}),
  };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch(`/api${path}`, { ...options, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error((body as { error?: string }).error || `Request failed: ${res.status}`);
  }
  const body = await res.json();
  return ((body as { data?: T }).data !== undefined ? (body as { data: T }).data : body) as T;
}
