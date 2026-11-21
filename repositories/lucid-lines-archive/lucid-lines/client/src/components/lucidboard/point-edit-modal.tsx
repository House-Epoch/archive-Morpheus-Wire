import { useState, useEffect, useRef, useCallback } from 'react';
import { X, Loader2, Check, AlertCircle, MapPin, Users, Zap } from 'lucide-react';
import { getPointDetail, updatePoint } from '../../lib/api';
import type { TimelineCard } from '../../lib/lucidboard-types';
import MorpheusModal from '../MorpheusModal';

interface PointEditModalProps {
  card: TimelineCard;
  sourceId: string;
  onClose: () => void;
  onSaved?: (pointId: string, patch: { title?: string; prose?: string }) => void;
}

type SaveState = 'idle' | 'saving' | 'saved' | 'error';

export function PointEditModal({ card, sourceId, onClose, onSaved }: PointEditModalProps) {
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [originalTitle, setOriginalTitle] = useState('');
  const [originalBody, setOriginalBody] = useState('');
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [saveState, setSaveState] = useState<SaveState>('idle');
  const [saveError, setSaveError] = useState<string | null>(null);
  const [showMorpheus, setShowMorpheus] = useState(false);
  const [warnUnsaved, setWarnUnsaved] = useState(false);

  const bodyRef = useRef<HTMLTextAreaElement>(null);
  const overlayRef = useRef<HTMLDivElement>(null);

  const titleDirty = title !== originalTitle;
  const bodyDirty = body !== originalBody;
  const isDirty = titleDirty || bodyDirty;

  // Fetch point data on mount
  useEffect(() => {
    setLoadState('loading');
    getPointDetail(card.pointId)
      .then((point) => {
        const fetchedTitle = point.title ?? card.label ?? '';
        const fetchedBody = point.prose ?? card.beat ?? '';
        setTitle(fetchedTitle);
        setOriginalTitle(fetchedTitle);
        setBody(fetchedBody);
        setOriginalBody(fetchedBody);
        setLoadState('ready');
      })
      .catch(() => {
        // Fall back to card data if fetch fails
        const fallbackTitle = card.label ?? '';
        const fallbackBody = card.beat ?? '';
        setTitle(fallbackTitle);
        setOriginalTitle(fallbackTitle);
        setBody(fallbackBody);
        setOriginalBody(fallbackBody);
        setLoadState('ready');
      });
  }, [card.pointId, card.label, card.beat]);

  // Auto-focus body textarea when ready
  useEffect(() => {
    if (loadState === 'ready') {
      setTimeout(() => bodyRef.current?.focus(), 50);
    }
  }, [loadState]);

  const handleClose = useCallback(() => {
    if (isDirty && saveState !== 'saved') {
      setWarnUnsaved(true);
      return;
    }
    onClose();
  }, [isDirty, saveState, onClose]);

  const handleForceClose = useCallback(() => {
    onClose();
  }, [onClose]);

  // Escape key handler
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (showMorpheus) return; // let Morpheus handle its own Escape
        handleClose();
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [handleClose, showMorpheus]);

  // Click outside overlay to close
  const handleOverlayClick = (e: React.MouseEvent) => {
    if (e.target === overlayRef.current) {
      handleClose();
    }
  };

  const handleSave = useCallback(async () => {
    if (saveState === 'saving') return;
    setSaveState('saving');
    setSaveError(null);

    const patch: { title?: string; prose?: string } = {};
    if (titleDirty) patch.title = title;
    if (bodyDirty) patch.prose = body;

    if (Object.keys(patch).length === 0) {
      setSaveState('idle');
      return;
    }

    try {
      await updatePoint(card.pointId, patch);
      setOriginalTitle(title);
      setOriginalBody(body);
      setSaveState('saved');
      onSaved?.(card.pointId, patch);
      setTimeout(() => setSaveState('idle'), 2000);
    } catch (err) {
      setSaveState('error');
      setSaveError(err instanceof Error ? err.message : 'Save failed');
    }
  }, [saveState, titleDirty, bodyDirty, title, body, card.pointId, onSaved]);

  // Cmd+Enter shortcut
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault();
        handleSave();
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [handleSave]);

  // Handle Morpheus insert
  const handleMorpheusInsert = useCallback((prose: string, summary?: string) => {
    setBody(prose);
    if (summary && !title) setTitle(summary);
    setShowMorpheus(false);
  }, [title]);

  const saveButtonLabel = () => {
    if (saveState === 'saving') return 'Saving…';
    if (saveState === 'saved') return 'Saved';
    if (saveState === 'error') return 'Retry';
    return 'Save';
  };

  return (
    <>
      {/* Overlay */}
      <div
        ref={overlayRef}
        onClick={handleOverlayClick}
        className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4"
      >
        {/* Modal panel */}
        <div className="relative w-full max-w-3xl max-h-[calc(100vh-2rem)] flex flex-col bg-[#111] border border-[#2a2a2a] rounded-xl shadow-2xl overflow-hidden">

          {/* Header */}
          <div className="shrink-0 flex items-start justify-between gap-3 px-6 py-4 border-b border-[#1e1e1e]">
            <div className="min-w-0">
              <h2 className="text-white font-semibold text-base leading-snug truncate">
                {card.label || 'Edit Point'}
              </h2>
              {card.groupLabel && (
                <p className="text-zinc-500 text-xs mt-0.5 truncate">{card.groupLabel}</p>
              )}
            </div>
            <button
              onClick={handleClose}
              className="shrink-0 p-1.5 rounded-lg text-zinc-500 hover:text-white hover:bg-white/5 transition-colors"
              title="Close (Esc)"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {/* Body — scrollable content */}
          <div className="flex-1 min-h-0 overflow-y-auto px-6 py-5 space-y-4">
            {loadState === 'loading' ? (
              <div className="flex items-center justify-center py-16">
                <Loader2 className="h-5 w-5 animate-spin text-zinc-500" />
              </div>
            ) : (
              <>
                {/* Title field */}
                <div className="space-y-1.5">
                  <label className="block text-xs font-medium text-zinc-400 uppercase tracking-wide">
                    Title
                  </label>
                  <input
                    type="text"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="Beat title…"
                    className={[
                      'w-full px-3 py-2.5 bg-[#1a1a1a] border rounded-lg text-sm text-white placeholder:text-zinc-600',
                      'focus:outline-none focus:border-zinc-500 transition-colors',
                      titleDirty ? 'border-amber-500/60 ring-1 ring-amber-500/30' : 'border-[#333]',
                    ].join(' ')}
                  />
                </div>

                {/* Body (prose) field */}
                <div className="space-y-1.5">
                  <label className="block text-xs font-medium text-zinc-400 uppercase tracking-wide">
                    Body
                  </label>
                  <textarea
                    ref={bodyRef}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    placeholder="Write the beat prose…"
                    rows={12}
                    className={[
                      'w-full px-3 py-2.5 bg-[#1a1a1a] border rounded-lg text-sm text-white placeholder:text-zinc-600',
                      'focus:outline-none focus:border-zinc-500 transition-colors resize-y leading-relaxed',
                      bodyDirty ? 'border-amber-500/60 ring-1 ring-amber-500/30' : 'border-[#333]',
                    ].join(' ')}
                  />
                  <p className="text-[11px] text-zinc-600">
                    Cmd+Enter to save quickly
                  </p>
                </div>
              </>
            )}
          </div>

          {/* Footer */}
          <div className="shrink-0 flex items-center justify-between gap-3 px-6 py-4 border-t border-[#1e1e1e] bg-[#0d0d0d]">
            {/* Left: metadata pills */}
            <div className="flex items-center gap-2 flex-wrap min-w-0">
              {card.location && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-zinc-800 border border-zinc-700 text-[11px] text-zinc-400 truncate max-w-[140px]">
                  <MapPin className="h-2.5 w-2.5 shrink-0" />
                  <span className="truncate">{card.location}</span>
                </span>
              )}
              {card.characters && card.characters.length > 0 && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-zinc-800 border border-zinc-700 text-[11px] text-zinc-400">
                  <Users className="h-2.5 w-2.5 shrink-0" />
                  <span className="truncate max-w-[120px]">
                    {card.characters.slice(0, 3).join(', ')}
                    {card.characters.length > 3 && ` +${card.characters.length - 3}`}
                  </span>
                </span>
              )}
            </div>

            {/* Right: action buttons */}
            <div className="flex items-center gap-2 shrink-0">
              {/* Error message */}
              {saveState === 'error' && saveError && (
                <span className="flex items-center gap-1 text-xs text-red-400">
                  <AlertCircle className="h-3 w-3" />
                  {saveError}
                </span>
              )}

              {/* Generate (Morpheus) button */}
              <button
                onClick={() => setShowMorpheus(true)}
                disabled={loadState !== 'ready'}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium bg-purple-600/20 border border-purple-500/30 text-purple-300 hover:bg-purple-600/30 hover:text-purple-200 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                title="Open Morpheus AI writer"
              >
                <Zap className="h-3.5 w-3.5" />
                Generate
              </button>

              {/* Save button */}
              <button
                onClick={handleSave}
                disabled={!isDirty || saveState === 'saving' || loadState !== 'ready'}
                className={[
                  'inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-sm font-medium transition-colors',
                  saveState === 'saved'
                    ? 'bg-emerald-600/30 border border-emerald-500/40 text-emerald-300'
                    : saveState === 'error'
                    ? 'bg-red-600/20 border border-red-500/30 text-red-300 hover:bg-red-600/30'
                    : 'bg-[#39FF14]/10 border border-[#39FF14]/30 text-[#39FF14] hover:bg-[#39FF14]/20 disabled:opacity-40 disabled:cursor-not-allowed',
                ].join(' ')}
                title={isDirty ? 'Save changes (Cmd+Enter)' : 'No changes to save'}
              >
                {saveState === 'saving' && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {saveState === 'saved' && <Check className="h-3.5 w-3.5" />}
                {saveButtonLabel()}
              </button>
            </div>
          </div>

          {/* Unsaved changes warning banner */}
          {warnUnsaved && (
            <div className="absolute inset-x-0 bottom-0 z-10 bg-amber-900/90 border-t border-amber-600/50 px-6 py-3 flex items-center justify-between gap-3">
              <span className="text-amber-200 text-sm">You have unsaved changes. Discard them?</span>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setWarnUnsaved(false)}
                  className="px-3 py-1 text-xs rounded-lg border border-amber-600/50 text-amber-300 hover:bg-amber-600/20 transition-colors"
                >
                  Keep editing
                </button>
                <button
                  onClick={handleForceClose}
                  className="px-3 py-1 text-xs rounded-lg bg-amber-600/30 border border-amber-500/40 text-amber-200 hover:bg-amber-600/50 transition-colors"
                >
                  Discard & close
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Morpheus Modal — rendered above PointEditModal */}
      {showMorpheus && (
        <MorpheusModal
          pointId={card.pointId}
          sourceId={sourceId}
          onInsert={handleMorpheusInsert}
          onClose={() => setShowMorpheus(false)}
        />
      )}
    </>
  );
}
