import { useState, useEffect } from 'react';
import type { TimelineCard } from '../../lib/lucidboard-types';
import { getPointReferences } from '../../lib/api';
import type { PointReference } from '../../lib/api';
import { ImageIcon, User, Loader2, AlertCircle } from 'lucide-react';

const MAX_REFS = 6;

interface ReferencePanelProps {
  card: TimelineCard;
  sourceId?: string;
}

/**
 * ReferencePanel — shown in Build mode instead of ContinuityTable.
 * Displays entity portrait images that will be sent as image_input to nano-banana-2,
 * plus the draft image (if exists) that serves as the primary reference.
 */
export function ReferencePanel({ card, sourceId }: ReferencePanelProps) {
  const [refs, setRefs] = useState<PointReference[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadRefs() {
      if (!card.pointId) return;
      setLoading(true);
      setError(null);

      try {
        const data = await getPointReferences(card.pointId);
        if (!cancelled) setRefs(data);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load references');
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    loadRefs();
    return () => { cancelled = true; };
  }, [card.pointId]);

  const hasDraft = !!card.imageUrl;
  const refsWithImages = refs.filter(r => r.imageUrl);
  const refsWithoutImages = refs.filter(r => !r.imageUrl);
  const usedSlots = (hasDraft ? 1 : 0) + refsWithImages.length;

  return (
    <div className="p-3 space-y-3">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-primary">
            Build References
          </span>
          <span className="text-[10px] text-zinc-500">
            nano-banana-2 image_input
          </span>
        </div>
        <span className="text-[10px] text-zinc-500">
          {Math.min(usedSlots, MAX_REFS)} / {MAX_REFS} max
        </span>
      </div>

      {/* Draft image — primary reference */}
      <div className="space-y-1.5">
        <div className="flex items-center gap-1.5 text-[10px] text-zinc-400 uppercase tracking-wider font-medium">
          <ImageIcon className="h-3 w-3" />
          Draft Image {hasDraft ? '(primary ref)' : '(none)'}
        </div>
        {hasDraft ? (
          <div className="relative rounded-lg overflow-hidden border border-primary/30 bg-primary/5">
            <img
              src={card.imageUrl ?? ''}
              alt="Draft reference"
              className="w-full aspect-video object-cover"
            />
            <div className="absolute top-1 left-1 px-1.5 py-0.5 bg-primary/80 rounded text-[9px] text-white font-medium">
              img[0]
            </div>
          </div>
        ) : (
          <div className="rounded-lg border border-dashed border-zinc-700 bg-zinc-900/50 p-4 flex flex-col items-center gap-1.5">
            <ImageIcon className="h-5 w-5 text-zinc-600" />
            <p className="text-[10px] text-zinc-500">No draft image — generate in Draft mode first</p>
          </div>
        )}
      </div>

      {/* Entity portraits */}
      <div className="space-y-1.5">
        <div className="flex items-center gap-1.5 text-[10px] text-zinc-400 uppercase tracking-wider font-medium">
          <User className="h-3 w-3" />
          Entity Portraits ({refs.length})
        </div>

        {loading && (
          <div className="flex items-center gap-2 py-4 justify-center">
            <Loader2 className="h-4 w-4 animate-spin text-zinc-500" />
            <span className="text-xs text-zinc-500">Loading entity refs...</span>
          </div>
        )}

        {error && (
          <div className="flex items-center gap-2 py-2 text-red-400">
            <AlertCircle className="h-3.5 w-3.5" />
            <span className="text-xs">{error}</span>
          </div>
        )}

        {!loading && !error && refs.length === 0 && (
          <div className="rounded-lg border border-dashed border-zinc-700 bg-zinc-900/50 p-4 flex flex-col items-center gap-1.5">
            <User className="h-5 w-5 text-zinc-600" />
            <p className="text-[10px] text-zinc-500">No entities found for this beat</p>
          </div>
        )}

        {/* Entities WITH images */}
        {!loading && refsWithImages.map((ref, idx) => {
          const slotIndex = hasDraft ? idx + 1 : idx;

          return (
            <div key={ref.entityId} className={`flex items-start gap-2 p-2 rounded-lg border ${
              slotIndex < MAX_REFS
                ? 'bg-primary/5 border-primary/20'
                : 'bg-zinc-900/50 border-zinc-800 opacity-50'
            }`}>
              <div className="relative shrink-0 w-12 h-12 rounded-md overflow-hidden border border-zinc-700">
                <img
                  src={ref.imageUrl!}
                  alt={ref.name}
                  className="w-full h-full object-cover"
                />
                {slotIndex < MAX_REFS && (
                  <div className="absolute bottom-0 right-0 px-1 py-0.5 bg-green-500/80 rounded-tl text-[8px] text-white font-medium">
                    img[{slotIndex}]
                  </div>
                )}
              </div>
              <div className="flex-1 min-w-0">
                <span className="px-2 py-1 rounded bg-orange-500/10 border border-orange-500/20 text-[10px] font-medium text-orange-300">{ref.name}</span>
                <p className="text-[10px] text-zinc-500 mt-0.5">
                  {ref.source === 'key_reference' ? 'Key reference' : 'Generated portrait'}
                </p>
                {slotIndex >= MAX_REFS && (
                  <p className="text-[9px] text-amber-500 mt-0.5">
                    Exceeds {MAX_REFS}-image limit — will not be included
                  </p>
                )}
              </div>
            </div>
          );
        })}

        {/* Entities WITHOUT images */}
        {!loading && refsWithoutImages.map((ref) => (
          <div key={ref.entityId} className="flex items-start gap-2 p-2 rounded-lg bg-zinc-900/50 border border-zinc-800">
            <div className="shrink-0 w-12 h-12 rounded-md overflow-hidden border border-dashed border-zinc-700 bg-zinc-800 flex items-center justify-center">
              <User className="h-4 w-4 text-zinc-600" />
            </div>
            <div className="flex-1 min-w-0">
              <span className="px-2 py-1 rounded bg-orange-500/10 border border-orange-500/20 text-[10px] font-medium text-orange-300">
                {ref.name}
              </span>
              <p className="text-[10px] text-zinc-500 mt-0.5">
                No portrait — generate one in World view
              </p>
            </div>
          </div>
        ))}
      </div>

      {/* Summary */}
      {!loading && (
        <div className="rounded-lg bg-zinc-900/50 border border-zinc-800 p-2.5">
          <p className="text-[10px] text-zinc-400">
            <span className="text-primary font-medium">Build</span> will send{' '}
            {Math.min(usedSlots, MAX_REFS)} reference image{usedSlots !== 1 ? 's' : ''}{' '}
            to <span className="text-zinc-300">nano-banana-2</span> with your scene prompt.
            {usedSlots === 0 && (
              <span className="text-amber-400"> No references available — will fall back to PImage.</span>
            )}
          </p>
        </div>
      )}
    </div>
  );
}
