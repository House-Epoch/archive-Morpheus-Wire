/**
 * NarrativeSwimlane — horizontal lanes showing narrative profile beats.
 * Each beat is a colored block spanning story_pct_start → story_pct_end.
 */
import type { NarrativeProfileBeat } from '../../../types/electron';
import { cn } from '../../../lib/utils';

interface NarrativeSwimlaneProps {
  beats: NarrativeProfileBeat[];
}

const BEAT_COLORS: Record<string, string> = {
  setup: 'bg-blue-500/20 border-blue-500/40 text-blue-400',
  catalyst: 'bg-amber-500/20 border-amber-500/40 text-amber-400',
  midpoint: 'bg-purple-500/20 border-purple-500/40 text-purple-400',
  climax: 'bg-red-500/20 border-red-500/40 text-red-400',
  resolution: 'bg-green-500/20 border-green-500/40 text-green-400',
};

export function NarrativeSwimlane({ beats }: NarrativeSwimlaneProps) {
  if (beats.length === 0) {
    return (
      <div className="text-sm text-text-muted py-4 text-center">
        No narrative profile data. Run the narrative engine to generate story structure.
      </div>
    );
  }

  return (
    <div className="space-y-1">
      <div className="relative h-12 bg-bg-tertiary rounded-lg overflow-hidden">
        {beats.map((beat, i) => {
          const start = (beat.story_pct_start ?? 0) * 100;
          const end = (beat.story_pct_end ?? 1) * 100;
          const width = Math.max(end - start, 2);
          const colors = BEAT_COLORS[beat.field_name] ?? 'bg-gray-500/20 border-gray-500/40 text-gray-400';

          return (
            <div
              key={i}
              className={cn(
                'absolute top-1 bottom-1 border rounded flex items-center justify-center px-1',
                colors,
              )}
              style={{ left: `${start}%`, width: `${width}%` }}
              title={`${beat.field_label ?? beat.field_name}: ${beat.field_value?.slice(0, 80) ?? ''}`}
            >
              <span className="text-[10px] font-medium truncate">
                {beat.field_label ?? beat.field_name}
              </span>
            </div>
          );
        })}
      </div>
      {/* Legend */}
      <div className="flex gap-3 text-[10px] text-text-muted">
        {Object.keys(BEAT_COLORS).map((name) => (
          <span key={name} className="flex items-center gap-1">
            <span className={cn('w-2 h-2 rounded-sm', BEAT_COLORS[name].split(' ')[0])} />
            {name}
          </span>
        ))}
      </div>
    </div>
  );
}
