import {
  formatPacketValue,
  humanizePacketKey,
  packetRecordEntries,
  packetRecordTitle,
} from '../lib/storyAtomPackets';
import type { StoryAtomPacketGap, StoryAtomPacketRecord } from '../types';

export function PacketFields({ strings }: { strings?: Record<string, unknown> }) {
  const entries = Object.entries(strings || {})
    .map(([key, value]) => [key, formatPacketValue(value)] as [string, string])
    .filter(([, value]) => Boolean(value));
  if (!entries.length) return null;
  return (
    <div className="packet-fields">
      {entries.map(([key, value]) => (
        <div key={key} className="story-brief-field">
          <span className="story-brief-field-label">{humanizePacketKey(key)}</span>
          <p className="story-brief-field-text">{value}</p>
        </div>
      ))}
    </div>
  );
}

export function PacketPlain({ value }: { value?: Record<string, unknown> | string | null }) {
  if (!value) return null;
  if (typeof value === 'string') {
    const text = value.trim();
    return text ? <p className="story-brief-field-text">{text}</p> : null;
  }
  return <PacketFields strings={value} />;
}

export function PacketRecordCard({
  row,
  fallback = 'Record',
}: {
  row: StoryAtomPacketRecord;
  fallback?: string;
}) {
  const title = packetRecordTitle(row, fallback);
  const fields = packetRecordEntries(row);
  return (
    <article
      className={`packet-record${row.missing ? ' packet-record--missing' : ''}`}
      data-testid="packet-record"
      data-cid={row.cid || ''}
    >
      <header className="packet-record-head">
        {row.kind ? <span className="packet-kind">{row.kind}</span> : null}
        <h4 className="packet-record-title">{title}</h4>
        {row.missing ? <span className="packet-missing">missing</span> : null}
      </header>
      {row.replaces ? (
        <p className="packet-replaces">Rewords {String(row.replaces)}</p>
      ) : null}
      {fields.length ? <PacketFields strings={row.strings} /> : null}
      {(row.progression || []).map((phase, index) => {
        const text = String(phase.text || '').trim();
        if (!text) return null;
        return (
          <p key={`${phase.from_chr || ''}-${index}`} className="story-brief-field-text">
            {phase.from_chr && phase.to_chr
              ? `${phase.from_chr} → ${phase.to_chr}: ${text}`
              : text}
          </p>
        );
      })}
    </article>
  );
}

export function PacketRecordList({
  title,
  rows,
}: {
  title: string;
  rows?: StoryAtomPacketRecord[] | null;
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
          />
        ))}
      </div>
    </section>
  );
}

export function PacketGaps({ gaps }: { gaps?: StoryAtomPacketGap[] | null }) {
  if (!gaps?.length) return null;
  return (
    <section className="packet-group packet-group--gaps" data-testid="packet-gaps">
      <h3 className="packet-group-title">Gaps</h3>
      <ul className="packet-gap-list">
        {gaps.map((gap, index) => (
          <li key={`${gap.cid || 'gap'}-${index}`}>
            <strong>{gap.cid || 'gap'}</strong>
            {gap.what ? <span>{gap.what}</span> : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
