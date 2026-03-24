/**
 * SCRIPT VIEW — ProseMirror Editor Component (Consolidated v2)
 *
 * Full prose document view of a CP1 (episode/sequence/panel).
 * This is where the writer works. Auto-tagger runs behind this view.
 *
 * Features:
 * - ProseMirror with custom narrative schema (scene_block, scene_header)
 * - 5 visual annotation channels (beat dots, entity underlines, squiggles, thread bars, scene headers)
 * - Auto-tagger integration via plugin (rule-based NLP, NOT LLM)
 * - Floating toolbar on selection (Bold, Italic, Ask Actor, Generate)
 * - Staging area for LLM-generated prose (accept/edit/reject)
 * - Pending review queue for low-confidence beats
 * - Auto-save with ~30s interval
 * - Zen Mode support (strips all annotations)
 */

import React, { useEffect, useRef, useState, useCallback } from 'react';
import { EditorState } from 'prosemirror-state';
import { EditorView } from 'prosemirror-view';
import { keymap } from 'prosemirror-keymap';
import { baseKeymap } from 'prosemirror-commands';
import { history, undo, redo } from 'prosemirror-history';
import { Schema } from 'prosemirror-model';
import { scriptSchema } from './schema';
import { createTaggerPlugin, taggerPluginKey, triggerManualAnalysis } from './tagger-plugin';
import { BEAT_TYPE_COLORS, buildBeatDecorations, getBeatsInRange, type BeatDecoration } from './beat-decorations';
import FloatingToolbar from './floating-toolbar';
import StagingArea from './staging-area';
import PendingQueue from './pending-queue';
import {
  FileText, Save, Eye, EyeOff, AlertCircle, Sparkles,
} from 'lucide-react';
import {
  getPointsByScope,
  updateSource,
  type ScopePoint,
} from '../../lib/api';

// ============================================================
// TYPES
// ============================================================

interface ScriptViewProps {
  /** Source ID for loading/saving content */
  sourceId?: string;
  /** CP1 point ID to scope scenes */
  cp1PointId?: string;
  /** Beat ID to scroll to on mount */
  focusBeatId?: string;
  /** Zen mode (strips all annotations) */
  zenMode?: boolean;
  /** Callback when content changes */
  onContentChange?: (content: string) => void;
  /** Callback when beats are updated */
  onBeatsUpdated?: (beats: BeatDecoration[]) => void;
  /** Callback to open Ask Actor with highlighted text */
  onAskActor?: (selectedText: string, beatIds: string[]) => void;
}

// ============================================================
// COMPONENT
// ============================================================

export default function ScriptView({
  sourceId,
  cp1PointId,
  focusBeatId,
  zenMode = false,
  onContentChange,
  onBeatsUpdated,
  onAskActor,
}: ScriptViewProps) {
  const editorRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<EditorView | null>(null);
  const [beats, setBeats] = useState<BeatDecoration[]>([]);
  const [showBeats, setShowBeats] = useState(true);
  const [wordCount, setWordCount] = useState(0);
  const [isSaving, setIsSaving] = useState(false);
  const [lastSaved, setLastSaved] = useState<Date | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [content, setContent] = useState('');
  const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Floating toolbar state
  const [toolbarVisible, setToolbarVisible] = useState(false);
  const [selectionRect, setSelectionRect] = useState<DOMRect | null>(null);
  const [selectedText, setSelectedText] = useState('');
  const [selectedBeatIds, setSelectedBeatIds] = useState<string[]>([]);

  // Staging area state
  const [stagedText, setStagedText] = useState<string | null>(null);
  const [stagedGenerationId, setStagedGenerationId] = useState('');
  const [isGenerating, setIsGenerating] = useState(false);

  // Pending queue
  const pendingBeats = beats.filter(b => b.confidence < 0.7 && b.confidence > 0.3);

  // Load content from source
  useEffect(() => {
    if (!sourceId || !cp1PointId) {
      setIsLoading(false);
      return;
    }

    setIsLoading(true);
    getPointsByScope(sourceId, 'grain', undefined, cp1PointId)
      .then((points: ScopePoint[]) => {
        // Concatenate all scene prose into a single document
        const prose = points
          .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
          .map(p => p.prose || p.summary || '')
          .filter(Boolean)
          .join('\n\n');
        setContent(prose);
      })
      .catch(err => {
        console.error('[ScriptView] Failed to load content:', err);
        setContent('');
      })
      .finally(() => setIsLoading(false));
  }, [sourceId, cp1PointId]);

  // Auto-save callback
  const saveContent = useCallback(async () => {
    const view = viewRef.current;
    if (!view || !isDirty || !sourceId) return;

    setIsSaving(true);
    const text = view.state.doc.textContent;

    try {
      await updateSource(sourceId, text);
      setLastSaved(new Date());
      setIsDirty(false);
    } catch (err) {
      console.error('[ScriptView] Save failed:', err);
    } finally {
      setIsSaving(false);
    }
  }, [sourceId, isDirty]);

  // Initialize ProseMirror editor
  useEffect(() => {
    if (!editorRef.current || isLoading) return;

    const doc = createDocFromText(content, scriptSchema);

    // Create tagger plugin (only if we have context)
    const plugins = [
      history(),
      keymap({
        'Mod-z': undo,
        'Mod-y': redo,
        'Mod-Shift-z': redo,
        'Mod-s': () => {
          saveContent();
          if (viewRef.current) triggerManualAnalysis(viewRef.current);
          return true;
        },
      }),
      keymap(baseKeymap),
    ];

    if (sourceId && cp1PointId) {
      plugins.push(createTaggerPlugin({
        apiUrl: '/api/tagger/analyze',
        projectId: '', // Tagger resolves from sourceId
        sceneId: cp1PointId,
        onBeatsUpdated: (newBeats) => {
          setBeats(newBeats);
          onBeatsUpdated?.(newBeats);
        },
        onSceneBoundary: (position, reason) => {
          console.log(`[ScriptView] Scene boundary at ${position}: ${reason}`);
        },
      }));
    }

    const state = EditorState.create({ doc, plugins });

    const view = new EditorView(editorRef.current, {
      state,
      dispatchTransaction(tr) {
        const newState = view.state.apply(tr);
        view.updateState(newState);

        if (tr.docChanged) {
          setIsDirty(true);
          const text = newState.doc.textContent;
          setWordCount(countWords(text));
          onContentChange?.(text);

          if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
          saveTimerRef.current = setTimeout(saveContent, 30000);
        }

        // Track selection for floating toolbar
        const { from, to } = newState.selection;
        if (from !== to) {
          const domSel = window.getSelection();
          if (domSel && domSel.rangeCount > 0) {
            const range = domSel.getRangeAt(0);
            setSelectionRect(range.getBoundingClientRect());
            setSelectedText(newState.doc.textBetween(from, to));
            setSelectedBeatIds(getBeatsInRange(beats, from, to).map(b => b.beatId));
            setToolbarVisible(true);
          }
        } else {
          setToolbarVisible(false);
        }
      },
      attributes: {
        class: 'script-view-editor',
        spellcheck: 'true',
      },
    });

    viewRef.current = view;
    setWordCount(countWords(content));

    return () => {
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
      view.destroy();
      viewRef.current = null;
    };
  }, [content, isLoading]);

  // Handle staging area actions
  const handleAcceptStaged = useCallback((text: string) => {
    setStagedText(null);
    // TODO: Insert accepted prose at cursor position via ProseMirror transaction
  }, []);

  const handleRejectStaged = useCallback(() => {
    setStagedText(null);
    setIsGenerating(false);
  }, []);

  const handleRegenerate = useCallback(() => {
    // TODO: Trigger new prose generation
  }, []);

  // Zen mode hides beat annotations
  const effectiveShowBeats = showBeats && !zenMode;

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-full gap-3">
        <Sparkles className="w-5 h-5 text-green-400 animate-pulse" />
        <span className="text-sm text-gray-500">Loading script…</span>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full bg-[#0a0a0a]">
      {/* Toolbar */}
      {!zenMode && (
        <div className="flex items-center justify-between px-4 py-2 border-b border-[#1a1a1a] bg-[#0f0f0f] shrink-0">
          <div className="flex items-center gap-3">
            <FileText className="w-4 h-4 text-gray-500" />
            <span className="text-sm text-gray-300 font-medium">Script View</span>

            <button
              onClick={() => setShowBeats(!showBeats)}
              className={`flex items-center gap-1.5 px-2 py-1 rounded text-xs transition-colors ${
                effectiveShowBeats
                  ? 'bg-green-500/10 text-green-400 hover:bg-green-500/20'
                  : 'text-gray-500 hover:text-gray-400'
              }`}
            >
              {effectiveShowBeats ? <Eye className="w-3 h-3" /> : <EyeOff className="w-3 h-3" />}
              {effectiveShowBeats ? 'Beats On' : 'Beats Off'}
            </button>

            {effectiveShowBeats && (
              <div className="flex items-center gap-2 ml-2">
                {Object.entries(BEAT_TYPE_COLORS).map(([type, colors]) => (
                  <span
                    key={type}
                    className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded"
                    style={{
                      backgroundColor: colors.bg,
                      color: colors.text,
                      border: `1px solid ${colors.border}`,
                    }}
                  >
                    {type}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center gap-3">
            <span className="text-xs text-gray-500">{wordCount.toLocaleString()} words</span>
            <span className="text-xs text-gray-500">{beats.filter(b => b.confidence >= 0.7).length} beats</span>

            {pendingBeats.length > 0 && (
              <span className="text-xs text-amber-400 flex items-center gap-1">
                <AlertCircle className="w-3 h-3" />
                {pendingBeats.length} pending
              </span>
            )}

            <div className="flex items-center gap-1.5">
              {isSaving ? (
                <span className="text-xs text-amber-400 animate-pulse">Saving…</span>
              ) : isDirty ? (
                <span className="text-xs text-gray-500">Unsaved</span>
              ) : lastSaved ? (
                <span className="text-xs text-green-500/70">
                  Saved {formatTimeAgo(lastSaved)}
                </span>
              ) : null}

              <button
                onClick={saveContent}
                disabled={!isDirty || isSaving}
                className="p-1 rounded hover:bg-[#1a1a1a] disabled:opacity-30 transition-colors"
              >
                <Save className="w-3.5 h-3.5 text-gray-400" />
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Editor — Manuscript-feel prose column */}
      <div className="flex-1 overflow-auto">
        <div className="max-w-[720px] mx-auto py-8 px-8 md:px-12">
          <div
            ref={editorRef}
            className={`script-editor-container max-w-none
              focus-within:outline-none
              [&_.ProseMirror]:outline-none
              [&_.ProseMirror]:min-h-[60vh]
              [&_.ProseMirror]:text-[18px]
              [&_.ProseMirror]:leading-[1.75]
              [&_.ProseMirror]:text-gray-200
              [&_.ProseMirror_p]:mb-5
              [&_.ProseMirror_p]:text-[18px]
              [&_.ProseMirror_p]:leading-[1.75]
              [&_.scene-header]:text-[15px]
              [&_.scene-header]:font-[small-caps]
              [&_.scene-header]:tracking-wide
              [&_.scene-header]:text-gray-500
              [&_.scene-header]:border-t
              [&_.scene-header]:border-[#1e1e1e]
              [&_.scene-header]:pt-4
              [&_.scene-header]:mt-6
              [&_.scene-header]:mb-4
              [&_.scene-block]:mb-10
              [&_.staging]:bg-emerald-500/8
              [&_.staging]:pl-3
              [&_.staging]:border-l-2
              [&_.staging]:border-emerald-500/20
              ${!effectiveShowBeats ? '[&_.beat-highlight]:bg-transparent' : ''}
            `}
          />

          {/* Staging Area (below editor) */}
          {stagedText && (
            <StagingArea
              generatedText={stagedText}
              generationId={stagedGenerationId}
              isStreaming={isGenerating}
              onAccept={handleAcceptStaged}
              onReject={handleRejectStaged}
              onRegenerate={handleRegenerate}
            />
          )}
        </div>
      </div>

      {/* Floating Toolbar */}
      <FloatingToolbar
        isVisible={toolbarVisible && !zenMode}
        referenceRect={selectionRect}
        onBold={() => {/* TODO: toggle bold mark */}}
        onItalic={() => {/* TODO: toggle italic mark */}}
        onAskActor={() => onAskActor?.(selectedText, selectedBeatIds)}
        onGenerate={() => {/* TODO: trigger prose generation */}}
      />

      {/* Pending Review Queue */}
      {!zenMode && (
        <PendingQueue
          pendingBeats={pendingBeats.map(b => ({
            id: b.beatId,
            beatId: b.beatId,
            type: b.type,
            itemName: b.itemName,
            verb: b.verb,
            objectText: b.objectText,
            confidence: b.confidence,
            rawText: '',
            suggestion: '',
          }))}
          onConfirm={(id) => {/* TODO: confirm pending beat */}}
          onReject={(id) => {/* TODO: reject pending beat */}}
          onReassign={(id, entityId) => {/* TODO: reassign entity */}}
          onNavigate={(offset) => {/* TODO: scroll to position */}}
        />
      )}
    </div>
  );
}

// ============================================================
// HELPERS
// ============================================================

function createDocFromText(text: string, schema: Schema) {
  if (!text.trim()) {
    return schema.node('doc', null, [schema.node('paragraph')]);
  }

  const paragraphs = text.split(/\n\s*\n/).filter(p => p.trim());
  const nodes = paragraphs.map(p =>
    schema.node('paragraph', null, p.trim() ? [schema.text(p.trim())] : [])
  );

  return schema.node('doc', null, nodes);
}

function countWords(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

function formatTimeAgo(date: Date): string {
  const seconds = Math.floor((Date.now() - date.getTime()) / 1000);
  if (seconds < 5) return 'just now';
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  return `${Math.floor(minutes / 60)}h ago`;
}
