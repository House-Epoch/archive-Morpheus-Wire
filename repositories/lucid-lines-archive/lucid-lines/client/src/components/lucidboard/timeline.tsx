import { useRef, useEffect, useMemo, useState, useCallback } from 'react';
import { useLucidboard, cn, beatShotRequest } from '../../lib/lucidboard-store';
import type { FormatConfig, TimelineCard } from '../../lib/lucidboard-types';
import { TimelineClip, parseDurationSeconds, PX_PER_SECOND, MIN_CLIP_WIDTH } from './timeline-card';
import { Playhead } from './playhead';
import {
  ZoomIn, ZoomOut, Plus, Camera, Search, Type,
  MousePointer, BoxSelect, CheckCheck, Download, X,
} from 'lucide-react';

/* ── Zoom Scrubber — draggable bar with tooltip ───────────────────────── */

const ZOOM_MIN = 0.25;
const ZOOM_MAX = 4.0;

function ZoomScrubber({ zoom, onZoomChange }: { zoom: number; onZoomChange: (z: number) => void }) {
  const trackRef = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);
  const [hovering, setHovering] = useState(false);

  const fraction = (zoom - ZOOM_MIN) / (ZOOM_MAX - ZOOM_MIN);

  const zoomFromX = useCallback((clientX: number) => {
    const track = trackRef.current;
    if (!track) return;
    const rect = track.getBoundingClientRect();
    const frac = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    const z = ZOOM_MIN + frac * (ZOOM_MAX - ZOOM_MIN);
    // Snap to 0.25 increments
    onZoomChange(Math.round(z * 4) / 4);
  }, [onZoomChange]);

  const handlePointerDown = useCallback((e: React.PointerEvent) => {
    e.preventDefault();
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    setDragging(true);
    zoomFromX(e.clientX);
  }, [zoomFromX]);

  const handlePointerMove = useCallback((e: React.PointerEvent) => {
    if (!dragging) return;
    zoomFromX(e.clientX);
  }, [dragging, zoomFromX]);

  const handlePointerUp = useCallback(() => {
    setDragging(false);
  }, []);

  const showTooltip = dragging || hovering;

  return (
    <div
      className="relative flex items-center gap-1.5"
      onMouseEnter={() => setHovering(true)}
      onMouseLeave={() => setHovering(false)}
    >
      <ZoomOut className="h-2.5 w-2.5 text-zinc-600 shrink-0" />
      <div
        ref={trackRef}
        className="relative w-20 h-3 flex items-center cursor-pointer"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
      >
        {/* Track */}
        <div className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-[3px] rounded-full bg-zinc-700" />
        {/* Filled portion */}
        <div
          className="absolute top-1/2 -translate-y-1/2 left-0 h-[3px] rounded-full bg-zinc-500"
          style={{ width: `${fraction * 100}%` }}
        />
        {/* Thumb */}
        <div
          className={`absolute top-1/2 -translate-y-1/2 -translate-x-1/2 rounded-full transition-transform ${
            dragging ? 'w-3.5 h-3.5 bg-white scale-110' : 'w-2.5 h-2.5 bg-zinc-400 hover:bg-white hover:scale-110'
          }`}
          style={{ left: `${fraction * 100}%` }}
        />
        {/* Tooltip */}
        {showTooltip && (
          <div
            className="absolute -top-7 -translate-x-1/2 px-1.5 py-0.5 rounded bg-zinc-800 border border-zinc-600 text-[10px] font-mono text-zinc-200 whitespace-nowrap pointer-events-none shadow-lg"
            style={{ left: `${fraction * 100}%` }}
          >
            {zoom.toFixed(2)}x
          </div>
        )}
      </div>
      <ZoomIn className="h-2.5 w-2.5 text-zinc-600 shrink-0" />
    </div>
  );
}

/* ── MiniMap ─────────────────────────────────────────────────────────── */

interface MiniMapProps {
  groups: { label: string; cards: TimelineCard[] }[];
  allCards: TimelineCard[];
  selectedId: string | null;
  onSelectCard: (id: string) => void;
  scrollRef: React.RefObject<HTMLDivElement | null>;
  totalWidthPx: number;
  totalFrames: number;
  totalDuration: string;
  cardLabel: string;
  isPlaying: boolean;
  playbackTimeSec: number;
  zoom: number;
  onZoomChange: (zoom: number) => void;
}

const SCENE_SHADES = ['bg-zinc-800', 'bg-zinc-800/60'] as const;

function MiniMap({
  groups,
  allCards,
  selectedId,
  onSelectCard,
  scrollRef,
  totalWidthPx,
  totalFrames,
  totalDuration,
  cardLabel,
  isPlaying,
  playbackTimeSec,
  zoom,
  onZoomChange,
}: MiniMapProps) {
  const barRef = useRef<HTMLDivElement>(null);
  const [viewportLeft, setViewportLeft] = useState(0);
  const [viewportWidth, setViewportWidth] = useState(1);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const sync = () => {
      if (totalWidthPx <= 0) return;
      setViewportLeft(el.scrollLeft / totalWidthPx);
      setViewportWidth(el.clientWidth / totalWidthPx);
    };
    sync();
    el.addEventListener('scroll', sync, { passive: true });
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => {
      el.removeEventListener('scroll', sync);
      ro.disconnect();
    };
  }, [scrollRef, totalWidthPx]);

  const totalSecs = useMemo(
    () => allCards.reduce((s, c) => s + parseDurationSeconds(c.duration), 0),
    [allCards]
  );

  const cardFractions = useMemo(() => {
    if (totalSecs === 0) return [];
    let acc = 0;
    return allCards.map((c) => {
      const start = acc / totalSecs;
      const dur = parseDurationSeconds(c.duration);
      acc += dur;
      return { id: c.id, start, width: dur / totalSecs };
    });
  }, [allCards, totalSecs]);

  const handleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const bar = barRef.current;
    if (!bar || allCards.length === 0) return;
    const rect = bar.getBoundingClientRect();
    const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));

    let acc = 0;
    for (const card of allCards) {
      const dur = parseDurationSeconds(card.duration);
      const cardEnd = (acc + dur) / totalSecs;
      if (frac <= cardEnd) {
        onSelectCard(card.id);
        if (scrollRef.current) {
          const targetLeft = frac * totalWidthPx - scrollRef.current.clientWidth / 2;
          scrollRef.current.scrollTo({ left: targetLeft, behavior: 'smooth' });
        }
        return;
      }
      acc += dur;
    }
    const last = allCards[allCards.length - 1];
    if (last) onSelectCard(last.id);
  };

  return (
    <div className="shrink-0 px-3 pt-1.5 pb-0.5 flex items-center gap-2">
      {/* Minimap bar */}
      <div
        ref={barRef}
        onClick={handleClick}
        className="relative flex-1 h-[18px] rounded-sm overflow-hidden cursor-pointer"
        style={{ minWidth: 0 }}
      >
        <div className="absolute inset-0 flex">
          {groups.map((group, gi) => {
            const groupDur = group.cards.reduce(
              (s, c) => s + parseDurationSeconds(c.duration),
              0
            );
            const pct = totalSecs > 0 ? (groupDur / totalSecs) * 100 : 0;
            return (
              <div
                key={gi}
                className={cn('h-full relative', SCENE_SHADES[gi % 2])}
                style={{ width: `${pct}%` }}
              >
                {gi > 0 && <div className="absolute left-0 inset-y-0 w-px bg-zinc-600/60" />}
              </div>
            );
          })}
        </div>

        {/* Viewport overlay */}
        <div
          className="absolute inset-y-0 bg-white/[0.07] pointer-events-none rounded-sm"
          style={{
            left: `${viewportLeft * 100}%`,
            width: `${Math.min(viewportWidth, 1) * 100}%`,
          }}
        />

        {/* Playhead indicator */}
        {(() => {
          let indicatorPct: number | null = null;
          if (isPlaying && totalSecs > 0) {
            indicatorPct = (playbackTimeSec / totalSecs) * 100;
          } else if (selectedId) {
            const entry = cardFractions.find((f) => f.id === selectedId);
            if (entry) indicatorPct = (entry.start + entry.width / 2) * 100;
          }
          if (indicatorPct === null) return null;
          return (
            <div
              className="absolute top-0 bottom-0 w-[3px] -translate-x-1/2 pointer-events-none rounded-full"
              style={{
                left: `${Math.min(100, Math.max(0, indicatorPct))}%`,
                backgroundColor: '#39FF14',
                boxShadow: '0 0 6px #39FF14aa',
              }}
            />
          );
        })()}
      </div>

      {/* Stats + zoom scrubber */}
      <div className="flex items-center gap-2 shrink-0">
        <span className="text-[10px] font-mono text-zinc-600 whitespace-nowrap">
          {totalFrames} {cardLabel.toLowerCase()}s · {totalDuration}
        </span>
        <ZoomScrubber zoom={zoom} onZoomChange={onZoomChange} />
      </div>
    </div>
  );
}

/* ── Insert Zone — "+" hover between clips in draft mode ───────────── */

interface InsertZoneProps {
  afterCardId: string;
  sourceId?: string;
  onGenerated: (afterCardId: string, imageUrl: string, prompt: string) => void;
}

function InsertZone({ afterCardId, sourceId, onGenerated }: InsertZoneProps) {
  const [open, setOpen] = useState(false);
  const [customPrompt, setCustomPrompt] = useState('');
  const [generating, setGenerating] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  // Close when clicking outside
  useEffect(() => {
    if (!open) return;
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [open]);

  const generate = useCallback(async (type: 'angle' | 'closeup' | 'custom') => {
    if (!sourceId || generating) return;
    setGenerating(true);
    try {
      const body: Record<string, unknown> = { afterCardId, type };
      if (type === 'custom' && customPrompt.trim()) body.customPrompt = customPrompt.trim();

      const result = await beatShotRequest<{
        success: boolean;
        imageUrl?: string;
        prompt?: string;
        error?: string;
      }>(`/sources/${sourceId}/generate-insert`, {
        method: 'POST',
        body: JSON.stringify(body),
      });

      if (result.success && result.imageUrl) {
        onGenerated(afterCardId, result.imageUrl, result.prompt ?? '');
        setOpen(false);
        setCustomPrompt('');
      }
    } catch (err) {
      console.error('Insert generation failed:', err);
    } finally {
      setGenerating(false);
    }
  }, [afterCardId, sourceId, generating, customPrompt, onGenerated]);

  return (
    <div
      ref={ref}
      className="relative flex-shrink-0 w-5 h-full flex items-center justify-center group"
    >
      {/* Hover trigger — the "+" pill */}
      {!open && (
        <button
          onClick={() => setOpen(true)}
          className="opacity-0 group-hover:opacity-100 transition-opacity w-5 h-5 rounded-full bg-amber-500/80 hover:bg-amber-500 flex items-center justify-center shadow-lg"
          title="Insert frame"
        >
          <Plus className="h-3 w-3 text-black" />
        </button>
      )}

      {/* Expanded vertical toolbar */}
      {open && (
        <div className="absolute top-1/2 -translate-y-1/2 z-30 flex flex-col gap-1 bg-zinc-900 border border-amber-500/40 rounded-lg p-1.5 shadow-xl min-w-[120px]">
          <button
            onClick={() => generate('angle')}
            disabled={generating}
            className="flex items-center gap-1.5 px-2 py-1 text-[10px] font-medium text-amber-300 hover:bg-amber-500/15 rounded transition-colors disabled:opacity-50 whitespace-nowrap"
          >
            <Camera className="h-3 w-3" />
            New Angle
          </button>
          <button
            onClick={() => generate('closeup')}
            disabled={generating}
            className="flex items-center gap-1.5 px-2 py-1 text-[10px] font-medium text-amber-300 hover:bg-amber-500/15 rounded transition-colors disabled:opacity-50 whitespace-nowrap"
          >
            <Search className="h-3 w-3" />
            Close-Up
          </button>
          <div className="flex items-center gap-1">
            <input
              type="text"
              value={customPrompt}
              onChange={(e) => setCustomPrompt(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') generate('custom'); }}
              placeholder="Describe..."
              className="flex-1 min-w-0 px-1.5 py-0.5 text-[10px] bg-zinc-800 border border-zinc-700 rounded text-zinc-300 placeholder:text-zinc-600 focus:outline-none focus:border-amber-500/50"
            />
            <button
              onClick={() => generate('custom')}
              disabled={generating || !customPrompt.trim()}
              className="p-0.5 text-amber-300 hover:bg-amber-500/15 rounded disabled:opacity-30"
            >
              <Type className="h-3 w-3" />
            </button>
          </div>
          {generating && (
            <div className="text-[9px] text-amber-400/60 text-center animate-pulse">
              Generating...
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ── Edge Scroll — hover left/right edges to scroll timeline ──────────── */

const EDGE_ZONE_PX = 60;
const SCROLL_SPEED = 12; // px per frame at edge, accelerates toward edge

function EdgeScrollWrapper({
  scrollRef,
  children,
}: {
  scrollRef: React.RefObject<HTMLDivElement | null>;
  children: React.ReactNode;
}) {
  const rafRef = useRef<number>(0);
  const dirRef = useRef<number>(0); // -1 left, 0 none, 1 right
  const intensityRef = useRef<number>(0); // 0..1 how close to edge

  useEffect(() => {
    const tick = () => {
      const el = scrollRef.current;
      if (el && dirRef.current !== 0) {
        const speed = SCROLL_SPEED * intensityRef.current;
        el.scrollLeft += dirRef.current * speed;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafRef.current);
  }, [scrollRef]);

  const handleMove = useCallback((e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const w = rect.width;
    if (x < EDGE_ZONE_PX) {
      dirRef.current = -1;
      intensityRef.current = 1 - x / EDGE_ZONE_PX; // closer to edge = faster
    } else if (x > w - EDGE_ZONE_PX) {
      dirRef.current = 1;
      intensityRef.current = 1 - (w - x) / EDGE_ZONE_PX;
    } else {
      dirRef.current = 0;
      intensityRef.current = 0;
    }
  }, []);

  const handleLeave = useCallback(() => {
    dirRef.current = 0;
    intensityRef.current = 0;
  }, []);

  return (
    <div
      className="relative flex-1 min-h-0"
      onMouseMove={handleMove}
      onMouseLeave={handleLeave}
    >
      {/* Subtle edge fade hints */}
      <div className="absolute left-0 top-0 bottom-0 w-8 z-10 pointer-events-none bg-gradient-to-r from-zinc-950/60 to-transparent" />
      <div className="absolute right-0 top-0 bottom-0 w-8 z-10 pointer-events-none bg-gradient-to-l from-zinc-950/60 to-transparent" />
      {children}
    </div>
  );
}

/* ── Timeline ─────────────────────────────────────────────────────────── */

interface TimelineProps {
  config: FormatConfig;
  projectId: string;
  sourceId?: string;
  onCardDoubleClick?: (card: TimelineCard) => void;
}

export function Timeline({ config, projectId, sourceId, onCardDoubleClick }: TimelineProps) {
  const {
    lucidboardCards,
    lucidboardSelectedId,
    lucidboardSelectedIds,
    setLucidboardSelectedId,
    selectAll,
    isPlaying,
    playbackTimeSec,
    timelineZoom,
    setTimelineZoom,
    timelineScrollRef,
    setTimelineScrollRef,
    boardMode,
    multiSelectMode,
    setMultiSelectMode,
    insertCardAfter,
  } = useLucidboard();

  const multiSelected = lucidboardSelectedIds.length > 1;
  const allSelected = lucidboardSelectedIds.length === lucidboardCards.length && lucidboardCards.length > 0;

  const handleToggleSelectAll = useCallback(() => {
    if (allSelected) {
      // Deselect all — go back to single selection on current card
      if (lucidboardSelectedId) {
        setLucidboardSelectedId(lucidboardSelectedId);
      }
    } else {
      selectAll();
    }
  }, [allSelected, lucidboardSelectedId, setLucidboardSelectedId, selectAll]);

  const handleDownloadSelected = useCallback(async () => {
    const selectedCards = lucidboardCards.filter(
      (c) => lucidboardSelectedIds.includes(c.id) && c.imageUrl
    );
    for (const card of selectedCards) {
      try {
        const resp = await fetch(card.imageUrl!);
        const blob = await resp.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = `${card.label || 'beat-shot'}.png`;
        a.click();
        URL.revokeObjectURL(blobUrl);
      } catch {
        const a = document.createElement('a');
        a.href = card.imageUrl!;
        a.download = `${card.label || 'beat-shot'}.png`;
        a.target = '_blank';
        a.click();
      }
    }
  }, [lucidboardCards, lucidboardSelectedIds]);

  const scrollRef = useRef<HTMLDivElement>(null);
  const selectedRef = useRef<HTMLDivElement>(null);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const [containerH, setContainerH] = useState(168);

  // Measure timeline container height for adaptive clip sizing
  useEffect(() => {
    const el = wrapperRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) setContainerH(entry.contentRect.height);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Clip height = container height minus minimap row (~32px) minus toolbar (~28px) minus padding (~16px)
  const adaptiveClipHeight = Math.max(48, containerH - 76);

  // Register scrollRef so PlaybackControls can access it
  useEffect(() => {
    setTimelineScrollRef(scrollRef);
  }, [setTimelineScrollRef]);

  // Map playhead position (0-1) to the card under that position and select it
  const handleScrubToFrame = useCallback(
    (position: number) => {
      if (lucidboardCards.length === 0) return;
      let accumulated = 0;
      const totalDuration = lucidboardCards.reduce(
        (sum, c) => sum + parseDurationSeconds(c.duration),
        0
      );
      const targetTime = position * totalDuration;

      for (const card of lucidboardCards) {
        const dur = parseDurationSeconds(card.duration);
        if (accumulated + dur >= targetTime) {
          if (card.id !== lucidboardSelectedId) setLucidboardSelectedId(card.id);
          return;
        }
        accumulated += dur;
      }
      const last = lucidboardCards[lucidboardCards.length - 1];
      if (last && last.id !== lucidboardSelectedId) setLucidboardSelectedId(last.id);
    },
    [lucidboardCards, lucidboardSelectedId, setLucidboardSelectedId]
  );

  // Track whether the user is manually scrolling/browsing the timeline
  const userScrollingRef = useRef(false);
  const scrollTimeoutRef = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const onScroll = () => {
      userScrollingRef.current = true;
      clearTimeout(scrollTimeoutRef.current);
      scrollTimeoutRef.current = setTimeout(() => { userScrollingRef.current = false; }, 2000);
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => el.removeEventListener('scroll', onScroll);
  }, []);

  const { lucidboardGeneratingAll } = useLucidboard();

  // Auto-scroll to selected clip — skip during generate-all if user is browsing
  useEffect(() => {
    if (lucidboardGeneratingAll && userScrollingRef.current) return;
    if (selectedRef.current && scrollRef.current) {
      const container = scrollRef.current;
      const card = selectedRef.current;
      const cardLeft = card.offsetLeft;
      const cardWidth = card.offsetWidth;
      const scrollLeft = container.scrollLeft;
      const containerWidth = container.clientWidth;
      if (cardLeft < scrollLeft || cardLeft + cardWidth > scrollLeft + containerWidth) {
        container.scrollTo({
          left: cardLeft - containerWidth / 2 + cardWidth / 2,
          behavior: 'smooth',
        });
      }
    }
  }, [lucidboardSelectedId, lucidboardGeneratingAll]);

  // Group cards by groupLabel (CP1 unit)
  const groups = useMemo(() => {
    const result: { label: string; cards: TimelineCard[] }[] = [];
    let current: { label: string; cards: TimelineCard[] } | null = null;
    for (const card of lucidboardCards) {
      if (!current || current.label !== card.groupLabel) {
        current = { label: card.groupLabel, cards: [] };
        result.push(current);
      }
      current.cards.push(card);
    }
    return result;
  }, [lucidboardCards]);

  // Total content width for playhead — px = sec × PX_PER_SECOND × zoom
  const totalWidthPx = useMemo(() => {
    const clipsWidth = lucidboardCards.reduce(
      (sum, card) =>
        sum +
        Math.max(
          MIN_CLIP_WIDTH * timelineZoom,
          Math.round(parseDurationSeconds(card.duration) * PX_PER_SECOND * timelineZoom)
        ),
      0
    );
    const insertZones = Math.max(0, lucidboardCards.length) * 8;
    return clipsWidth + insertZones;
  }, [lucidboardCards, timelineZoom]);

  const totalSecs = useMemo(
    () => lucidboardCards.reduce((sum, c) => sum + parseDurationSeconds(c.duration), 0),
    [lucidboardCards]
  );

  const formatDuration = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = Math.round(secs % 60);
    return m > 0 ? `${m}:${s.toString().padStart(2, '0')}` : `${s}s`;
  };

  if (lucidboardCards.length === 0) {
    return (
      <div ref={wrapperRef} className="h-full flex items-center justify-center text-zinc-600 text-sm bg-zinc-950">
        No beat shots — generate beat shots from Script View
      </div>
    );
  }

  return (
    <div ref={wrapperRef} className="h-full flex flex-col bg-zinc-950 select-none">
      {/* MiniMap row */}
      <MiniMap
        groups={groups}
        allCards={lucidboardCards}
        selectedId={lucidboardSelectedId}
        onSelectCard={setLucidboardSelectedId}
        scrollRef={scrollRef}
        totalWidthPx={totalWidthPx}
        totalFrames={lucidboardCards.length}
        totalDuration={formatDuration(totalSecs)}
        cardLabel={config.cardLabel}
        isPlaying={isPlaying}
        playbackTimeSec={playbackTimeSec}
        zoom={timelineZoom}
        onZoomChange={setTimelineZoom}
      />

      {/* Timeline toolbar — selection tools, download */}
      <div className="shrink-0 flex items-center gap-1.5 px-3 py-1 border-t border-zinc-800/50">
        {/* Multi-select toggle */}
        <button
          onClick={() => setMultiSelectMode(!multiSelectMode)}
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium transition-all ${
            multiSelectMode
              ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/40'
              : 'text-zinc-500 hover:text-zinc-300 border border-zinc-700/50 hover:border-zinc-600'
          }`}
          title="Toggle multi-select mode (Ctrl+Click)"
        >
          <BoxSelect className="h-3 w-3" />
          Multi
        </button>

        {/* Select all / deselect all */}
        <button
          onClick={handleToggleSelectAll}
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium transition-all border ${
            allSelected
              ? 'bg-cyan-500/15 text-cyan-400 border-cyan-500/30'
              : 'text-zinc-500 hover:text-zinc-300 border-zinc-700/50 hover:border-zinc-600'
          }`}
          title={allSelected ? 'Deselect all' : 'Select all (Ctrl+A)'}
        >
          {allSelected ? <X className="h-3 w-3" /> : <CheckCheck className="h-3 w-3" />}
          {allSelected ? 'Deselect' : 'All'}
        </button>

        {/* Selection count */}
        {multiSelected && (
          <span className="text-[10px] text-cyan-400 font-mono">
            {lucidboardSelectedIds.length} selected
          </span>
        )}

        {/* Download selected */}
        {multiSelected && (
          <button
            onClick={handleDownloadSelected}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium text-zinc-500 hover:text-zinc-300 border border-zinc-700/50 hover:border-zinc-600 transition-all"
            title="Download selected images"
          >
            <Download className="h-3 w-3" />
            Download ({lucidboardSelectedIds.filter((id) => lucidboardCards.find((c) => c.id === id)?.imageUrl).length})
          </button>
        )}

        {/* Spacer */}
        <div className="flex-1" />

        {/* Single/multi mode indicator */}
        <div className="flex items-center gap-1 text-[10px] text-zinc-600">
          <MousePointer className="h-2.5 w-2.5" />
          {multiSelectMode ? 'Click to toggle' : 'Ctrl+Click multi'}
        </div>
      </div>

      {/* Scrollable clip track with edge-scroll zones */}
      <EdgeScrollWrapper scrollRef={scrollRef}>
        <div
          ref={scrollRef}
          className="flex-1 overflow-x-auto overflow-y-hidden px-3 pb-2 timeline-scrollbar"
        >
          <div className="relative flex items-center h-full min-w-max">
            {/* Playhead */}
            <Playhead
              totalWidthPx={totalWidthPx}
              containerRef={scrollRef}
              onScrubToFrame={handleScrubToFrame}
            />

            {/* Groups with clips */}
            {groups.map((group, gi) => (
              <div key={gi} className="flex items-center h-full">
                {/* Scene divider between groups */}
                {gi > 0 && <div className="w-px h-12 bg-zinc-700 mx-2 flex-shrink-0" />}

                {group.cards.map((card, ci) => (
                  <div
                    key={card.id}
                    ref={card.id === lucidboardSelectedId ? selectedRef : undefined}
                    className="flex items-center h-full"
                  >
                    <TimelineClip
                      card={card}
                      config={config}
                      projectId={projectId}
                      zoom={timelineZoom}
                      clipHeight={adaptiveClipHeight}
                      onDoubleClick={onCardDoubleClick}
                    />
                    {/* Insert zone between clips — only in draft mode */}
                    {boardMode === 'draft' ? (
                      <InsertZone
                        afterCardId={card.id}
                        sourceId={sourceId}
                        onGenerated={(afterId, imageUrl, prompt) => {
                          const newCard: TimelineCard = {
                            id: `insert-${Date.now()}-${ci}`,
                            pointId: card.pointId,
                            label: `${card.label} alt`,
                            groupLabel: card.groupLabel,
                            groupNumber: card.groupNumber,
                            imagePrompt: prompt,
                            imageUrl,
                            generatedAt: new Date().toISOString(),
                            aspectRatio: config.aspectRatio as '16:9' | '3:4',
                            characters: card.characters,
                            location: card.location,
                            duration: card.duration ?? '3s',
                          };
                          insertCardAfter(afterId, newCard);
                        }}
                      />
                    ) : (
                      <div className="w-2 flex-shrink-0" />
                    )}
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      </EdgeScrollWrapper>
    </div>
  );
}
