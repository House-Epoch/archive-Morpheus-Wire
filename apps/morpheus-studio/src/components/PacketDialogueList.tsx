import { displayName } from '../lib/entityDisplayNames';
import { formatPacketValue } from '../lib/storyAtomPackets';
import type { StoryAtomPacketRecord } from '../types';

function dialogueLineText(row: StoryAtomPacketRecord): string {
  const strings = row.strings || {};
  return (
    formatPacketValue(strings.text)
    || formatPacketValue(strings.line)
    || formatPacketValue(strings.dialogue)
  );
}

function dialogueSpeaker(row: StoryAtomPacketRecord, names?: Record<string, string>): string {
  const raw = formatPacketValue(row.strings?.speaker)
    || formatPacketValue(row.strings?.character)
    || '';
  if (!raw) return 'Dialogue';
  return displayName(raw, names);
}

function dialogueMeta(row: StoryAtomPacketRecord): string[] {
  const strings = row.strings || {};
  return ['mode', 'tone', 'delivery', 'performance']
    .map((key) => {
      const value = formatPacketValue(strings[key]);
      return value ? `${key}: ${value}` : '';
    })
    .filter(Boolean);
}

export function PacketDialogueList({
  title = 'Dialogue',
  rows,
  names,
  chrEventId,
}: {
  title?: string;
  rows?: StoryAtomPacketRecord[] | null;
  names?: Record<string, string>;
  chrEventId?: string;
}) {
  const lines = (rows || [])
    .map((row) => ({
      row,
      text: dialogueLineText(row),
      speaker: dialogueSpeaker(row, names),
      meta: dialogueMeta(row),
    }))
    .filter((line) => line.text);

  if (!lines.length) return null;

  return (
    <section className="packet-group packet-dialogue-group" data-testid="packet-group-dialogue">
      <div className="packet-dialogue-head">
        <h3 className="packet-group-title">{title}</h3>
        {chrEventId ? (
          <span className="packet-chr-event" data-testid="packet-chr-event">
            {chrEventId}
          </span>
        ) : null}
      </div>
      <div className="packet-dialogue-block" data-testid="packet-dialogue-block">
        <div className="packet-dialogue-lines">
          {lines.map((line, index) => (
            <article
              key={line.row.cid || `${line.speaker}-${index}`}
              className="packet-dialogue-line"
              data-testid="packet-dialogue-line"
              data-cid={line.row.cid || ''}
              data-kind={line.row.kind || ''}
            >
              <div className="packet-dialogue-speaker-edge">
                <span className="packet-dialogue-speaker">{line.speaker}</span>
                {line.row.kind ? <span className="packet-kind">{line.row.kind}</span> : null}
                {line.row.cid ? <span className="packet-dialogue-id">{line.row.cid}</span> : null}
              </div>
              <div className="packet-dialogue-copy">
                <p className="packet-dialogue-text">{line.text}</p>
                {line.row.replaces ? (
                  <p className="packet-replaces">Rewords {String(line.row.replaces)}</p>
                ) : null}
                {line.meta.length ? (
                  <p className="packet-dialogue-meta">{line.meta.join(' · ')}</p>
                ) : null}
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
