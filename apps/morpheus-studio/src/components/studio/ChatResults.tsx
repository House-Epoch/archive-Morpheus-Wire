import type { MouseEvent } from 'react';
import { Play } from 'lucide-react';
import { useMorpheusStore } from '../../store';
import type { SelectedItem, StudioView } from '../../types';
import { clock, momentSeconds, timelineMoments, type ResultKind } from './studioMedia';

/** The media a finished stage produced, shown under its line in the chat. Shift-click points at it. */
export function ChatResults({ kind, studio }: { kind: ResultKind; studio: StudioView }) {
  const selected = useMorpheusStore((s) => s.selectedItems);
  const toggle = useMorpheusStore((s) => s.toggleItemSelection);
  const pointed = (id: string) => (Array.isArray(selected) && selected.some((i) => i.id === id) ? ' is-pointed' : '');
  const point = (item: SelectedItem) => (e: MouseEvent) => { if (e.shiftKey) { e.preventDefault(); toggle(item, true); } };

  if (kind === 'world') {
    const cards = [
      ...studio.cast.map((e) => ({ e, type: 'cast' as const })),
      ...studio.locations.map((e) => ({ e, type: 'location' as const })),
    ].filter(({ e }) => e.imageUrl).slice(0, 6);
    if (!cards.length) return null;
    return (
      <div className="studio-results is-cards">
        {cards.map(({ e, type }) => (
          <button key={e.id} type="button" className={`studio-result-card${pointed(e.id)}`} onClick={point({ type, id: e.id, name: e.name })}
            title="Shift-click to point the director at this">
            <img src={e.imageUrl ?? ''} alt={e.name} className={type === 'location' ? 'is-wide' : ''} />
            <span><b>{e.name}</b><small className={e.source === 'Your photo' ? 'is-yours' : ''}>{e.source}</small></span>
          </button>
        ))}
      </div>
    );
  }

  const moments = timelineMoments(studio);
  const seconds = momentSeconds(studio, moments);
  const starts = seconds.map((_, i) => seconds.slice(0, i).reduce((a, b) => a + b, 0));

  if (kind === 'film') {
    const poster = moments.find((m) => m.frameUrl)?.frameUrl;
    if (!studio.finalCut || !poster) return null;
    return (
      <div className="studio-results">
        <div className="studio-result-film">
          <img src={poster} alt="" />
          <span><Play size={16} aria-hidden="true" />{studio.finalCut.name} · {clock(studio.finalCut.durationSec ?? 0)} — open Video to watch</span>
        </div>
      </div>
    );
  }

  const shots = moments.map((m, i) => ({ m, t: starts[i] }))
    .filter(({ m }) => (kind === 'clips' ? m.clipUrl : m.frameUrl)).slice(0, 6);
  if (!shots.length) return null;
  return (
    <div className="studio-results is-frames">
      {shots.map(({ m, t }) => {
        const id = kind === 'clips' ? `clip:${m.id}` : `frame:${m.id}`;
        return (
          <button key={id} type="button" className="studio-result-frame" onClick={point({ type: kind === 'clips' ? 'frame' : 'storyboard', id, name: `${kind === 'clips' ? 'Clip' : 'Frame'} ${m.seq}` })}
            title="Shift-click to point the director at this">
            <img src={m.frameUrl ?? ''} alt={`Moment ${m.seq}`} className={pointed(id)} />
            <span>{clock(t)}{kind === 'clips' ? ' · clip' : ''}</span>
          </button>
        );
      })}
    </div>
  );
}
