import { useState, useRef, useCallback, useEffect } from 'react';
import { useLucidboard } from '../../lib/lucidboard-store';
import type { FormatConfig, TimelineCard } from '../../lib/lucidboard-types';
import { PromptEditor } from './prompt-editor';
import { ImageViewer } from './image-viewer';
import { PlaybackControls } from './playback-controls';
import { MousePointerClick, GripVertical, ExternalLink } from 'lucide-react';

interface DetailPanelProps {
  projectId: string;
  config: FormatConfig;
  /** Called when the user clicks "Go to Beat" — navigates Workspace to Script View. */
  onCardClick?: (card: TimelineCard) => void;
}

export function DetailPanel({ projectId, config, onCardClick }: DetailPanelProps) {
  const { lucidboardCards, lucidboardSelectedId } = useLucidboard();
  const containerRef = useRef<HTMLDivElement>(null);
  const [leftPercent, setLeftPercent] = useState(50);
  const isDragging = useRef(false);

  const handlePointerDown = useCallback((e: React.PointerEvent) => {
    e.preventDefault();
    isDragging.current = true;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  }, []);

  const handlePointerMove = useCallback((e: React.PointerEvent) => {
    if (!isDragging.current || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const pct = Math.min(Math.max(((e.clientX - rect.left) / rect.width) * 100, 20), 80);
    setLeftPercent(pct);
  }, []);

  const handlePointerUp = useCallback(() => {
    isDragging.current = false;
  }, []);

  useEffect(() => {
    const onSelectStart = (e: Event) => {
      if (isDragging.current) e.preventDefault();
    };
    document.addEventListener('selectstart', onSelectStart);
    return () => document.removeEventListener('selectstart', onSelectStart);
  }, []);

  const selectedCard = lucidboardCards.find((c) => c.id === lucidboardSelectedId);

  if (!selectedCard) {
    return (
      <div className="h-full relative flex items-center justify-center text-muted-foreground">
        <div className="text-center space-y-2">
          <MousePointerClick className="h-8 w-8 mx-auto opacity-50" />
          <p className="text-sm">Select a beat from the timeline below</p>
        </div>
        <div className="absolute bottom-0 left-0 right-0 z-10 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm">
          <PlaybackControls />
        </div>
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="h-full flex overflow-hidden"
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
    >
      {/* Left: Prompt Editor */}
      <div
        className="min-w-[200px] border-r border-border overflow-y-auto"
        style={{ width: `${leftPercent}%` }}
      >
        <PromptEditor card={selectedCard} projectId={projectId} config={config} />
      </div>

      {/* Drag handle */}
      <div
        onPointerDown={handlePointerDown}
        className="w-2 flex items-center justify-center cursor-col-resize bg-background hover:bg-muted/50 transition-colors shrink-0 group select-none"
      >
        <GripVertical className="h-5 w-5 text-muted-foreground/40 group-hover:text-muted-foreground transition-colors" />
      </div>

      {/* Right: Image Viewer */}
      <div className="flex-1 min-w-[200px] overflow-hidden relative">
        <ImageViewer card={selectedCard} projectId={projectId} config={config} />
        {/* Cross-navigation: jump to this beat in Script View */}
        {onCardClick && (
          <button
            onClick={() => onCardClick(selectedCard)}
            className="absolute top-2 right-2 flex items-center gap-1.5 px-2.5 py-1 bg-zinc-900/80 border border-zinc-700 rounded-lg text-xs text-zinc-300 hover:text-white hover:border-zinc-500 transition-colors z-10"
            title="Go to this beat in Script View"
          >
            <ExternalLink className="h-3 w-3" />
            Go to Beat
          </button>
        )}
      </div>
    </div>
  );
}
