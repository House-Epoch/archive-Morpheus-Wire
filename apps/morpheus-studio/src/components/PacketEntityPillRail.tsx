import { packetEntityPills, packetEntityPillsByGroup } from '../lib/packetEntityPills';
import type { StoryAtomPacketRecord } from '../types';

const GROUP_LABELS = {
  cast: 'Cast',
  prop: 'Props',
  location: 'Locations',
  extra: 'Presence',
} as const;

export function PacketEntityPillRail({
  bodies,
  extras,
  props,
  places,
  names,
}: {
  bodies?: StoryAtomPacketRecord[] | null;
  extras?: StoryAtomPacketRecord[] | null;
  props?: StoryAtomPacketRecord[] | null;
  places?: StoryAtomPacketRecord[] | null;
  names?: Record<string, string>;
}) {
  const pills = packetEntityPills({ bodies, extras, props, places, names });
  if (!pills.length) return null;

  const grouped = packetEntityPillsByGroup(pills);
  const sections = (Object.keys(GROUP_LABELS) as Array<keyof typeof GROUP_LABELS>)
    .map((group) => ({ group, rows: grouped[group] }))
    .filter((section) => section.rows.length > 0);

  return (
    <div className="packet-entity-rail" data-testid="packet-entity-pill-rail" aria-label="Tagged entities">
      {sections.map(({ group, rows }) => (
        <section key={group} className="packet-entity-rail-section" data-testid={`packet-entity-group-${group}`}>
          <h4 className="packet-entity-rail-label">{GROUP_LABELS[group]}</h4>
          <div className="packet-entity-rail-pills">
            {rows.map((pill) => (
              <span
                key={pill.cid}
                className={`outline-entity-pill packet-entity-pill packet-entity-pill--${pill.group}`}
                data-testid="packet-entity-pill"
                data-cid={pill.cid}
                data-kind={pill.kind}
              >
                <span>{pill.label}</span>
                <small>{pill.kind}</small>
              </span>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
