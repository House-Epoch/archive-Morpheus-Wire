import { humanizeStoryText } from '../lib/humanizeStoryText';
import {
  formatPacketValue,
  humanizePacketKey,
  packetRecordEntries,
  packetRecordTitle,
} from '../lib/storyAtomPackets';
import type { StoryAtomPacketGap, StoryAtomPacketRecord } from '../types';

/**
 * Story Atom packet fields, rendered for a reader.
 *
 * Every value is the authored string; the only transformation is that graph
 * ids inside prose become the names the user gave those entities
 * (`humanizeStoryText`), and machine bookkeeping keys that mean nothing to a
 * director (`grain`, `extent`, `lane_seq`, `cid`, tag maps) are not printed.
 */

const HIDDEN_KEYS = new Set([
  'cid',
  'tags',
  'grain',
  'extent',
  'lane',
  'lane_seq',
  'run',
  'guid',
  'wave',
  'authored_by',
  'cast_id',
  'chr_id',
  'evt_id',
  'container_id',
  'delivery_order',
  'edges',
]);

export function PacketFields({
  strings,
  names,
  hide = HIDDEN_KEYS,
}: {
  strings?: Record<string, unknown>;
  names?: Record<string, string>;
  hide?: Set<string>;
}) {
  const entries = Object.entries(strings || {})
    .filter(([key]) => !hide.has(key))
    .map(([key, value]) => [key, humanizeStoryText(formatPacketValue(value), names)] as [string, string])
    .filter(([, value]) => Boolean(value));
  if (!entries.length) return null;
  return (
    <dl className="packet-fields">
      {entries.map(([key, value]) => (
        <div key={key} className="story-brief-field">
          <dt className="story-brief-field-label">{humanizePacketKey(key)}</dt>
          <dd className="story-brief-field-text">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function PacketPlain({
  value,
  names,
}: {
  value?: Record<string, unknown> | string | null;
  names?: Record<string, string>;
}) {
  if (!value) return null;
  if (typeof value === 'string') {
    const text = humanizeStoryText(value, names);
    return text ? <p className="story-brief-field-text">{text}</p> : null;
  }
  return <PacketFields strings={value} names={names} />;
}

export function PacketRecordCard({
  row,
  fallback = 'Record',
  names,
}: {
  row: StoryAtomPacketRecord;
  fallback?: string;
  names?: Record<string, string>;
}) {
  const title = humanizeStoryText(packetRecordTitle(row, fallback), names);
  const fields = packetRecordEntries(row);
  return (
    <article
      className={`packet-record${row.missing ? ' packet-record--missing' : ''}`}
      data-testid="packet-record"
      data-cid={row.cid || ''}
    >
      <header className="packet-record-head">
        <h4 className="packet-record-title">{title}</h4>
        {row.missing ? <span className="packet-missing">missing</span> : null}
      </header>
      {row.replaces ? (
        <p className="packet-replaces">Rewords {humanizeStoryText(String(row.replaces), names)}</p>
      ) : null}
      {fields.length ? <PacketFields strings={row.strings} names={names} /> : null}
      {(row.progression || []).map((phase, index) => {
        const text = humanizeStoryText(String(phase.text || '').trim(), names);
        if (!text) return null;
        const span =
          phase.from_chr && phase.to_chr
            ? humanizeStoryText(`${phase.from_chr} → ${phase.to_chr}`, names)
            : '';
        return (
          <p key={`${phase.from_chr || ''}-${index}`} className="packet-progression">
            {span ? <span className="packet-progression-span">{span}</span> : null}
            <span>{text}</span>
          </p>
        );
      })}
    </article>
  );
}

export function PacketRecordList({
  title,
  rows,
  names,
}: {
  title: string;
  rows?: StoryAtomPacketRecord[] | null;
  names?: Record<string, string>;
}) {
  if (!rows?.length) return null;
  return (
    <section className="packet-group" data-testid={`packet-group-${title.toLowerCase()}`}>
      <h3 className="packet-group-title">{title}</h3>
      <div className="packet-group-list">
        {rows.map((row, index) => (
          <PacketRecordCard
            key={row.cid || `${title}-${index}`}
            row={row}
            fallback={title}
            names={names}
          />
        ))}
      </div>
    </section>
  );
}

export function PacketGaps({ gaps, names }: { gaps?: StoryAtomPacketGap[] | null; names?: Record<string, string> }) {
  if (!gaps?.length) return null;
  return (
    <section className="packet-group packet-group--gaps" data-testid="packet-gaps">
      <h3 className="packet-group-title">Gaps</h3>
      <ul className="packet-gap-list">
        {gaps.map((gap, index) => (
          <li key={`${gap.cid || 'gap'}-${index}`}>
            <strong>{humanizeStoryText(gap.cid || 'gap', names)}</strong>
            {gap.what ? <span>{humanizeStoryText(gap.what, names)}</span> : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
