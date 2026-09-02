import { humanizeStoryText } from '../lib/humanizeStoryText';
import { formatPacketValue, scriptsContainerTitle } from '../lib/storyAtomPackets';
import { useMorpheusStore } from '../store';
import type {
  DialogueCoverageReport,
  ScriptsPackageContainer,
  ScriptsPackageFrame,
  ScriptsPackageSnapshot,
  StoryAtomPacketRecord,
} from '../types';
import { PacketDialogueList } from './PacketDialogueList';
import { PacketEntityPillRail } from './PacketEntityPillRail';
import { PacketFields, PacketGaps, PacketPlain, PacketRecordList } from './PacketFields';

/**
 * The Script, read like a shooting script.
 *
 * Each scene is a heading; each frame is a numbered card whose headline is
 * the picture's composition, followed by who is in it, the lines spoken on
 * it as a script prints them, and the technical fields (staging, marks,
 * bearing, light, weather, sound, motion) folded away until asked for.
 * Ids in prose become names; ids stay on the elements as data.
 */

const PICTURE_LEAD_KEYS = ['composition', 'description', 'focus'];
const PICTURE_HIDDEN = new Set([
  'cid', 'tags', 'grain', 'extent', 'lane', 'lane_seq', 'run', 'guid', 'wave', 'authored_by',
  'chr_id', 'evt_id', 'container_id', 'delivery_order', 'edges', 'composition', 'description',
  'focus', 'shot', 'angle', 'view', 'location', 'cast_age_state', 'presence', 'prop_state',
  'dialogue', 'palette_roles', 'position', 'living_world', 'sound', 'motion_phase',
]);

function packetNames(
  containers: ScriptsPackageContainer[],
  orphans: ScriptsPackageFrame[],
  base: Record<string, string>,
): Record<string, string> {
  const names: Record<string, string> = {};
  const frames = [...containers.flatMap((container) => container.frames || []), ...orphans];
  for (const frame of frames) {
    for (const row of [...(frame.bodies || []), ...(frame.extras || []), ...(frame.props || []), ...(frame.places || [])]) {
      const cid = String(row.cid || '').trim();
      const name = formatPacketValue(row.strings?.name);
      if (cid && name && !names[cid]) names[cid] = name;
    }
  }
  return { ...names, ...base };
}

function frameHeadline(frame: ScriptsPackageFrame, names: Record<string, string>): string {
  const strings = frame.picture?.strings || {};
  for (const key of PICTURE_LEAD_KEYS) {
    const text = humanizeStoryText(formatPacketValue(strings[key]), names);
    if (text) return text;
  }
  return humanizeStoryText(String(frame.cid || 'Frame'), names);
}

function frameShotLabel(frame: ScriptsPackageFrame): string {
  const strings = frame.picture?.strings || {};
  const shot = formatPacketValue(strings.shot);
  const angle = formatPacketValue(strings.angle);
  return [shot, angle].filter(Boolean).join(' · ');
}

function hasFields(value: Record<string, unknown> | undefined | null): boolean {
  return Boolean(value && Object.keys(value).length);
}

/**
 * Where every authored line stands, in the words of the gate being read.
 *
 * Before video packaging the pictures are budgeted and the words are not:
 * a line no frame delivers is still spoken if its scene's chronological span
 * carries it into a clip, so those lines count as carried, not lost. Only a
 * line no scene span reaches is "not placed". After packaging the clips'
 * ownership is the final word. Speaker ids read as names.
 */
export function DialogueCoverageBanner({
  report,
  names,
}: {
  report?: DialogueCoverageReport | null;
  names?: Record<string, string>;
}) {
  if (!report || !report.authored) return null;
  const lost = report.lost || 0;
  const spoken = report.spoken ?? Math.max(0, report.authored - lost);
  const carried = report.carried || [];
  const atClips = report.stage === 'clips';
  const stageCopy = atClips ? 'spoken on camera' : 'placed on frames';
  const carriedCopy = atClips ? 'spoken off-screen' : 'carried into clips off-screen';
  const speakerName = (speaker: string) => humanizeStoryText(speaker, names) || speaker;
  return (
    <section
      className={`dialogue-coverage-banner${lost ? ' dialogue-coverage-banner--lost' : ''}`}
      data-testid="dialogue-coverage-banner"
      data-lost={lost}
      data-carried={carried.length}
    >
      <div className="dialogue-coverage-summary">
        <strong>{report.authored} lines authored</strong>
        <span>{spoken} {stageCopy}</span>
        {carried.length ? <span>{carried.length} {carriedCopy}</span> : null}
        {lost ? <span className="dialogue-coverage-lost">{lost} not placed</span> : <span className="dialogue-coverage-ok">every line spoken</span>}
      </div>
      {lost ? (
        <ul className="dialogue-coverage-missing">
          {(report.missing || []).map((row) => (
            <li key={row.id} data-line-id={row.id}>
              <span className="dialogue-coverage-speaker">{speakerName(row.speaker)}</span>
              <span className="dialogue-coverage-text">“{row.text}”</span>
            </li>
          ))}
        </ul>
      ) : null}
      {carried.length ? (
        <details className="dialogue-coverage-carried">
          <summary>{carried.length} {carriedCopy}</summary>
          <ul className="dialogue-coverage-missing">
            {carried.map((row) => (
              <li key={row.id} data-line-id={row.id} data-scene-id={row.sceneId || undefined} data-clip-id={row.clipId || undefined}>
                <span className="dialogue-coverage-speaker">{speakerName(row.speaker)}</span>
                <span className="dialogue-coverage-text">“{row.text}”</span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

function FrameCard({
  frame,
  index,
  names,
}: {
  frame: ScriptsPackageFrame;
  index: number;
  names: Record<string, string>;
}) {
  const chrEventId = formatPacketValue(frame.picture?.strings?.evt_id)
    || formatPacketValue(frame.picture?.strings?.chr_id);
  const order = formatPacketValue(frame.picture?.strings?.delivery_order) || String(index + 1);
  const shot = frameShotLabel(frame);
  const technical: Array<[string, StoryAtomPacketRecord[] | Record<string, unknown> | string | null | undefined]> = [
    ['Motion', frame.motion],
    ['Staging', frame.staging],
    ['Marks', frame.marks],
    ['Bearing', frame.bearing],
    ['Light', frame.light],
    ['Weather', frame.weather],
    ['Sound', frame.sound],
  ];
  const technicalRows = technical.filter(([, value]) =>
    Array.isArray(value) ? value.length > 0 : typeof value === 'string' ? Boolean(value.trim()) : hasFields(value as Record<string, unknown>),
  );

  return (
    <article
      className="packet-frame packet-frame--script"
      data-testid="scripts-package-frame"
      data-cid={frame.cid || ''}
      data-chr-event={chrEventId}
    >
      <header className="packet-frame-head">
        <div className="packet-frame-headline">
          <span className="packet-frame-number">F{order}</span>
          {shot ? <span className="packet-frame-shot">{shot}</span> : null}
        </div>
        <h4 className="packet-frame-title">{frameHeadline(frame, names)}</h4>
      </header>
      <PacketFields strings={frame.picture?.strings} names={names} hide={PICTURE_HIDDEN} />
      <PacketEntityPillRail
        bodies={frame.bodies}
        extras={frame.extras}
        props={frame.props}
        places={frame.places}
        names={names}
      />
      <PacketDialogueList rows={frame.dialogue} names={names} chrEventId={chrEventId || undefined} compact />
      {technicalRows.length ? (
        <details className="packet-technical" data-testid="scripts-package-technical">
          <summary>Technical · {technicalRows.map(([label]) => label.toLowerCase()).join(', ')}</summary>
          <div className="packet-technical-body">
            {technicalRows.map(([label, value]) => (
              <section key={label} className="packet-group" data-testid={`packet-group-${label.toLowerCase()}`}>
                <h3 className="packet-group-title">{label}</h3>
                {Array.isArray(value) ? (
                  <PacketRecordList title={label} rows={value} names={names} />
                ) : (
                  <PacketPlain value={value as Record<string, unknown> | string} names={names} />
                )}
              </section>
            ))}
          </div>
        </details>
      ) : null}
      <PacketGaps gaps={frame.gaps} names={names} />
    </article>
  );
}

function ContainerCard({
  container,
  names,
}: {
  container: ScriptsPackageContainer;
  names: Record<string, string>;
}) {
  const frames = container.frames || [];
  return (
    <article
      className="packet-container packet-container--script"
      data-testid="scripts-package-container"
      data-cid={container.cid || ''}
    >
      <header className="packet-container-head">
        <h3 className="packet-container-title">{humanizeStoryText(scriptsContainerTitle(container), names)}</h3>
        <span className="packet-lane-count">{frames.length} frame{frames.length === 1 ? '' : 's'}</span>
      </header>
      <PacketFields strings={container.strings} names={names} />
      <div className="packet-frame-list">
        {frames.map((frame, index) => (
          <FrameCard
            key={frame.cid || `${container.cid || 'container'}-${index}`}
            frame={frame}
            index={index}
            names={names}
          />
        ))}
      </div>
      <PacketGaps gaps={container.gaps} names={names} />
    </article>
  );
}

export function ScriptsPackageView({ packet }: { packet: ScriptsPackageSnapshot }) {
  const entities = useMorpheusStore((state) => state.entities);
  const coverage = useMorpheusStore((state) => state.reports?.dialogueCoverage);
  const containers = packet.containers || [];
  const orphans = packet.orphans || [];
  const names = packetNames(
    containers,
    orphans,
    Object.fromEntries(entities.map((entity) => [entity.id, entity.name || entity.id])),
  );

  return (
    <div className="packet-package packet-package--script" data-testid="scripts-package">
      <DialogueCoverageBanner report={coverage} names={names} />
      {containers.map((container, index) => (
        <ContainerCard
          key={container.cid || `container-${index}`}
          container={container}
          names={names}
        />
      ))}
      {orphans.length ? (
        <section className="packet-group" data-testid="scripts-package-orphans">
          <h3 className="packet-group-title">Unassigned pictures</h3>
          <div className="packet-frame-list">
            {orphans.map((frame, index) => (
              <FrameCard key={frame.cid || `orphan-${index}`} frame={frame} index={index} names={names} />
            ))}
          </div>
        </section>
      ) : null}
      <PacketGaps gaps={packet.gaps} names={names} />
    </div>
  );
}
