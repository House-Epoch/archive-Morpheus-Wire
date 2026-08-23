import { formatPacketValue, scriptsContainerTitle, scriptsFrameTitle } from '../lib/storyAtomPackets';
import { useMorpheusStore } from '../store';
import type { ScriptsPackageContainer, ScriptsPackageFrame, ScriptsPackageSnapshot } from '../types';
import { PacketDialogueList } from './PacketDialogueList';
import { PacketEntityPillRail } from './PacketEntityPillRail';
import { PacketFields, PacketGaps, PacketPlain, PacketRecordList } from './PacketFields';

function FrameCard({
  frame,
  entityNames,
}: {
  frame: ScriptsPackageFrame;
  entityNames: Record<string, string>;
}) {
  const chrEventId = formatPacketValue(frame.picture?.strings?.evt_id)
    || formatPacketValue(frame.picture?.strings?.chr_id);

  return (
    <article className="packet-frame" data-testid="scripts-package-frame" data-cid={frame.cid || ''}>
      <header className="packet-frame-head">
        <div className="packet-frame-headline">
          <span className="outline-artifact-kicker">{frame.kind || 'frame'}</span>
          {chrEventId ? (
            <span className="packet-chr-event packet-chr-event--head" data-testid="packet-chr-event">
              {chrEventId}
            </span>
          ) : null}
        </div>
        <h4 className="packet-frame-title">{scriptsFrameTitle(frame)}</h4>
        {frame.cid ? <p className="packet-cid">{frame.cid}</p> : null}
      </header>
      <PacketFields strings={frame.picture?.strings} />
      <PacketEntityPillRail
        bodies={frame.bodies}
        extras={frame.extras}
        props={frame.props}
        places={frame.places}
        names={entityNames}
      />
      <PacketDialogueList
        rows={frame.dialogue}
        names={entityNames}
        chrEventId={chrEventId || undefined}
      />
      <PacketRecordList title="Motion" rows={frame.motion} />
      {frame.staging ? (
        <section className="packet-group" data-testid="packet-group-staging">
          <h3 className="packet-group-title">Staging</h3>
          <p className="story-brief-field-text">{frame.staging}</p>
        </section>
      ) : null}
      <PacketRecordList title="Marks" rows={frame.marks} />
      {frame.bearing && Object.keys(frame.bearing).length ? (
        <section className="packet-group" data-testid="packet-group-bearing">
          <h3 className="packet-group-title">Bearing</h3>
          <PacketPlain value={frame.bearing} />
        </section>
      ) : null}
      {frame.light && Object.keys(frame.light).length ? (
        <section className="packet-group" data-testid="packet-group-light">
          <h3 className="packet-group-title">Light</h3>
          <PacketPlain value={frame.light} />
        </section>
      ) : null}
      {frame.weather && Object.keys(frame.weather).length ? (
        <section className="packet-group" data-testid="packet-group-weather">
          <h3 className="packet-group-title">Weather</h3>
          <PacketPlain value={frame.weather} />
        </section>
      ) : null}
      {frame.sound && Object.keys(frame.sound).length ? (
        <section className="packet-group" data-testid="packet-group-sound">
          <h3 className="packet-group-title">Sound</h3>
          <PacketPlain value={frame.sound} />
        </section>
      ) : null}
      <PacketGaps gaps={frame.gaps} />
    </article>
  );
}

function ContainerCard({
  container,
  entityNames,
}: {
  container: ScriptsPackageContainer;
  entityNames: Record<string, string>;
}) {
  return (
    <article
      className="packet-container"
      data-testid="scripts-package-container"
      data-cid={container.cid || ''}
    >
      <header className="packet-container-head">
        <span className="outline-artifact-kicker">{container.kind || 'scene'}</span>
        <h3 className="packet-container-title">{scriptsContainerTitle(container)}</h3>
        {container.cid ? <p className="packet-cid">{container.cid}</p> : null}
      </header>
      <PacketFields strings={container.strings} />
      {(container.frames || []).map((frame, index) => (
        <FrameCard
          key={frame.cid || `${container.cid || 'container'}-${index}`}
          frame={frame}
          entityNames={entityNames}
        />
      ))}
      <PacketGaps gaps={container.gaps} />
    </article>
  );
}

export function ScriptsPackageView({ packet }: { packet: ScriptsPackageSnapshot }) {
  const entities = useMorpheusStore((state) => state.entities);
  const entityNames = Object.fromEntries(
    entities.map((entity) => [entity.id, entity.name || entity.id]),
  );

  return (
    <div className="packet-package" data-testid="scripts-package">
      <header className="packet-package-head">
        <span className="outline-artifact-kicker">Scripts package</span>
        <h2 className="packet-package-title">Frame prompts</h2>
        <p className="packet-package-copy">
          Story Atom wrote these picture fields after the script waves. Each frame shows tagged entities, edged dialogue, and its source chronicle event.
        </p>
      </header>
      <PacketRecordList title="Synopsis" rows={packet.synopsis} />
      <PacketRecordList title="Arcs" rows={packet.arcs} />
      {(packet.containers || []).map((container, index) => (
        <ContainerCard
          key={container.cid || `container-${index}`}
          container={container}
          entityNames={entityNames}
        />
      ))}
      {(packet.orphans || []).length ? (
        <section className="packet-group" data-testid="scripts-package-orphans">
          <h3 className="packet-group-title">Unassigned pictures</h3>
          {(packet.orphans || []).map((frame, index) => (
            <FrameCard
              key={frame.cid || `orphan-${index}`}
              frame={frame}
              entityNames={entityNames}
            />
          ))}
        </section>
      ) : null}
      <PacketGaps gaps={packet.gaps} />
    </div>
  );
}
