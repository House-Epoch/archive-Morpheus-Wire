/**
 * TENSION GRAPH — SVG-based planning view replacing ThreadMatrix.
 *
 * Y-axis = Tension gradient (0.0 at bottom/cyan to 1.0 at top/red)
 * X-axis = Temporal columns (episodes at default zoom, navigated via breadcrumbs)
 * Threads = Colored bezier vectors overlaid on the shared coordinate space
 * Nodes   = OutlineBlocks sitting ON their thread vector lines
 *
 * Nodes are draggable:
 *   - Vertical drag   = adjust tensionTarget (0.0-1.0)
 *   - Horizontal drag  = reschedule to different episode
 */

import React, { useState, useMemo, useCallback, useRef, useEffect } from 'react';
import { ChevronRight, Activity } from 'lucide-react';
import TensionNode, { type TensionBlock, type OutlineBlockStatus } from './TensionNode';
import DetailsPanel from './DetailsPanel';

// ============================================================
// TYPES
// ============================================================

export interface ThreadLane {
  id: string;
  name: string;
  color: string;
  description?: string;
}

export interface TemporalColumn {
  id: string;
  title: string;
  ordinal: number;
}

export interface BreadcrumbSegment {
  id: string;
  label: string;
  level: 'series' | 'season' | 'episode';
}

export interface TensionGraphProps {
  threads: ThreadLane[];
  episodes: TemporalColumn[];
  outlineBlocks: TensionBlock[];
  onNodeDrag: (blockId: string, newTension: number, newColumnId: string) => void;
  onNodeCreate: (threadId: string, columnId: string, tension: number) => void;
  onNodeExecute: (blockId: string, engine: 'grok' | 'opus') => void;
  onAcceptSuggested?: (blockId: string) => void;
  onDismissSuggested?: (blockId: string, projectionResultId?: string | null) => void;
  onRunProjection?: () => void;
  projectionBusy?: boolean;
  activeThreads: Set<string>;
  onThreadToggle: (threadId: string) => void;
  breadcrumbPath: BreadcrumbSegment[];
  onBreadcrumbClick: (segment: BreadcrumbSegment) => void;
  onBlockTextChange?: (blockId: string, text: string) => void;
  onWriteManually?: (blockId: string) => void;
}

// ============================================================
// LAYOUT CONSTANTS
// ============================================================

const PADDING_LEFT = 50;    // Y-axis label space
const PADDING_RIGHT = 20;
const PADDING_TOP = 10;
const PADDING_BOTTOM = 30;  // X-axis label space
const HEADER_HEIGHT = 40;   // Column header row inside SVG
const GRAPH_MIN_HEIGHT = 460;
const THREAD_FILTER_WIDTH = 180;

// ============================================================
// HELPERS
// ============================================================

/** Generate a smooth bezier path through points */
function bezierPath(points: { x: number; y: number }[]): string {
  if (points.length === 0) return '';
  if (points.length === 1) return `M${points[0].x},${points[0].y}`;
  if (points.length === 2) {
    const [a, b] = points;
    const cpx = (a.x + b.x) / 2;
    return `M${a.x},${a.y} C${cpx},${a.y} ${cpx},${b.y} ${b.x},${b.y}`;
  }

  let d = `M${points[0].x},${points[0].y}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[Math.max(0, i - 1)];
    const p1 = points[i];
    const p2 = points[i + 1];
    const p3 = points[Math.min(points.length - 1, i + 2)];

    const cp1x = p1.x + (p2.x - p0.x) / 6;
    const cp1y = p1.y + (p2.y - p0.y) / 6;
    const cp2x = p2.x - (p3.x - p1.x) / 6;
    const cp2y = p2.y - (p3.y - p1.y) / 6;

    d += ` C${cp1x},${cp1y} ${cp2x},${cp2y} ${p2.x},${p2.y}`;
  }
  return d;
}

/** Map tension value (0.0-1.0) to SVG Y coordinate (inverted: 1.0 = top) */
function tensionToY(tension: number, topY: number, bottomY: number): number {
  return bottomY - tension * (bottomY - topY);
}

// ============================================================
// COMPONENT
// ============================================================

export default function TensionGraph({
  threads,
  episodes,
  outlineBlocks,
  onNodeDrag,
  onNodeCreate,
  onNodeExecute,
  onAcceptSuggested,
  onDismissSuggested,
  onRunProjection,
  projectionBusy = false,
  activeThreads,
  onThreadToggle,
  breadcrumbPath,
  onBreadcrumbClick,
  onBlockTextChange,
  onWriteManually,
}: TensionGraphProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [selectedBlockId, setSelectedBlockId] = useState<string | null>(null);
  const [dimensions, setDimensions] = useState({ width: 900, height: GRAPH_MIN_HEIGHT });

  // Measure container
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const measure = () => {
      const rect = el.getBoundingClientRect();
      setDimensions({
        width: Math.max(600, rect.width - THREAD_FILTER_WIDTH),
        height: Math.max(GRAPH_MIN_HEIGHT, rect.height),
      });
    };
    measure();

    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // ---- Coordinate system ----

  const svgWidth = dimensions.width;
  const svgHeight = dimensions.height;
  const graphLeft = PADDING_LEFT;
  const graphRight = svgWidth - PADDING_RIGHT;
  const graphTop = PADDING_TOP + HEADER_HEIGHT;
  const graphBottom = svgHeight - PADDING_BOTTOM;
  const graphWidth = graphRight - graphLeft;
  const graphHeight = graphBottom - graphTop;

  // Column positions
  const colCount = episodes.length;
  const colWidth = colCount > 0 ? graphWidth / colCount : graphWidth;

  const columnCenters = useMemo(() => {
    return episodes.map((ep, i) => ({
      id: ep.id,
      x: graphLeft + i * colWidth + colWidth / 2,
    }));
  }, [episodes, graphLeft, colWidth]);

  // Column x-position lookup
  const colXMap = useMemo(() => {
    const map = new Map<string, number>();
    columnCenters.forEach(c => map.set(c.id, c.x));
    return map;
  }, [columnCenters]);

  // ---- Build thread paths and nodes ----

  const sortedEpisodes = useMemo(
    () => [...episodes].sort((a, b) => a.ordinal - b.ordinal),
    [episodes],
  );

  const threadData = useMemo(() => {
    return threads.map(thread => {
      const threadBlocks = outlineBlocks
        .filter(b => b.threadId === thread.id)
        .sort((a, b) => {
          const colA = sortedEpisodes.findIndex(ep => ep.id === a.columnId);
          const colB = sortedEpisodes.findIndex(ep => ep.id === b.columnId);
          return colA - colB;
        });

      const points = threadBlocks.map(block => ({
        x: colXMap.get(block.columnId) ?? graphLeft,
        y: tensionToY(block.tensionTarget, graphTop, graphBottom),
        block,
      }));

      const pathD = bezierPath(points.map(p => ({ x: p.x, y: p.y })));

      return { thread, blocks: threadBlocks, points, pathD };
    });
  }, [threads, outlineBlocks, sortedEpisodes, colXMap, graphTop, graphBottom, graphLeft]);

  // ---- Selection ----

  const selectedBlock = useMemo(
    () => outlineBlocks.find(b => b.id === selectedBlockId) ?? null,
    [outlineBlocks, selectedBlockId],
  );

  const selectedThread = useMemo(
    () => (selectedBlock ? threads.find(t => t.id === selectedBlock.threadId) : null),
    [selectedBlock, threads],
  );

  const handleNodeSelect = useCallback((blockId: string) => {
    setSelectedBlockId(prev => (prev === blockId ? null : blockId));
  }, []);

  const handleCloseDetails = useCallback(() => {
    setSelectedBlockId(null);
  }, []);

  // ---- Tension gradient Y-axis ticks ----

  const yTicks = [0, 0.2, 0.4, 0.6, 0.8, 1.0];

  // ---- Thread filter: check if any are filtered ----

  const allActive = activeThreads.size === 0 || activeThreads.size === threads.length;

  return (
    <div className="flex flex-col h-full bg-[#0a0a0a]">
      {/* Breadcrumb bar */}
      <div className="flex items-center justify-between gap-3 px-4 py-2 border-b border-[#1a1a1a] bg-[#0e0e0e]">
        <div className="flex items-center gap-1 min-w-0">
          <Activity className="w-4 h-4 text-green-500 mr-2" />
          <span className="text-sm font-medium text-gray-300 mr-3">Chronograph</span>

          {breadcrumbPath.map((segment, i) => (
            <React.Fragment key={segment.id}>
              {i > 0 && <ChevronRight className="w-3 h-3 text-gray-600 mx-0.5" />}
              <button
                onClick={() => onBreadcrumbClick(segment)}
                className={`text-xs px-1.5 py-0.5 rounded transition-colors ${
                  i === breadcrumbPath.length - 1
                    ? 'text-gray-200 bg-[#1a1a1a]'
                    : 'text-gray-500 hover:text-gray-300 hover:bg-[#151515]'
                }`}
              >
                {segment.label}
              </button>
            </React.Fragment>
          ))}
        </div>

        {onRunProjection && (
          <button
            onClick={onRunProjection}
            disabled={projectionBusy}
            className="px-3 py-1.5 text-xs font-medium rounded-md border border-green-500/20 text-green-400 bg-green-500/10 hover:bg-green-500/20 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {projectionBusy ? 'Projecting...' : 'Run Projection'}
          </button>
        )}
      </div>

      {/* Main body: graph + thread filter */}
      <div className="flex flex-1 min-h-0 overflow-hidden" ref={containerRef}>
        {/* SVG Graph */}
        <div className="flex-1 overflow-auto">
          <svg
            width={svgWidth}
            height={svgHeight}
            viewBox={`0 0 ${svgWidth} ${svgHeight}`}
            className="select-none"
          >
            <defs>
              {/* Tension gradient background: cyan at bottom, red at top, very muted */}
              <linearGradient id="tensionGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#ef4444" stopOpacity="0.06" />
                <stop offset="50%" stopColor="#eab308" stopOpacity="0.03" />
                <stop offset="100%" stopColor="#06b6d4" stopOpacity="0.06" />
              </linearGradient>
            </defs>

            {/* Background gradient */}
            <rect
              x={graphLeft}
              y={graphTop}
              width={graphWidth}
              height={graphHeight}
              fill="url(#tensionGradient)"
            />

            {/* Y-axis ticks and labels */}
            {yTicks.map(t => {
              const y = tensionToY(t, graphTop, graphBottom);
              return (
                <g key={t}>
                  <line
                    x1={graphLeft}
                    y1={y}
                    x2={graphRight}
                    y2={y}
                    stroke="#1a1a1a"
                    strokeWidth={t === 0 || t === 1 ? 1 : 0.5}
                  />
                  <text
                    x={graphLeft - 8}
                    y={y + 3}
                    textAnchor="end"
                    fontSize={10}
                    fill="#4b5563"
                    fontFamily="system-ui, sans-serif"
                  >
                    {t.toFixed(1)}
                  </text>
                </g>
              );
            })}

            {/* Y-axis label */}
            <text
              x={12}
              y={(graphTop + graphBottom) / 2}
              textAnchor="middle"
              fontSize={10}
              fill="#4b5563"
              fontFamily="system-ui, sans-serif"
              transform={`rotate(-90, 12, ${(graphTop + graphBottom) / 2})`}
            >
              Tension
            </text>

            {/* Column dividers and headers */}
            {episodes.map((ep, i) => {
              const x = graphLeft + i * colWidth;
              return (
                <g key={ep.id}>
                  {/* Vertical column divider */}
                  {i > 0 && (
                    <line
                      x1={x}
                      y1={graphTop}
                      x2={x}
                      y2={graphBottom}
                      stroke="#1a1a1a"
                      strokeWidth={0.5}
                    />
                  )}
                  {/* Column header */}
                  <text
                    x={x + colWidth / 2}
                    y={PADDING_TOP + HEADER_HEIGHT / 2 + 4}
                    textAnchor="middle"
                    fontSize={11}
                    fill="#9ca3af"
                    fontFamily="system-ui, sans-serif"
                    fontWeight={500}
                  >
                    {ep.title.length > 18 ? ep.title.slice(0, 16) + '...' : ep.title}
                  </text>
                  {/* Bottom episode label */}
                  <text
                    x={x + colWidth / 2}
                    y={svgHeight - 8}
                    textAnchor="middle"
                    fontSize={9}
                    fill="#4b5563"
                    fontFamily="system-ui, sans-serif"
                  >
                    E{ep.ordinal}
                  </text>
                </g>
              );
            })}

            {/* Header divider line */}
            <line
              x1={graphLeft}
              y1={graphTop}
              x2={graphRight}
              y2={graphTop}
              stroke="#1a1a1a"
              strokeWidth={1}
            />

            {/* Thread vector paths */}
            {threadData.map(({ thread, pathD }) => {
              const dimmed = !allActive && !activeThreads.has(thread.id);
              if (!pathD) return null;
              return (
                <path
                  key={`path-${thread.id}`}
                  d={pathD}
                  fill="none"
                  stroke={thread.color}
                  strokeWidth={2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  opacity={dimmed ? 0.15 : 0.7}
                  className="transition-opacity duration-200"
                />
              );
            })}

            {/* Tension Nodes */}
            {threadData.map(({ thread, points }) => {
              const dimmed = !allActive && !activeThreads.has(thread.id);
              return points.map(({ x, y, block }) => (
                <TensionNode
                  key={block.id}
                  block={block}
                  threadColor={thread.color}
                  cx={x}
                  cy={y}
                  bounds={{
                    minX: graphLeft + 10,
                    maxX: graphRight - 10,
                    minY: graphTop + 10,
                    maxY: graphBottom - 10,
                  }}
                  columnCenters={columnCenters}
                  tensionYRange={{ top: graphTop, bottom: graphBottom }}
                  isSelected={selectedBlockId === block.id}
                  onSelect={handleNodeSelect}
                  onDrag={onNodeDrag}
                  dimmed={dimmed}
                />
              ));
            })}
          </svg>
        </div>

        {/* Thread filter panel (right side) */}
        <div className="flex-shrink-0 border-l border-[#1a1a1a] bg-[#0e0e0e] overflow-y-auto"
             style={{ width: THREAD_FILTER_WIDTH }}>
          <div className="px-3 py-2 border-b border-[#1a1a1a]">
            <span className="text-[10px] text-gray-600 uppercase tracking-wider">Threads</span>
          </div>
          <div className="p-2 flex flex-col gap-1">
            {threads.map(thread => {
              const isActive = allActive || activeThreads.has(thread.id);
              return (
                <button
                  key={thread.id}
                  onClick={() => onThreadToggle(thread.id)}
                  className={`flex items-center gap-2 px-2.5 py-1.5 rounded-md text-left transition-all duration-200 ${
                    isActive
                      ? 'bg-[#1a1a1a] hover:bg-[#222]'
                      : 'opacity-40 hover:opacity-60'
                  }`}
                >
                  <div
                    className="w-3 h-3 rounded-full flex-shrink-0 transition-opacity"
                    style={{
                      backgroundColor: thread.color,
                      opacity: isActive ? 1 : 0.3,
                    }}
                  />
                  <span
                    className={`text-xs truncate transition-colors ${
                      isActive ? 'text-gray-300' : 'text-gray-600'
                    }`}
                  >
                    {thread.name}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Details Panel (appears on node selection) */}
      {selectedBlock && selectedThread && (
        <DetailsPanel
          block={selectedBlock}
          threadColor={selectedThread.color}
          onBlockTextChange={onBlockTextChange ?? (() => {})}
          onExecute={onNodeExecute}
          onWriteManually={onWriteManually ?? (() => {})}
          onAcceptSuggested={onAcceptSuggested}
          onDismissSuggested={onDismissSuggested}
          onClose={handleCloseDetails}
        />
      )}
    </div>
  );
}
