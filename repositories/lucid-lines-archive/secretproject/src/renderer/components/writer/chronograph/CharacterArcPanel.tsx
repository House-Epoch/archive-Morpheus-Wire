/**
 * CharacterArcPanel — displays character arc trajectories.
 */
import type { CharacterArc } from '../../../types/electron';
import { cn } from '../../../lib/utils';

interface CharacterArcPanelProps {
  arcs: CharacterArc[];
}

const ARC_TYPE_COLORS: Record<string, string> = {
  growth: 'text-green-400',
  fall: 'text-red-400',
  static: 'text-gray-400',
  cyclical: 'text-purple-400',
};

export function CharacterArcPanel({ arcs }: CharacterArcPanelProps) {
  if (arcs.length === 0) {
    return (
      <div className="text-sm text-text-muted py-4 text-center">
        No character arc data available.
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {arcs.slice(0, 10).map((arc, i) => {
        const trajectory = arc.trajectory ?? 0;
        const barWidth = Math.abs(trajectory) * 50;
        const isPositive = trajectory >= 0;

        return (
          <div key={i} className="flex items-center gap-3 text-xs">
            <span className="w-28 truncate text-text-primary font-medium" title={arc.entity_name}>
              {arc.entity_name}
            </span>
            <span className={cn('w-14 text-center', ARC_TYPE_COLORS[arc.arc_type ?? 'static'] ?? 'text-gray-400')}>
              {arc.arc_type ?? '?'}
            </span>
            {/* Trajectory bar */}
            <div className="flex-1 flex items-center">
              <div className="w-full h-3 bg-bg-tertiary rounded-full relative overflow-hidden">
                <div className="absolute top-0 bottom-0 left-1/2 w-px bg-text-muted/20" />
                <div
                  className={cn(
                    'absolute top-0.5 bottom-0.5 rounded-full',
                    isPositive ? 'bg-green-500/60 left-1/2' : 'bg-red-500/60 right-1/2',
                  )}
                  style={{ width: `${barWidth}%` }}
                />
              </div>
            </div>
            <span className="w-10 text-right text-text-muted">
              {trajectory > 0 ? '+' : ''}{trajectory.toFixed(1)}
            </span>
          </div>
        );
      })}
    </div>
  );
}
