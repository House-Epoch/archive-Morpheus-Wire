import { displayName } from '../lib/entityDisplayNames';
import { humanizeStoryText, laneLabel } from '../lib/humanizeStoryText';
import { formatPacketValue, humanizePacketKey } from '../lib/storyAtomPackets';
import { useMorpheusStore } from '../store';
import type { OutlinePackageEvent, OutlinePackageSnapshot, StoryAtomPacketRecord } from '../types';
import { PacketDialogueList } from './PacketDialogueList';
import { PacketEntityPillRail } from './PacketEntityPillRail';
import { PacketGaps, PacketRecordList } from './PacketFields';

/**
 * The Outline, read like a treatment.
 *
 * Story Atom's outline packet is the authored truth and nothing here re-words
 * it. What changed from the raw packet dump: the synopsis leads with its
 * premise and lays the rest out as labelled paragraphs; each arc is a card
 * named for its character; the chronicle is grouped by timeline (lane) and
 * numbered the way the writer numbered it, with the line as the headline,
 * dialogue as script, and every graph id in prose replaced by the name the
 * user gave it. Ids stay on the elements as data attributes for tools and
 * tests; they are not on the page.
 */

const SYNOPSIS_ORDER = ['follows', 'turns_on', 'changes', 'costs', 'ends_on', 'not_this'];

/** Names from the packet's own tagged bodies, layered under the store's entities. */
function packetNames(
  events: OutlinePackageEvent[],
  base: Record<string, string>,
): Record<string, string> {
  const names: Record<string, string> = {};
  for (const event of events) {
    for (const row of [...(event.bodies || []), ...(event.props || []), ...(event.places || [])]) {
      const cid = String(row.cid || '').trim();
      const name = formatPacketValue(row.strings?.name);
      if (cid && name && !names[cid]) names[cid] = name;
    }
  }
  return { ...names, ...base };
}

function Synopsis({ rows, names }: { rows?: StoryAtomPacketRecord[] | null; names: Record<string, string> }) {
  const row = (rows || [])[0];
  if (!row) return null;
  const strings = row.strings || {};
  const premise = humanizeStoryText(formatPacketValue(strings.premise), names);
  const rest = SYNOPSIS_ORDER
    .map((key) => [key, humanizeStoryText(formatPacketValue(strings[key]), names)] as [string, string])
    .filter(([, value]) => Boolean(value));
  return (
    <section className="packet-synopsis" data-testid="packet-group-synopsis">
      {premise ? <p className="packet-synopsis-lead">{premise}</p> : null}
      {rest.length ? (
        <dl className="packet-definition-grid">
          {rest.map(([key, value]) => (
            <div key={key} className="packet-definition">
              <dt>{humanizePacketKey(key)}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </section>
  );
}

function ArcCard({ row, names }: { row: StoryAtomPacketRecord; names: Record<string, string> }) {
  const strings = row.strings || {};
  const castId = formatPacketValue(strings.cast_id);
  const name = castId ? displayName(castId, names) : humanizeStoryText(String(row.cid || 'Arc'), names);
  const shape = formatPacketValue(strings.shape);
  const from = humanizeStoryText(formatPacketValue(strings.from), names);
  const to = humanizeStoryText(formatPacketValue(strings.to), names);
  const cost = humanizeStoryText(formatPacketValue(strings.cost), names);
  const visible = humanizeStoryText(formatPacketValue(strings.visible), names);
  return (
    <article className="packet-arc" data-testid="packet-arc" data-cid={row.cid || ''}>
      <header className="packet-arc-head">
        <h4 className="packet-arc-name">{name}</h4>
        {shape ? <span className="packet-arc-shape">{shape}</span> : null}
      </header>
      {from || to ? (
        <div className="packet-arc-journey">
          {from ? <p><span className="packet-arc-label">From</span>{from}</p> : null}
          {to ? <p><span className="packet-arc-label">To</span>{to}</p> : null}
        </div>
      ) : null}
      {cost ? <p className="packet-arc-note"><span className="packet-arc-label">Cost</span>{cost}</p> : null}
      {visible ? <p className="packet-arc-note"><span className="packet-arc-label">Seen as</span>{visible}</p> : null}
      {(row.progression || []).length ? (
        <ol className="packet-arc-progression">
          {(row.progression || []).map((phase, index) => {
            const text = humanizeStoryText(String(phase.text || ''), names);
            if (!text) return null;
            const span = phase.from_chr && phase.to_chr
              ? humanizeStoryText(`${phase.from_chr} → ${phase.to_chr}`, names)
              : '';
            return (
              <li key={`${phase.from_chr || ''}-${index}`}>
                {span ? <span className="packet-progression-span">{span}</span> : null}
                <span>{text}</span>
              </li>
            );
          })}
        </ol>
      ) : null}
    </article>
  );
}

function EventCard({ event, names }: { event: OutlinePackageEvent; names: Record<string, string> }) {
  const chrId = String(event.cid || event.chr?.cid || '').trim();
  const strings = event.chr?.strings || {};
  const seq = formatPacketValue(strings.lane_seq);
  const line = humanizeStoryText(formatPacketValue(strings.line), names) || humanizeStoryText(chrId, names);
  const motion = (event.motion || []).filter((row) => Object.keys(row.strings || {}).length);
  return (
    <li className="packet-moment" data-testid="outline-package-event" data-cid={chrId}>
      <div className="packet-moment-index" aria-hidden="true">{seq || '·'}</div>
      <div className="packet-moment-body">
        <h4 className="packet-moment-line">{line}</h4>
        <PacketEntityPillRail
          bodies={event.bodies}
          props={event.props}
          places={event.places}
          names={names}
        />
        <PacketDialogueList rows={event.dialogue} names={names} chrEventId={chrId || undefined} compact />
        {motion.length ? (
          <details className="packet-technical">
            <summary>Motion · {motion.length}</summary>
            <ul className="packet-motion-list">
              {motion.map((row, index) => {
                const text = humanizeStoryText(
                  formatPacketValue(row.strings?.line)
                    || formatPacketValue(row.strings?.text)
                    || formatPacketValue(row.strings?.action)
                    || formatPacketValue(row.strings?.path),
                  names,
                );
                return text ? <li key={row.cid || index}>{text}</li> : null;
              })}
            </ul>
          </details>
        ) : null}
        <PacketGaps gaps={event.gaps} names={names} />
      </div>
    </li>
  );
}

export function OutlinePackageView({ packet }: { packet: OutlinePackageSnapshot }) {
  const entities = useMorpheusStore((state) => state.entities);
  const events = packet.events || [];
  const names = packetNames(
    events,
    Object.fromEntries(entities.map((entity) => [entity.id, entity.name || entity.id])),
  );

  // Group the chronicle by timeline, in the writer's lane order. A story told
  // in one time reads as a single numbered list; a flashback story gets one
  // heading per timeline with its relation ("prior") beside it.
  const byLane = new Map<string, OutlinePackageEvent[]>();
  for (const event of events) {
    const lane = formatPacketValue(event.chr?.strings?.lane) || '';
    if (!byLane.has(lane)) byLane.set(lane, []);
    byLane.get(lane)!.push(event);
  }
  const laneGroups = [...byLane.entries()].map(([lane, rows]) => ({
    lane,
    rows: [...rows].sort((a, b) => {
      const sa = Number(a.chr?.strings?.lane_seq ?? 0);
      const sb = Number(b.chr?.strings?.lane_seq ?? 0);
      return sa - sb;
    }),
    ...laneLabel(lane, packet.lanes),
  }));
  const multiLane = laneGroups.length > 1;

  return (
    <div className="packet-package" data-testid="outline-package">
      <Synopsis rows={packet.synopsis} names={names} />

      {(packet.arcs || []).length ? (
        <section className="packet-group" data-testid="packet-group-arcs">
          <h3 className="packet-group-title">Arcs</h3>
          <div className="packet-arc-grid">
            {(packet.arcs || []).map((row, index) => (
              <ArcCard key={row.cid || `arc-${index}`} row={row} names={names} />
            ))}
          </div>
        </section>
      ) : null}

      {laneGroups.map((group) => (
        <section key={group.lane || 'chronicle'} className="packet-lane" data-testid="outline-package-lane" data-lane={group.lane}>
          <header className="packet-lane-head">
            <h3 className="packet-group-title">{multiLane ? group.title : 'Chronicle'}</h3>
            {multiLane && group.relation ? <span className="packet-lane-relation">{group.relation}</span> : null}
            <span className="packet-lane-count">{group.rows.length} moments</span>
          </header>
          <ol className="packet-moments">
            {group.rows.map((event, index) => (
              <EventCard key={event.cid || `event-${index}`} event={event} names={names} />
            ))}
          </ol>
        </section>
      ))}

      {/* Anything the packet carried that the sections above did not place. */}
      <PacketRecordList title="Notes" rows={(packet.synopsis || []).slice(1)} names={names} />
      <PacketGaps gaps={packet.gaps} names={names} />
    </div>
  );
}
