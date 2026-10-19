/**
 * BOUNCE LINES — SVG overlay connecting same-thread blocks across episode columns.
 *
 * - Solid lines for adjacent-episode blocks
 * - Dashed lines for blocks that skip episodes (gaps)
 * - Line color matches thread color
 * - SVG positioned absolutely over the grid, recalculates on layout changes
 */

import React, { useEffect, useState, useCallback, useRef } from 'react';
import type { ThreadLane, TemporalColumn } from './index';
import type { OutlineBlock } from './OutlineBlockCard';

// ============================================================
// TYPES
// ============================================================

interface BounceLinesProps {
  threads: ThreadLane[];
  columns: TemporalColumn[];
  blocks: OutlineBlock[];
  gridRef: React.RefObject<HTMLDivElement | null>;
  activeThread: string | null;
}

interface LineSegment {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  color: string;
  isDashed: boolean;
  threadId: string;
}

// ============================================================
// HELPERS
// ============================================================

/**
 * Find the DOM position of a block card element relative to the grid container.
 * Falls back to estimating from grid structure if element not found.
 */
function getBlockCenter(
  blockId: string,
  gridEl: HTMLElement,
): { x: number; y: number } | null {
  // Look for the sortable element by data attribute or id
  const blockEl = gridEl.querySelector(`[data-sortable-id="${blockId}"], [id="${blockId}"]`);
  if (!blockEl) return null;

  const gridRect = gridEl.getBoundingClientRect();
  const blockRect = blockEl.getBoundingClientRect();

  return {
    x: blockRect.left - gridRect.left + blockRect.width / 2 + gridEl.scrollLeft,
    y: blockRect.top - gridRect.top + blockRect.height / 2 + gridEl.scrollTop,
  };
}

/**
 * Estimate block position from grid layout when DOM query fails.
 * Uses column index, thread row index, and block ordinal within cell.
 */
function estimateBlockCenter(
  block: OutlineBlock,
  threads: ThreadLane[],
  columns: TemporalColumn[],
): { x: number; y: number } {
  const HEADER_COL_WIDTH = 200;
  const COL_MIN_WIDTH = 180;
  const ROW_HEADER_HEIGHT = 40; // top column header row
  const ROW_HEIGHT = 80;
  const CARD_HEIGHT = 50;

  const colIdx = columns.findIndex(c => c.id === block.columnId);
  const threadIdx = threads.findIndex(t => t.id === block.threadId);

  const x = HEADER_COL_WIDTH + colIdx * COL_MIN_WIDTH + COL_MIN_WIDTH / 2;
  const y = ROW_HEADER_HEIGHT + threadIdx * ROW_HEIGHT + CARD_HEIGHT / 2 + (block.ordinal ?? 0) * CARD_HEIGHT;

  return { x, y };
}

// ============================================================
// COMPONENT
// ============================================================

export default function BounceLines({
  threads,
  columns,
  blocks,
  gridRef,
  activeThread,
}: BounceLinesProps) {
  const [lines, setLines] = useState<LineSegment[]>([]);
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 });
  const rafRef = useRef<number | null>(null);

  const calculateLines = useCallback(() => {
    const gridEl = gridRef.current;
    if (!gridEl || blocks.length === 0) {
      setLines([]);
      return;
    }

    setDimensions({
      width: gridEl.scrollWidth,
      height: gridEl.scrollHeight,
    });

    // Build column ordinal lookup
    const colOrdinalMap = new Map<string, number>();
    columns.forEach((col, idx) => colOrdinalMap.set(col.id, idx));

    // Group blocks by thread
    const threadBlockMap = new Map<string, OutlineBlock[]>();
    for (const block of blocks) {
      const existing = threadBlockMap.get(block.threadId);
      if (existing) {
        existing.push(block);
      } else {
        threadBlockMap.set(block.threadId, [block]);
      }
    }

    const newLines: LineSegment[] = [];

    for (const thread of threads) {
      // Skip ghosted threads
      if (activeThread !== null && activeThread !== thread.id) continue;

      const threadBlocks = threadBlockMap.get(thread.id);
      if (!threadBlocks || threadBlocks.length < 2) continue;

      // Sort blocks by column ordinal
      const sorted = [...threadBlocks].sort((a, b) => {
        const ordA = colOrdinalMap.get(a.columnId) ?? 0;
        const ordB = colOrdinalMap.get(b.columnId) ?? 0;
        return ordA - ordB;
      });

      // Connect consecutive blocks
      for (let i = 0; i < sorted.length - 1; i++) {
        const from = sorted[i];
        const to = sorted[i + 1];

        const fromOrd = colOrdinalMap.get(from.columnId) ?? 0;
        const toOrd = colOrdinalMap.get(to.columnId) ?? 0;

        // Determine positions
        const fromPos = getBlockCenter(from.id, gridEl) ?? estimateBlockCenter(from, threads, columns);
        const toPos = getBlockCenter(to.id, gridEl) ?? estimateBlockCenter(to, threads, columns);

        const isAdjacent = Math.abs(toOrd - fromOrd) <= 1;

        newLines.push({
          x1: fromPos.x,
          y1: fromPos.y,
          x2: toPos.x,
          y2: toPos.y,
          color: thread.color,
          isDashed: !isAdjacent,
          threadId: thread.id,
        });
      }
    }

    setLines(newLines);
  }, [blocks, threads, columns, gridRef, activeThread]);

  // Recalculate on data changes and scroll
  useEffect(() => {
    calculateLines();

    const gridEl = gridRef.current;
    if (!gridEl) return;

    const handleScroll = () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(calculateLines);
    };

    gridEl.addEventListener('scroll', handleScroll, { passive: true });

    // Observe resize
    const resizeObserver = new ResizeObserver(() => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(calculateLines);
    });
    resizeObserver.observe(gridEl);

    return () => {
      gridEl.removeEventListener('scroll', handleScroll);
      resizeObserver.disconnect();
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, [calculateLines, gridRef]);

  if (lines.length === 0) return null;

  return (
    <svg
      className="absolute top-0 left-0 pointer-events-none"
      width={dimensions.width}
      height={dimensions.height}
      style={{ zIndex: 5 }}
    >
      <defs>
        {/* Arrow marker for line endpoints */}
        <marker
          id="bounce-arrow"
          markerWidth="6"
          markerHeight="4"
          refX="5"
          refY="2"
          orient="auto"
          markerUnits="strokeWidth"
        >
          <path d="M0,0 L6,2 L0,4" fill="none" stroke="currentColor" strokeWidth="0.5" />
        </marker>
      </defs>

      {lines.map((line, i) => (
        <line
          key={`${line.threadId}-${i}`}
          x1={line.x1}
          y1={line.y1}
          x2={line.x2}
          y2={line.y2}
          stroke={line.color}
          strokeWidth={1.5}
          strokeOpacity={0.35}
          strokeDasharray={line.isDashed ? '6 4' : undefined}
          strokeLinecap="round"
        />
      ))}
    </svg>
  );
}
