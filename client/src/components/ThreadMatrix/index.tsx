/**
 * THREAD MATRIX — Grid-based planning view replacing Chronograph Kanban.
 *
 * Y-axis = Thread Lanes (one row per narrative thread)
 * X-axis = Temporal Columns (episodes at default zoom)
 * Cells  = OutlineBlockCards at thread x episode intersections
 *
 * Three zoom levels:
 * - Z1 (Series / CP3):  Columns = Seasons
 * - Z2 (Season / CP2):  Columns = Episodes  (default)
 * - Z3 (Episode / CP1): Columns = Scenes
 *
 * Drag-and-drop outline blocks between cells via @dnd-kit.
 */

import React, { useState, useCallback, useRef, useEffect, useMemo } from 'react';
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
  DragOverlay,
  type DragStartEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  rectSortingStrategy,
  arrayMove,
} from '@dnd-kit/sortable';
import OutlineBlockCard, { type OutlineBlock } from './OutlineBlockCard';
import BounceLines from './BounceLines';
import {
  ZoomIn,
  ZoomOut,
  Plus,
  Layers,
  Grid3X3,
  Eye,
  EyeOff,
} from 'lucide-react';

// ============================================================
// TYPES
// ============================================================

type ZoomLevel = 1 | 2 | 3;

export interface ThreadLane {
  id: string;
  name: string;
  color: string;
  description?: string;
  threadType?: string;
  narrativeType?: string;
}

export interface TemporalColumn {
  id: string;
  title: string;
  ordinal: number;
  sceneCount?: number;
  wordCount?: number;
}

export interface ThreadMatrixProps {
  /** Narrative threads — each becomes a row */
  threads: ThreadLane[];
  /** CP1 containers (episodes at Z2) — each becomes a column */
  cp1Containers: TemporalColumn[];
  /** All outline blocks to render in the matrix */
  outlineBlocks: OutlineBlock[];
  /** Create a new outline block at thread x column intersection */
  onBlockCreate: (threadId: string, columnId: string, text: string) => void;
  /** Update an existing block */
  onBlockUpdate: (blockId: string, data: Partial<OutlineBlock>) => void;
  /** Move block to a new cell */
  onBlockMove: (blockId: string, newThreadId: string, newColumnId: string) => void;
  /** Execute an outline block (generate prose) */
  onBlockExecute: (blockId: string) => void;
  /** Solo a thread — ghost all other lanes */
  onThreadSolo: (threadId: string | null) => void;
  /** Currently soloed thread id (null = all visible) */
  activeThread: string | null;
  /** Zen mode — minimal chrome */
  zenMode?: boolean;
  /** Reorder threads callback */
  onThreadReorder?: (threadIds: string[]) => void;
  /** Labels driven by project type */
  labels?: { cp3: string; cp2: string; cp1: string };
}

const ZOOM_LABELS: Record<ZoomLevel, string> = {
  1: 'Series Overview',
  2: 'Season Detail',
  3: 'Episode Breakdown',
};

// ============================================================
// HELPER: Build a lookup map of blocks by cell key
// ============================================================

function buildCellMap(blocks: OutlineBlock[]): Map<string, OutlineBlock[]> {
  const map = new Map<string, OutlineBlock[]>();
  for (const block of blocks) {
    const key = `${block.threadId}::${block.columnId}`;
    const existing = map.get(key);
    if (existing) {
      existing.push(block);
    } else {
      map.set(key, [block]);
    }
  }
  return map;
}

// ============================================================
// COMPONENT
// ============================================================

export default function ThreadMatrix({
  threads,
  cp1Containers,
  outlineBlocks,
  onBlockCreate,
  onBlockUpdate,
  onBlockMove,
  onBlockExecute,
  onThreadSolo,
  activeThread,
  zenMode = false,
  onThreadReorder,
  labels = { cp3: 'Series', cp2: 'Season', cp1: 'Episode' },
}: ThreadMatrixProps) {
  const [zoomLevel, setZoomLevel] = useState<ZoomLevel>(2);
  const [creatingCell, setCreatingCell] = useState<string | null>(null);
  const [createText, setCreateText] = useState('');
  const [draggedBlockId, setDraggedBlockId] = useState<string | null>(null);
  const [threadOrder, setThreadOrder] = useState<string[]>(() => threads.map(t => t.id));
  const gridRef = useRef<HTMLDivElement>(null);

  // Keep thread order in sync when threads prop changes
  useEffect(() => {
    setThreadOrder(prev => {
      const currentIds = new Set(threads.map(t => t.id));
      const filtered = prev.filter(id => currentIds.has(id));
      const newIds = threads.map(t => t.id).filter(id => !filtered.includes(id));
      return [...filtered, ...newIds];
    });
  }, [threads]);

  const orderedThreads = useMemo(() => {
    const threadMap = new Map(threads.map(t => [t.id, t]));
    return threadOrder.map(id => threadMap.get(id)).filter(Boolean) as ThreadLane[];
  }, [threads, threadOrder]);

  const cellMap = useMemo(() => buildCellMap(outlineBlocks), [outlineBlocks]);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor),
  );

  // ---- Thread lane stats ---------------------------------------------------

  const threadStats = useMemo(() => {
    const stats = new Map<string, { beatCount: number; totalBlocks: number; committedBlocks: number }>();
    for (const thread of threads) {
      const threadBlocks = outlineBlocks.filter(b => b.threadId === thread.id);
      const beatCount = threadBlocks.reduce((sum, b) => sum + (b.beatCount ?? 0), 0);
      const committed = threadBlocks.filter(b => b.status === 'committed').length;
      stats.set(thread.id, {
        beatCount,
        totalBlocks: threadBlocks.length,
        committedBlocks: committed,
      });
    }
    return stats;
  }, [threads, outlineBlocks]);

  // ---- Column stats ---------------------------------------------------------

  const columnStats = useMemo(() => {
    const stats = new Map<string, { sceneCount: number; wordCount: number }>();
    for (const col of cp1Containers) {
      const colBlocks = outlineBlocks.filter(b => b.columnId === col.id);
      const wordCount = colBlocks.reduce((sum, b) => sum + (b.wordCount ?? 0), 0);
      stats.set(col.id, {
        sceneCount: col.sceneCount ?? colBlocks.length,
        wordCount: col.wordCount ?? wordCount,
      });
    }
    return stats;
  }, [cp1Containers, outlineBlocks]);

  // ---- DnD handlers ---------------------------------------------------------

  const handleDragStart = useCallback((event: DragStartEvent) => {
    setDraggedBlockId(String(event.active.id));
  }, []);

  const handleDragEnd = useCallback((event: DragEndEvent) => {
    setDraggedBlockId(null);
    const { active, over } = event;
    if (!over) return;

    const blockId = String(active.id);
    const overId = String(over.id);

    // Check if dropped on a cell target (format: "cell::threadId::columnId")
    if (overId.startsWith('cell::')) {
      const [, newThreadId, newColumnId] = overId.split('::');
      onBlockMove(blockId, newThreadId, newColumnId);
      return;
    }

    // Check if dropped on another block — place in same cell
    const targetBlock = outlineBlocks.find(b => b.id === overId);
    if (targetBlock) {
      onBlockMove(blockId, targetBlock.threadId, targetBlock.columnId);
    }
  }, [outlineBlocks, onBlockMove]);

  // ---- Inline create --------------------------------------------------------

  const startCreate = (threadId: string, columnId: string) => {
    const key = `${threadId}::${columnId}`;
    setCreatingCell(key);
    setCreateText('');
  };

  const commitCreate = () => {
    if (!creatingCell || !createText.trim()) {
      setCreatingCell(null);
      setCreateText('');
      return;
    }
    const [threadId, columnId] = creatingCell.split('::');
    onBlockCreate(threadId, columnId, createText.trim());
    setCreatingCell(null);
    setCreateText('');
  };

  // ---- Thread lane click ----------------------------------------------------

  const handleThreadClick = (threadId: string, e: React.MouseEvent) => {
    if (e.altKey) {
      // Alt+click = ghost just this lane
      onThreadSolo(activeThread === threadId ? null : threadId);
    } else {
      // Click = solo (show only this lane fully)
      onThreadSolo(activeThread === threadId ? null : threadId);
    }
  };

  // ---- Thread lane drag reorder (simplified: swap by index) -----------------

  const [draggingThread, setDraggingThread] = useState<string | null>(null);

  const handleThreadDragStart = (threadId: string) => {
    setDraggingThread(threadId);
  };

  const handleThreadDragOver = (threadId: string) => {
    if (!draggingThread || draggingThread === threadId) return;
    setThreadOrder(prev => {
      const fromIdx = prev.indexOf(draggingThread);
      const toIdx = prev.indexOf(threadId);
      if (fromIdx === -1 || toIdx === -1) return prev;
      const next = arrayMove(prev, fromIdx, toIdx);
      onThreadReorder?.(next);
      return next;
    });
  };

  const handleThreadDragEnd = () => {
    setDraggingThread(null);
  };

  // ---- Zoom -----------------------------------------------------------------

  const handleZoomIn = () => setZoomLevel(prev => Math.min(3, prev + 1) as ZoomLevel);
  const handleZoomOut = () => setZoomLevel(prev => Math.max(1, prev - 1) as ZoomLevel);

  // ---- Grid template --------------------------------------------------------

  const gridTemplateColumns = `200px repeat(${cp1Containers.length}, minmax(180px, 1fr))`;

  // Find the dragged block for overlay
  const draggedBlock = draggedBlockId
    ? outlineBlocks.find(b => b.id === draggedBlockId) ?? null
    : null;

  return (
    <div className="flex flex-col h-full bg-[#0a0a0a]">
      {/* Top bar */}
      {!zenMode && (
        <div className="flex items-center justify-between px-4 py-2 border-b border-[#1a1a1a] bg-[#0e0e0e]">
          <div className="flex items-center gap-3">
            <Grid3X3 className="w-4 h-4 text-green-500" />
            <span className="text-sm font-medium text-gray-300">Thread Matrix</span>
            <span className="text-xs text-gray-600">{ZOOM_LABELS[zoomLevel]}</span>
          </div>

          <div className="flex items-center gap-2">
            {/* Active thread indicator */}
            {activeThread && (
              <button
                onClick={() => onThreadSolo(null)}
                className="flex items-center gap-1 px-2 py-0.5 text-xs text-gray-400 bg-[#1a1a1a] rounded hover:bg-[#222] transition-colors"
              >
                <EyeOff className="w-3 h-3" />
                Clear solo
              </button>
            )}

            {/* Zoom controls */}
            <div className="flex items-center gap-0.5 border border-[#1a1a1a] rounded">
              <button
                onClick={handleZoomOut}
                disabled={zoomLevel === 1}
                className="p-1 text-gray-400 hover:text-gray-200 disabled:opacity-30 transition-colors"
                title="Zoom out"
              >
                <ZoomOut className="w-3.5 h-3.5" />
              </button>
              <span className="text-[10px] text-gray-500 px-1 tabular-nums">Z{zoomLevel}</span>
              <button
                onClick={handleZoomIn}
                disabled={zoomLevel === 3}
                className="p-1 text-gray-400 hover:text-gray-200 disabled:opacity-30 transition-colors"
                title="Zoom in"
              >
                <ZoomIn className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Matrix grid */}
      <div className="flex-1 overflow-auto relative" ref={gridRef}>
        <DndContext
          sensors={sensors}
          collisionDetection={closestCenter}
          onDragStart={handleDragStart}
          onDragEnd={handleDragEnd}
        >
          <div
            className="grid min-w-max"
            style={{ gridTemplateColumns }}
          >
            {/* ===== Row 0: Column headers ===== */}
            <div className="sticky top-0 left-0 z-30 bg-[#0e0e0e] border-b border-r border-[#1a1a1a] px-3 py-2">
              <span className="text-[10px] text-gray-600 uppercase tracking-wider">
                Threads / {labels.cp1}s
              </span>
            </div>

            {cp1Containers.map(col => {
              const stats = columnStats.get(col.id);
              return (
                <div
                  key={col.id}
                  className="sticky top-0 z-20 bg-[#0e0e0e] border-b border-r border-[#1a1a1a] px-3 py-2"
                >
                  <h3 className="text-xs font-medium text-gray-300 truncate">{col.title}</h3>
                  <div className="flex items-center gap-2 mt-0.5">
                    <span className="text-[10px] text-gray-600">
                      {stats?.sceneCount ?? 0} scenes
                    </span>
                    <span className="text-[10px] text-gray-600">
                      {((stats?.wordCount ?? 0) / 1000).toFixed(1)}k words
                    </span>
                  </div>
                </div>
              );
            })}

            {/* ===== Thread rows ===== */}
            {orderedThreads.map(thread => {
              const stats = threadStats.get(thread.id);
              const isGhosted = activeThread !== null && activeThread !== thread.id;
              const completionPct = stats && stats.totalBlocks > 0
                ? Math.round((stats.committedBlocks / stats.totalBlocks) * 100)
                : 0;

              return (
                <React.Fragment key={thread.id}>
                  {/* Thread lane header (sticky left) */}
                  <div
                    className={`sticky left-0 z-10 bg-[#0e0e0e] border-b border-r border-[#1a1a1a] px-3 py-2 cursor-pointer select-none transition-opacity ${
                      isGhosted ? 'opacity-20' : ''
                    }`}
                    onClick={(e) => handleThreadClick(thread.id, e)}
                    draggable
                    onDragStart={() => handleThreadDragStart(thread.id)}
                    onDragOver={(e) => {
                      e.preventDefault();
                      handleThreadDragOver(thread.id);
                    }}
                    onDragEnd={handleThreadDragEnd}
                  >
                    <div className="flex items-center gap-2">
                      <div
                        className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                        style={{ backgroundColor: thread.color }}
                      />
                      <span className="text-xs font-medium text-gray-300 truncate">
                        {thread.name}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 mt-1">
                      <span className="text-[10px] text-gray-600">
                        {stats?.beatCount ?? 0} beats
                      </span>
                      <div className="flex items-center gap-1">
                        <div className="w-12 h-1 bg-[#1a1a1a] rounded-full overflow-hidden">
                          <div
                            className="h-full bg-green-500/60 rounded-full transition-all"
                            style={{ width: `${completionPct}%` }}
                          />
                        </div>
                        <span className="text-[10px] text-gray-600">{completionPct}%</span>
                      </div>
                    </div>
                  </div>

                  {/* Grid cells for this thread */}
                  {cp1Containers.map(col => {
                    const cellKey = `${thread.id}::${col.id}`;
                    const cellBlocks = cellMap.get(cellKey) ?? [];
                    const isCreating = creatingCell === cellKey;
                    const droppableId = `cell::${thread.id}::${col.id}`;

                    return (
                      <div
                        key={cellKey}
                        className={`border-b border-r border-[#1a1a1a] p-1.5 min-h-[80px] transition-opacity ${
                          isGhosted ? 'opacity-20' : ''
                        } ${
                          draggedBlockId ? 'hover:bg-green-500/5' : ''
                        }`}
                        data-droppable-id={droppableId}
                        onClick={() => {
                          if (cellBlocks.length === 0 && !isCreating && !draggedBlockId) {
                            startCreate(thread.id, col.id);
                          }
                        }}
                      >
                        <SortableContext
                          items={cellBlocks.map(b => b.id)}
                          strategy={rectSortingStrategy}
                        >
                          {cellBlocks.map(block => (
                            <OutlineBlockCard
                              key={block.id}
                              block={block}
                              threadColor={thread.color}
                              onExecute={() => onBlockExecute(block.id)}
                              onUpdate={(data) => onBlockUpdate(block.id, data)}
                            />
                          ))}
                        </SortableContext>

                        {/* Inline create input */}
                        {isCreating && (
                          <div className="mt-1">
                            <input
                              type="text"
                              autoFocus
                              value={createText}
                              onChange={e => setCreateText(e.target.value)}
                              onKeyDown={e => {
                                if (e.key === 'Enter') commitCreate();
                                if (e.key === 'Escape') {
                                  setCreatingCell(null);
                                  setCreateText('');
                                }
                              }}
                              onBlur={commitCreate}
                              placeholder="Outline block..."
                              className="w-full px-2 py-1 text-xs bg-[#111] border border-green-500/30 rounded text-gray-300 placeholder:text-gray-600 outline-none focus:border-green-500/60"
                            />
                          </div>
                        )}

                        {/* Empty cell placeholder */}
                        {cellBlocks.length === 0 && !isCreating && (
                          <div className="flex items-center justify-center h-full min-h-[60px] text-gray-700 hover:text-gray-500 transition-colors cursor-pointer">
                            <Plus className="w-3.5 h-3.5" />
                          </div>
                        )}
                      </div>
                    );
                  })}
                </React.Fragment>
              );
            })}
          </div>

          {/* Drag overlay */}
          <DragOverlay>
            {draggedBlock && (
              <OutlineBlockCard
                block={draggedBlock}
                threadColor={
                  threads.find(t => t.id === draggedBlock.threadId)?.color ?? '#888'
                }
                onExecute={() => {}}
                onUpdate={() => {}}
                isDragOverlay
              />
            )}
          </DragOverlay>
        </DndContext>

        {/* SVG bounce lines connecting same-thread blocks */}
        <BounceLines
          threads={orderedThreads}
          columns={cp1Containers}
          blocks={outlineBlocks}
          gridRef={gridRef}
          activeThread={activeThread}
        />
      </div>
    </div>
  );
}
