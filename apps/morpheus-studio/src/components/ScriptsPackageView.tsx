import { scriptsContainerTitle, scriptsFrameTitle } from '../lib/storyAtomPackets';
import type { ScriptsPackageContainer, ScriptsPackageFrame, ScriptsPackageSnapshot } from '../types';
import { PacketFields, PacketGaps, PacketPlain, PacketRecordList } from './PacketFields';

function FrameCard({ frame }: { frame: ScriptsPackageFrame }) {
  return (
    <article className="packet-frame" data-testid="scripts-package-frame" data-cid={frame.cid || ''}>
      <header className="packet-frame-head">
        <span className="outline-artifact-kicker">{frame.kind || 'frame'}</span>
        <h4 className="packet-frame-title">{scriptsFrameTitle(frame)}</h4>
        {frame.cid ? <p className="packet-cid">{frame.cid}</p> : null}
      </header>
      <PacketFields strings={frame.picture?.strings} />
      <PacketRecordList title="Dialogue" rows={frame.dialogue} />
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
      <PacketRecordList title="Bodies" rows={frame.bodies} />
      <PacketRecordList title="Extras" rows={frame.extras} />
      <PacketRecordList title="Props" rows={frame.props} />
      <PacketRecordList title="Places" rows={frame.places} />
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

function ContainerCard({ container }: { container: ScriptsPackageContainer }) {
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
        <FrameCard key={frame.cid || `${container.cid || 'container'}-${index}`} frame={frame} />
      ))}
      <PacketGaps gaps={container.gaps} />
    </article>
  );
}

export function ScriptsPackageView({ packet }: { packet: ScriptsPackageSnapshot }) {
  return (
    <div className="packet-package" data-testid="scripts-package">
      <header className="packet-package-head">
        <span className="outline-artifact-kicker">Scripts package</span>
        <h2 className="packet-package-title">Frame prompts</h2>
        <p className="packet-package-copy">
          Story Atom wrote these picture fields after the script waves. Approving this gate starts image generation.
        </p>
      </header>
      <PacketRecordList title="Synopsis" rows={packet.synopsis} />
      <PacketRecordList title="Arcs" rows={packet.arcs} />
      {(packet.containers || []).map((container, index) => (
        <ContainerCard key={container.cid || `container-${index}`} container={container} />
      ))}
      {(packet.orphans || []).length ? (
        <section className="packet-group" data-testid="scripts-package-orphans">
          <h3 className="packet-group-title">Unassigned pictures</h3>
          {(packet.orphans || []).map((frame, index) => (
            <FrameCard key={frame.cid || `orphan-${index}`} frame={frame} />
          ))}
        </section>
      ) : null}
      <PacketGaps gaps={packet.gaps} />
    </div>
  );
}
