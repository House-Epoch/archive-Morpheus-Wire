import { ArrowRight, Repeat1, Video } from 'lucide-react';

import type { VideoPlaybackMode } from '../types';

interface PlaybackModeToggleProps {
  mode: VideoPlaybackMode;
  onChange: (mode: VideoPlaybackMode) => void;
  /** Header-sized variant for the timeline bar and the clip player transport. */
  compact?: boolean;
  className?: string;
  testId?: string;
}

/**
 * The camera that extends into two cameras joined by an arrow.
 *
 * One clip ("single") shows a lone camera; play-through slides the outer
 * cameras out and swaps the centre for an arrow. The Video tab and the
 * timeline player render this same control so the mode reads identically
 * everywhere it appears.
 */
export function PlaybackModeToggle({ mode, onChange, compact = false, className, testId }: PlaybackModeToggleProps) {
  const playthrough = mode === 'playthrough';
  return (
    <button
      type="button"
      className={[
        'video-panel-mode-toggle',
        playthrough ? 'is-playthrough' : 'is-isolate',
        compact ? 'is-compact' : '',
        className ?? '',
      ].join(' ').replace(/\s+/g, ' ').trim()}
      aria-pressed={playthrough}
      aria-label={playthrough ? 'Switch to single-clip playback' : 'Switch to play-through playback'}
      title={playthrough ? 'Playing through every clip in timeline order' : 'Playing one clip at a time'}
      onClick={() => onChange(playthrough ? 'single' : 'playthrough')}
      data-testid={testId}
    >
      <span className="video-panel-mode-track" aria-hidden="true">
        <span className="video-panel-mode-slot video-panel-mode-slot-left">
          <Video size={14} />
        </span>
        <span className="video-panel-mode-slot video-panel-mode-slot-center">
          <span className="video-panel-mode-center-primary">
            <Video size={14} />
          </span>
          <span className="video-panel-mode-center-secondary">
            <ArrowRight size={14} />
          </span>
        </span>
        <span className="video-panel-mode-slot video-panel-mode-slot-right">
          <Video size={14} />
        </span>
      </span>
    </button>
  );
}

interface RepeatToggleProps {
  repeat: boolean;
  onChange: (repeat: boolean) => void;
  compact?: boolean;
  className?: string;
  testId?: string;
}

/** Repeat the current clip until turned off; shares the toggle chrome. */
export function RepeatToggle({ repeat, onChange, compact = false, className, testId }: RepeatToggleProps) {
  return (
    <button
      type="button"
      className={[
        'video-panel-mode-toggle',
        'playback-repeat-toggle',
        repeat ? 'is-active' : '',
        compact ? 'is-compact' : '',
        className ?? '',
      ].join(' ').replace(/\s+/g, ' ').trim()}
      aria-pressed={repeat}
      aria-label={repeat ? 'Stop repeating this clip' : 'Repeat this clip'}
      title={repeat ? 'Repeating the current clip' : 'Repeat the current clip'}
      onClick={() => onChange(!repeat)}
      data-testid={testId}
    >
      <Repeat1 size={14} />
    </button>
  );
}
