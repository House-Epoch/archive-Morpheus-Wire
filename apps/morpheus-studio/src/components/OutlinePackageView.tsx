import { formatPacketValue, outlineEventTitle } from '../lib/storyAtomPackets';
import { useMorpheusStore } from '../store';
import type { OutlinePackageEvent, OutlinePackageSnapshot } from '../types';
import { PacketDialogueList } from './PacketDialogueList';
import { PacketEntityPillRail } from './PacketEntityPillRail';
import { PacketFields, PacketGaps, PacketRecordList } from './PacketFields';

function chrEventMeta(event: OutlinePackageEvent): string[] {
  const strings = event.chr?.strings || {};
  return ['lane', 'grain', 'lane_seq', 'extent']
    .map((key) => {
      const value = formatPacketValue(strings[key]);
      return value ? `${key}: ${value}` : '';
    })
    .filter(Boolean);
}

function EventCard({
  event,
  entityNames,
}: {
  event: OutlinePackageEvent;
  entityNames: Record<string, string>;
}) {
  const chrId = String(event.cid || event.chr?.cid || '').trim();
  const meta = chrEventMeta(event);

  return (
    <article className="packet-event" data-testid="outline-package-event" data-cid={chrId}>
      <header className="packet-event-head">
        <div className="packet-event-headline">
          <span className="outline-artifact-kicker">Chronicle event</span>
          {chrId ? (
            <span className="packet-chr-event packet-chr-event--head" data-testid="packet-chr-event">
              {chrId}
            </span>
          ) : null}
        </div>
        <h3 className="packet-event-title">{outlineEventTitle(event)}</h3>
        {meta.length ? <p className="packet-event-meta">{meta.join(' · ')}</p> : null}
      </header>
      {event.chr ? <PacketFields strings={event.chr.strings} /> : null}
      <PacketEntityPillRail
        bodies={event.bodies}
        props={event.props}
        places={event.places}
        names={entityNames}
      />
      <PacketDialogueList
        rows={event.dialogue}
        names={entityNames}
        chrEventId={chrId || undefined}
      />
      <PacketRecordList title="Motion" rows={event.motion} />
      <PacketGaps gaps={event.gaps} />
    </article>
  );
}

export function OutlinePackageView({ packet }: { packet: OutlinePackageSnapshot }) {
  const entities = useMorpheusStore((state) => state.entities);
  const entityNames = Object.fromEntries(
    entities.map((entity) => [entity.id, entity.name || entity.id]),
  );

  return (
    <div className="packet-package" data-testid="outline-package">
      <header className="packet-package-head">
        <span className="outline-artifact-kicker">Outline package</span>
        <h2 className="packet-package-title">Authored outline</h2>
        <p className="packet-package-copy">
          Story Atom wrote this packet after the outline wave. Chronicle events, tagged entities, and edged dialogue come straight from the authored fields.
        </p>
      </header>
      <PacketRecordList title="Synopsis" rows={packet.synopsis} />
      <PacketRecordList title="Arcs" rows={packet.arcs} />
      {(packet.events || []).map((event, index) => (
        <EventCard
          key={event.cid || `event-${index}`}
          event={event}
          entityNames={entityNames}
        />
      ))}
      <PacketGaps gaps={packet.gaps} />
    </div>
  );
}
