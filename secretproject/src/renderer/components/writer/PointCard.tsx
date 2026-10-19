import { Card } from '../shared/Card';
import { Tag } from '../shared/Tag';
import { cn } from '../../lib/utils';

interface PointCardProps {
  id: string;
  title: string;
  tier: string;
  summary?: string | null;
  signaled?: boolean;
  narrativeThread?: string | null;
  onClick?: () => void;
}

const TIER_COLORS: Record<string, 'green' | 'blue' | 'purple' | 'yellow' | 'red'> = {
  series: 'red',
  season: 'purple',
  episode: 'blue',
  scene: 'green',
  beat: 'yellow',
  film: 'red',
  act: 'purple',
  book: 'red',
  chapter: 'purple',
  section: 'blue',
  volume: 'red',
  issue: 'purple',
  page: 'blue',
  panel: 'yellow',
};

export function PointCard({ title, tier, summary, signaled, narrativeThread, onClick }: PointCardProps) {
  return (
    <Card
      className={cn(
        'cursor-pointer hover:border-accent/40 transition-colors',
        signaled && 'border-yellow-500/50',
      )}
      onClick={onClick}
    >
      <div className="flex items-center gap-2 mb-2">
        <Tag label={tier} color={TIER_COLORS[tier] ?? 'green'} />
        {signaled && <span className="text-yellow-400 text-xs" title="Signaled">&#9733;</span>}
        {narrativeThread && (
          <span className="text-xs text-text-muted truncate">{narrativeThread}</span>
        )}
      </div>
      <h3 className="text-sm font-semibold text-text-primary mb-1">{title || 'Untitled'}</h3>
      {summary && (
        <p className="text-xs text-text-muted leading-relaxed line-clamp-3">{summary}</p>
      )}
    </Card>
  );
}
