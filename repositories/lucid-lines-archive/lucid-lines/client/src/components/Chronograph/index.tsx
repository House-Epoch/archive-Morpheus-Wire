/**
 * CHRONOGRAPH — Telescopic Planning & Pacing Tool
 *
 * Three zoom levels:
 * - Zoom 1 (Series): Columns=Seasons, Cards=outline points
 * - Zoom 2 (Season): Columns=Episodes, Cards=scene events
 * - Zoom 3 (Episode): Columns=Scenes, Cards=actual scene cards (finest granularity)
 *
 * Drag-and-drop scenes between episode columns.
 * Multi-thread view as parallel lanes.
 */

import React, { useState, useCallback } from 'react';
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import SceneCard, { type SceneCardData } from './SceneCard';
import {
  ZoomIn, ZoomOut, Plus, Filter, Layers,
  ChevronLeft, ChevronRight,
} from 'lucide-react';

// ============================================================
// TYPES
// ============================================================

type ZoomLevel = 1 | 2 | 3;

interface Column {
  id: string;
  title: string;
  subtitle?: string;
  cards: SceneCardData[];
}

interface ChronographProps {
  /** Columns at current zoom level */
  columns: Column[];
  /** Current zoom level */
  zoomLevel: ZoomLevel;
  /** Available threads for filtering */
  threads: Array<{ id: string; name: string; color: string }>;
  /** Active thread filter (null = all) */
  activeThreadId: string | null;
  /** Callbacks */
  onZoomIn: (columnId: string) => void;
  onZoomOut: () => void;
  onSceneMove: (sceneId: string, fromColumnId: string, toColumnId: string, newIndex: number) => void;
  onSceneSelect: (sceneId: string) => void;
  onSceneOpen: (sceneId: string) => void;
  onThreadFilter: (threadId: string | null) => void;
  onAddScene: (columnId: string) => void;
  onAddThread: () => void;
  /** Labels driven by project type */
  labels: { cp3: string; cp2: string; cp1: string };
}

const ZOOM_LABELS: Record<ZoomLevel, string> = {
  1: 'Series Overview',
  2: 'Season Detail',
  3: 'Episode Breakdown',
};

// ============================================================
// COMPONENT
// ============================================================

export default function Chronograph({
  columns,
  zoomLevel,
  threads,
  activeThreadId,
  onZoomIn,
  onZoomOut,
  onSceneMove,
  onSceneSelect,
  onSceneOpen,
  onThreadFilter,
  onAddScene,
  onAddThread,
  labels,
}: ChronographProps) {
  const [selectedSceneId, setSelectedSceneId] = useState<string | null>(null);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor),
  );

  const handleDragEnd = useCallback((event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id) return;

    // Find which column the card was dragged from and to
    const activeId = String(active.id);
    const overId = String(over.id);

    let fromColumn: Column | undefined;
    let toColumn: Column | undefined;

    for (const col of columns) {
      if (col.cards.some(c => c.id === activeId)) fromColumn = col;
      if (col.cards.some(c => c.id === overId)) toColumn = col;
      if (col.id === overId) toColumn = col;
    }

    if (fromColumn && toColumn) {
      const newIndex = toColumn.cards.findIndex(c => c.id === overId);
      onSceneMove(activeId, fromColumn.id, toColumn.id, newIndex >= 0 ? newIndex : toColumn.cards.length);
    }
  }, [columns, onSceneMove]);

  const handleSelect = (id: string) => {
    setSelectedSceneId(id);
    onSceneSelect(id);
  };

  return (
    <div className="flex flex-col h-full bg-slate-950">
      {/* Top bar */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-slate-800 bg-slate-900/50">
        <div className="flex items-center gap-3">
          <Layers className="w-4 h-4 text-teal-400" />
          <span className="text-sm font-medium text-slate-300">Chronograph</span>
          <span className="text-xs text-slate-500">— {ZOOM_LABELS[zoomLevel]}</span>
        </div>

        <div className="flex items-center gap-2">
          {/* Thread filter */}
          <div className="flex items-center gap-1">
            <Filter className="w-3 h-3 text-slate-500" />
            <select
              value={activeThreadId || ''}
              onChange={e => onThreadFilter(e.target.value || null)}
              className="bg-slate-800 border border-slate-700 rounded px-2 py-0.5 text-xs text-slate-300 outline-none"
            >
              <option value="">All threads</option>
              {threads.map(t => (
                <option key={t.id} value={t.id}>{t.name}</option>
              ))}
            </select>
          </div>

          {/* Zoom controls */}
          <div className="flex items-center gap-0.5 border border-slate-700 rounded">
            <button
              onClick={onZoomOut}
              disabled={zoomLevel === 1}
              className="p-1 text-slate-400 hover:text-slate-200 disabled:opacity-30 transition-colors"
              title="Zoom out"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="text-[10px] text-slate-500 px-1 tabular-nums">Z{zoomLevel}</span>
            <button
              onClick={() => {}}
              disabled={zoomLevel === 3}
              className="p-1 text-slate-400 hover:text-slate-200 disabled:opacity-30 transition-colors"
              title="Zoom in"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Add thread */}
          <button
            onClick={onAddThread}
            className="flex items-center gap-1 px-2 py-1 text-xs text-teal-400 hover:bg-teal-500/10 rounded transition-colors"
          >
            <Plus className="w-3 h-3" /> Thread
          </button>
        </div>
      </div>

      {/* Columns */}
      <div className="flex-1 overflow-x-auto overflow-y-hidden">
        <DndContext
          sensors={sensors}
          collisionDetection={closestCenter}
          onDragEnd={handleDragEnd}
        >
          <div className="flex h-full min-w-max">
            {columns.map(column => (
              <div
                key={column.id}
                className="flex-shrink-0 w-64 h-full border-r border-slate-800/50 flex flex-col"
              >
                {/* Column header */}
                <div
                  className="px-3 py-2 border-b border-slate-800 bg-slate-900/30 cursor-pointer hover:bg-slate-800/30 transition-colors"
                  onClick={() => zoomLevel < 3 && onZoomIn(column.id)}
                >
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-medium text-slate-300">{column.title}</h3>
                    {zoomLevel < 3 && (
                      <ChevronRight className="w-3 h-3 text-slate-600" />
                    )}
                  </div>
                  {column.subtitle && (
                    <p className="text-[10px] text-slate-600 mt-0.5">{column.subtitle}</p>
                  )}
                  <span className="text-[10px] text-slate-600">
                    {column.cards.length} {zoomLevel === 3 ? 'scenes' : 'items'}
                  </span>
                </div>

                {/* Cards */}
                <div className="flex-1 overflow-y-auto p-2 space-y-2">
                  <SortableContext
                    items={column.cards.map(c => c.id)}
                    strategy={verticalListSortingStrategy}
                  >
                    {column.cards.map(card => (
                      <SceneCard
                        key={card.id}
                        card={card}
                        isSelected={selectedSceneId === card.id}
                        onSelect={handleSelect}
                        onDoubleClick={onSceneOpen}
                      />
                    ))}
                  </SortableContext>

                  {/* Add scene button */}
                  <button
                    onClick={() => onAddScene(column.id)}
                    className="w-full flex items-center justify-center gap-1 py-2 border border-dashed border-slate-800 rounded-lg text-xs text-slate-600 hover:text-teal-400 hover:border-teal-500/30 transition-colors"
                  >
                    <Plus className="w-3 h-3" />
                    Add scene
                  </button>
                </div>
              </div>
            ))}
          </div>
        </DndContext>
      </div>
    </div>
  );
}
