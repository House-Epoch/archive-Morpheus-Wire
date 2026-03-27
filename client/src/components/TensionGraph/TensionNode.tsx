/**
 * TENSION NODE — Draggable node sitting on a thread vector line.
 *
 * Visual states via status ring:
 * - outline  (red):    solid red ring
 * - committed (green): solid green ring
 * - stale (yellow):    solid yellow ring
 * - suggested:         dashed gray ring
 *
 * Vertical drag  = adjust tensionTarget (0.0-1.0)
 * Horizontal drag = reschedule to a different episode column
 * Click          = select (opens DetailsPanel)
 * Hover          = tooltip with blockText preview
 */

import React, { useState, useCallback, useRef, useEffect } from 'react';

export type OutlineBlockStatus = 'outline' | 'committed' | 'stale' | 'suggested';

export interface TensionBlock {
  id: string;
  threadId: string;
  columnId: string;
  status: OutlineBlockStatus;
  blockText: string;
  title?: string;
  beatCount?: number;
  wordCount?: number;
  ordinal?: number;
  projectionResultId?: string | null;
  tensionTarget: number; // 0.0 - 1.0
}

interface TensionNodeProps {
  block: TensionBlock;
  threadColor: string;
  cx: number;
  cy: number;
  /** SVG coordinate boundaries for dragging */
  bounds: { minX: number; maxX: number; minY: number; maxY: number };
  /** Column x-center positions for snapping horizontal drag */
  columnCenters: { id: string; x: number }[];
  /** Tension range in SVG coords (top = 1.0, bottom = 0.0) */
  tensionYRange: { top: number; bottom: number };
  isSelected: boolean;
  onSelect: (blockId: string) => void;
  onDrag: (blockId: string, newTension: number, newColumnId: string) => void;
  dimmed: boolean;
}

const STATUS_RING: Record<OutlineBlockStatus, { stroke: string; dashArray?: string }> = {
  outline:   { stroke: '#ef4444' },
  committed: { stroke: '#22c55e' },
  stale:     { stroke: '#eab308' },
  suggested: { stroke: '#6b7280', dashArray: '4 3' },
};

const NODE_RADIUS = 10;
const RING_RADIUS = 14;

export default function TensionNode({
  block,
  threadColor,
  cx,
  cy,
  bounds,
  columnCenters,
  tensionYRange,
  isSelected,
  onSelect,
  onDrag,
  dimmed,
}: TensionNodeProps) {
  const [dragging, setDragging] = useState(false);
  const [dragPos, setDragPos] = useState<{ x: number; y: number } | null>(null);
  const [hovered, setHovered] = useState(false);
  const svgRef = useRef<SVGGElement>(null);
  const startPos = useRef<{ mouseX: number; mouseY: number; cx: number; cy: number } | null>(null);

  const displayX = dragPos?.x ?? cx;
  const displayY = dragPos?.y ?? cy;

  const handlePointerDown = useCallback((e: React.PointerEvent) => {
    e.stopPropagation();
    e.preventDefault();
    const svg = svgRef.current?.ownerSVGElement;
    if (!svg) return;

    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const svgPt = pt.matrixTransform(svg.getScreenCTM()?.inverse());

    startPos.current = { mouseX: svgPt.x, mouseY: svgPt.y, cx, cy };
    setDragging(true);
    (e.target as Element).setPointerCapture(e.pointerId);
  }, [cx, cy]);

  const handlePointerMove = useCallback((e: React.PointerEvent) => {
    if (!dragging || !startPos.current) return;
    const svg = svgRef.current?.ownerSVGElement;
    if (!svg) return;

    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const svgPt = pt.matrixTransform(svg.getScreenCTM()?.inverse());

    const dx = svgPt.x - startPos.current.mouseX;
    const dy = svgPt.y - startPos.current.mouseY;

    const newX = Math.max(bounds.minX, Math.min(bounds.maxX, startPos.current.cx + dx));
    const newY = Math.max(bounds.minY, Math.min(bounds.maxY, startPos.current.cy + dy));

    setDragPos({ x: newX, y: newY });
  }, [dragging, bounds]);

  const handlePointerUp = useCallback((e: React.PointerEvent) => {
    if (!dragging) return;
    setDragging(false);

    if (dragPos) {
      // Snap to nearest column
      let nearestCol = columnCenters[0];
      let minDist = Infinity;
      for (const col of columnCenters) {
        const dist = Math.abs(dragPos.x - col.x);
        if (dist < minDist) {
          minDist = dist;
          nearestCol = col;
        }
      }

      // Calculate tension from Y position
      const range = tensionYRange.bottom - tensionYRange.top;
      const rawTension = 1.0 - (dragPos.y - tensionYRange.top) / range;
      const clampedTension = Math.max(0, Math.min(1, rawTension));
      const snappedTension = Math.round(clampedTension * 100) / 100;

      onDrag(block.id, snappedTension, nearestCol.id);
    } else {
      // No movement — treat as click
      onSelect(block.id);
    }

    setDragPos(null);
    startPos.current = null;
  }, [dragging, dragPos, columnCenters, tensionYRange, onDrag, onSelect, block.id]);

  const handleClick = useCallback((e: React.MouseEvent) => {
    if (!dragging) {
      e.stopPropagation();
      onSelect(block.id);
    }
  }, [dragging, onSelect, block.id]);

  const ringStyle = STATUS_RING[block.status] ?? STATUS_RING.outline;

  // Tooltip position
  const tooltipX = displayX + 20;
  const tooltipY = displayY - 10;
  const tooltipText = block.title || block.blockText;
  const truncated = tooltipText.length > 60 ? tooltipText.slice(0, 57) + '...' : tooltipText;

  return (
    <g
      ref={svgRef}
      className={`transition-opacity duration-200 ${dimmed ? 'opacity-[0.15]' : 'opacity-100'}`}
      style={{ cursor: dragging ? 'grabbing' : 'pointer' }}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onClick={handleClick}
    >
      {/* Status ring */}
      <circle
        cx={displayX}
        cy={displayY}
        r={RING_RADIUS}
        fill="none"
        stroke={ringStyle.stroke}
        strokeWidth={isSelected ? 3 : 2}
        strokeDasharray={ringStyle.dashArray}
        opacity={isSelected ? 1 : 0.8}
      />

      {/* Selection highlight */}
      {isSelected && (
        <circle
          cx={displayX}
          cy={displayY}
          r={RING_RADIUS + 4}
          fill="none"
          stroke={threadColor}
          strokeWidth={1.5}
          opacity={0.5}
        />
      )}

      {/* Filled node circle */}
      <circle
        cx={displayX}
        cy={displayY}
        r={NODE_RADIUS}
        fill={threadColor}
        opacity={0.9}
      />

      {/* Inner glow */}
      <circle
        cx={displayX}
        cy={displayY}
        r={NODE_RADIUS - 3}
        fill="white"
        opacity={0.1}
      />

      {/* Hover tooltip */}
      {hovered && !dragging && (
        <g>
          <rect
            x={tooltipX}
            y={tooltipY - 14}
            width={Math.min(truncated.length * 6.5 + 16, 300)}
            height={24}
            rx={4}
            fill="#1a1a1a"
            stroke="#333"
            strokeWidth={0.5}
          />
          <text
            x={tooltipX + 8}
            y={tooltipY + 1}
            fontSize={11}
            fill="#d1d5db"
            fontFamily="system-ui, sans-serif"
          >
            {truncated}
          </text>
        </g>
      )}
    </g>
  );
}
