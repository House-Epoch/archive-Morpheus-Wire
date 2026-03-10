/**
 * PanelCard — single panel/beat card in the storyboard grid.
 */
import { cn } from '../../lib/utils';
import type { PointRow } from '../../types/electron';

interface PanelCardProps {
  point: PointRow;
  selected?: boolean;
  onClick?: () => void;
}

export function PanelCard({ point, selected, onClick }: PanelCardProps) {
  const hasContent = point.content_visual || point.content_dialogue || point.content_action;

  return (
    <div
      onClick={onClick}
      className={cn(
        'border rounded-lg overflow-hidden cursor-pointer transition-all hover:border-accent/40',
        selected ? 'border-accent ring-1 ring-accent/20' : 'border-border',
        point.signaled && 'border-yellow-500/40',
      )}
    >
      {/* Visual area */}
      <div className="aspect-video bg-bg-tertiary flex items-center justify-center relative">
        {point.content_visual ? (
          <p className="text-[10px] text-text-muted p-2 line-clamp-4 leading-relaxed">
            {point.content_visual}
          </p>
        ) : (
          <span className="text-text-muted/30 text-2xl">&#9633;</span>
        )}
        {point.signaled ? (
          <span className="absolute top-1 right-1 text-yellow-400 text-[10px]">&#9733;</span>
        ) : null}
      </div>

      {/* Info bar */}
      <div className="px-2 py-1.5 bg-bg-secondary border-t border-border">
        <p className="text-[10px] font-medium text-text-primary truncate">{point.title}</p>
        <div className="flex items-center gap-1 mt-0.5">
          <span className="text-[9px] text-text-muted capitalize">{point.tier}</span>
          {hasContent && (
            <span className="w-1.5 h-1.5 rounded-full bg-accent/60 ml-auto" title="Has content" />
          )}
        </div>
      </div>
    </div>
  );
}
