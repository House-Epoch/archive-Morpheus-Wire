import { useMorpheusStore } from '../store';
import type { OutlineDialogueLine, OutlineMoment, OutlineNarrative, OutlineTheme } from '../types';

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

function Field({ label, text }: { label: string; text: string }) {
  if (!text) return null;
  return (
    <div className="story-brief-field">
      <span className="story-brief-field-label">{label}</span>
      <p className="story-brief-field-text">{text}</p>
    </div>
  );
}

export function OutlineStoryBrief() {
  const { outlineSockets } = useMorpheusStore();

  if (!outlineSockets?.ready) return null;

  const v = outlineSockets.values;
  const labels = outlineSockets.labels ?? {};
  const label = (id: string, fallback: string) => labels[id] || fallback;

  const premise = value(v, 'outline.synopsis.premise', '');
  const follows = value(v, 'outline.synopsis.follows', '');
  const turnsOn = value(v, 'outline.synopsis.turnsOn', '');
  const changes = value(v, 'outline.synopsis.changes', '');
  const costs = value(v, 'outline.synopsis.costs', '');
  const endsOn = value(v, 'outline.synopsis.endsOn', '');

  const castCount = value(v, 'outline.counts.cast', 0);
  const propCount = value(v, 'outline.counts.props', 0);
  const locationCount = value(v, 'outline.counts.locations', 0);

  const narratives = value<OutlineNarrative[]>(v, 'outline.narratives', []);
  const themes = value<OutlineTheme[]>(v, 'outline.themes', []);
  const register = value(v, 'outline.aesthetic.register', '');
  const moments = value<OutlineMoment[]>(v, 'outline.items', []);

  return (
    <div className="story-brief" data-testid="outline-story-brief">
      <section className="story-brief-block" data-testid="outline-synopsis">
        <h3 className="story-brief-heading">Synopsis</h3>
        {premise ? (
          <p className="story-brief-premise">{premise}</p>
        ) : (
          <p className="story-brief-gap">Synopsis has not been written yet.</p>
        )}
        <div className="story-brief-fields">
          <Field label={label('outline.synopsis.follows', 'Who we follow')} text={follows} />
          <Field label={label('outline.synopsis.turnsOn', 'What it turns on')} text={turnsOn} />
          <Field label={label('outline.synopsis.changes', 'What changes')} text={changes} />
          <Field label={label('outline.synopsis.costs', 'What it costs')} text={costs} />
          <Field label={label('outline.synopsis.endsOn', 'How it ends')} text={endsOn} />
        </div>
      </section>

      <section className="story-brief-counts" aria-label="What is in this story">
        {[
          { label: 'Cast', count: castCount },
          { label: 'Props', count: propCount },
          { label: 'Locations', count: locationCount },
        ].map((item) => (
          <div key={item.label} className="story-brief-count">
            <strong>{item.count}</strong>
            <span>{item.label}</span>
          </div>
        ))}
      </section>

      {themes.length ? (
        <section className="story-brief-block">
          <h3 className="story-brief-heading">{label('outline.themes', 'What it is about')}</h3>
          <ul className="story-brief-themes">
            {themes.map((theme) => (
              <li key={theme.id}>
                <strong>{theme.name}</strong>
                {theme.statement ? <p>{theme.statement}</p> : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {narratives.length ? (
        <section className="story-brief-block">
          <h3 className="story-brief-heading">{label('outline.narratives', 'Story threads')}</h3>
          <ul className="story-brief-threads">
            {narratives.map((thread) => (
              <li key={thread.id}>
                <strong>{thread.title}</strong>
                {thread.spine ? <p>{thread.spine}</p> : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {register ? (
        <section className="story-brief-block">
          <h3 className="story-brief-heading">{label('outline.aesthetic.register', 'How it should look')}</h3>
          <p className="story-brief-field-text">{register}</p>
        </section>
      ) : null}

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
