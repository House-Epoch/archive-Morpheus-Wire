import { outlineEventTitle } from '../lib/storyAtomPackets';
import type { OutlinePackageEvent, OutlinePackageSnapshot } from '../types';
import { PacketFields, PacketGaps, PacketRecordList } from './PacketFields';

function EventCard({ event }: { event: OutlinePackageEvent }) {
  return (
    <article className="packet-event" data-testid="outline-package-event" data-cid={event.cid || ''}>
      <header className="packet-event-head">
        <span className="outline-artifact-kicker">Event</span>
        <h3 className="packet-event-title">{outlineEventTitle(event)}</h3>
        {event.cid ? <p className="packet-cid">{event.cid}</p> : null}
      </header>
      {event.chr ? <PacketFields strings={event.chr.strings} /> : null}
      <PacketRecordList title="Dialogue" rows={event.dialogue} />
      <PacketRecordList title="Motion" rows={event.motion} />
      <PacketRecordList title="Bodies" rows={event.bodies} />
      <PacketRecordList title="Props" rows={event.props} />
      <PacketRecordList title="Places" rows={event.places} />
      <PacketGaps gaps={event.gaps} />
    </article>
  );
}

export function OutlinePackageView({ packet }: { packet: OutlinePackageSnapshot }) {
  return (
    <div className="packet-package" data-testid="outline-package">
      <header className="packet-package-head">
        <span className="outline-artifact-kicker">Outline package</span>
        <h2 className="packet-package-title">Authored outline</h2>
        <p className="packet-package-copy">
          Story Atom wrote this packet after the outline wave. These are its fields.
        </p>
      </header>
      <PacketRecordList title="Synopsis" rows={packet.synopsis} />
      <PacketRecordList title="Arcs" rows={packet.arcs} />
      {(packet.events || []).map((event, index) => (
        <EventCard key={event.cid || `event-${index}`} event={event} />
      ))}
      <PacketGaps gaps={packet.gaps} />
    </div>
  );
}
