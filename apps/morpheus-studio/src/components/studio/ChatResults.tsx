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

  if (kind === 'style') {
    const url = studio.brief.moodboardUrl;
    if (!url) return null;
    return (
      <div className="studio-results is-cards">
        <button type="button" className={`studio-result-card is-board${pointed('style:moodboard')}`}
          onClick={point({ type: 'storyboard', id: 'style:moodboard', name: 'Style moodboard' })} title="Shift-click to point the director at this">
          <img src={url} alt="Style reference moodboard" className="is-wide" />
          <span><b>Style reference</b><small>Every later image borrows its palette, light and texture</small></span>
        </button>
      </div>
    );
  }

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

  const boards = (studio.boards ?? []).filter((b) => b.imageUrl);
  if (kind === 'frames' && boards.length) {
    return (
      <div className="studio-results is-cards">
        {boards.slice(0, 4).map((b) => {
          const id = `board:${b.id}`;
          return (
            <button key={b.id} type="button" className={`studio-result-card is-board${pointed(id)}`}
              onClick={point({ type: 'storyboard', id, name: `Board ${b.index}` })} title="Shift-click to point the director at this board">
              <img src={b.imageUrl ?? ''} alt={`Director Board ${b.index}`} className="is-wide" />
              <span><b>Board {String(b.index).padStart(2, '0')} · {b.place}</b><small>{clock(b.durationSec)} · {b.cells.length} shots</small></span>
            </button>
          );
        })}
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
