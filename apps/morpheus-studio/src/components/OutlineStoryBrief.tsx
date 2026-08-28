import { useMorpheusStore } from '../store';
import type { OutlineDialogueLine, OutlineMoment } from '../types';

/**
 * The Outline, rendered straight from Story Atom's own fields.
 *
 * Every block here is a socket: it names one place in the graph and shows what
 * is there. Nothing on this surface re-words, re-orders or re-derives what the
 * writer produced — the sentences are the ones Story Atom wrote, with names in
 * place of machine ids because it ships that form itself.
 *
 * A socket that resolved to nothing is *not* hidden. Quietly dropping empty
 * fields is how a surface ends up looking finished while missing half the
 * story, so a gap is drawn as a gap.
 */

function value<T>(sockets: Record<string, unknown>, id: string, fallback: T): T {
  const found = sockets[id];
  return (found === undefined || found === null ? fallback : found) as T;
}

function MomentDialogue({ lines }: { lines: OutlineDialogueLine[] | undefined }) {
  const spoken = (lines || []).filter((row) => String(row.text || '').trim());
  if (!spoken.length) return null;
  return (
    <ul className="story-brief-moment-dialogue" data-testid="outline-moment-dialogue">
      {spoken.map((row, index) => (
        <li key={row.id || `${row.speaker}-${index}`}>
          {row.speaker ? <strong>{row.speaker}: </strong> : null}
          {row.text}
        </li>
      ))}
    </ul>
  );
}

export function OutlineStoryBrief() {
  const { outlineSockets } = useMorpheusStore();

  if (!outlineSockets?.ready) return null;

  const v = outlineSockets.values;
  const labels = outlineSockets.labels ?? {};
  const label = (id: string, fallback: string) => labels[id] || fallback;

  const moments = value<OutlineMoment[]>(v, 'outline.items', []);

  return (
    <div className="story-brief" data-testid="outline-story-brief">
      {moments.length ? (
        <section className="story-brief-block">
          <h3 className="story-brief-heading">{label('outline.items', 'Moments')}</h3>
          <ol className="story-brief-moments">
            {moments.map((moment, index) => (
              <li key={moment.id || index}>
                <span className="story-brief-moment-index">{moment.lane_seq ?? index + 1}</span>
                <span className="story-brief-moment-line">{moment.line}</span>
                {moment.participants?.length ? (
                  <span className="story-brief-moment-cast">{moment.participants.join(' · ')}</span>
                ) : null}
                <MomentDialogue lines={moment.dialogueLines} />
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {outlineSockets.unresolved?.length ? (
        <p className="story-brief-gap" data-testid="outline-story-brief-gaps">
          Some parts of this outline have not been written yet:{' '}
          {outlineSockets.unresolved
            .map((id) => labels[id] || id.split('.').pop() || id)
            .join(', ')}
          .
        </p>
      ) : null}
    </div>
  );
}
