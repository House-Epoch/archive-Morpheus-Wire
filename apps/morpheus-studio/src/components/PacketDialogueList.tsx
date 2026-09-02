import { displayName } from '../lib/entityDisplayNames';
import { humanizeStoryText } from '../lib/humanizeStoryText';
import { formatPacketValue } from '../lib/storyAtomPackets';
import type { StoryAtomPacketRecord } from '../types';

function dialogueLineText(row: StoryAtomPacketRecord, names?: Record<string, string>): string {
  const strings = row.strings || {};
  return humanizeStoryText(
    formatPacketValue(strings.text)
      || formatPacketValue(strings.line)
      || formatPacketValue(strings.dialogue),
    names,
  );
}

function dialogueSpeaker(row: StoryAtomPacketRecord, names?: Record<string, string>): string {
  const raw = formatPacketValue(row.strings?.speaker)
    || formatPacketValue(row.strings?.character)
    || '';
  if (!raw) return 'Dialogue';
  return displayName(raw, names);
}

/** The parenthetical a script would print: delivery first, then tone. */
function dialogueParenthetical(row: StoryAtomPacketRecord): string {
  const strings = row.strings || {};
  const delivery = formatPacketValue(strings.delivery) || formatPacketValue(strings.performance);
  const tone = formatPacketValue(strings.tone);
  const mode = formatPacketValue(strings.mode).toLowerCase();
  const parts = [delivery, tone && tone !== delivery ? tone : ''].filter(Boolean);
  if (mode && !['quoted', 'spoken', ''].includes(mode)) parts.push(mode);
  return parts.join(', ');
}

/**
 * Lines as a script prints them: SPEAKER, an optional (parenthetical), the
 * line. The speech-tag ids stay on the element as data for tests and tools,
 * not on the page.
 */
export function PacketDialogueList({
  title = 'Dialogue',
  rows,
  names,
  chrEventId,
  compact = false,
}: {
  title?: string;
  rows?: StoryAtomPacketRecord[] | null;
  names?: Record<string, string>;
  chrEventId?: string;
  compact?: boolean;
}) {
  const lines = (rows || [])
    .map((row) => ({
      row,
      text: dialogueLineText(row, names),
      speaker: dialogueSpeaker(row, names),
      parenthetical: dialogueParenthetical(row),
    }))
    .filter((line) => line.text);

  if (!lines.length) return null;

  return (
    <section
      className={`packet-group packet-dialogue-group${compact ? ' packet-dialogue-group--compact' : ''}`}
      data-testid="packet-group-dialogue"
      data-chr-event={chrEventId || ''}
    >
      {!compact ? (
        <div className="packet-dialogue-head">
          <h3 className="packet-group-title">{title}</h3>
        </div>
      ) : null}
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
                {line.parenthetical ? (
                  <span className="packet-dialogue-parenthetical">({line.parenthetical})</span>
                ) : null}
              </div>
              <div className="packet-dialogue-copy">
                <p className="packet-dialogue-text">{line.text}</p>
                {line.row.replaces ? (
                  <p className="packet-replaces">Rewords {humanizeStoryText(String(line.row.replaces), names)}</p>
                ) : null}
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
