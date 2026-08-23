import { displayName } from './entityDisplayNames';
import { packetRecordTitle } from './storyAtomPackets';
import type { StoryAtomPacketRecord } from '../types';

export type PacketEntityPillGroup = 'cast' | 'prop' | 'location' | 'extra';

export interface PacketEntityPill {
  cid: string;
  kind: string;
  label: string;
  group: PacketEntityPillGroup;
}

function pillGroup(kind: string, cid: string): PacketEntityPillGroup {
  const normalized = String(kind || '').toLowerCase();
  if (normalized === 'prop' || cid.startsWith('prop_')) return 'prop';
  if (normalized === 'place' || cid.startsWith('loc_') || cid.startsWith('subloc_')) return 'location';
  if (
    normalized === 'xtr'
    || normalized === 'extra'
    || normalized === 'crd'
    || normalized === 'crowd'
    || cid.startsWith('xtr_')
    || cid.startsWith('crd_')
  ) {
    return 'extra';
  }
  return 'cast';
}

function pillLabel(row: StoryAtomPacketRecord, names?: Record<string, string>): string {
  const title = packetRecordTitle(row);
  const cid = String(row.cid || '').trim();
  if (title && title !== cid) return title;
  if (cid) return displayName(cid, names);
  return title || 'Entity';
}

function pushRow(
  out: PacketEntityPill[],
  seen: Set<string>,
  row: StoryAtomPacketRecord,
  names?: Record<string, string>,
) {
  const cid = String(row.cid || '').trim();
  if (!cid || seen.has(cid)) return;
  seen.add(cid);
  const kind = String(row.kind || '').trim() || cid.split('_')[0] || 'entity';
  out.push({
    cid,
    kind,
    label: pillLabel(row, names),
    group: pillGroup(kind, cid),
  });
}

export function packetEntityPills(options: {
  bodies?: StoryAtomPacketRecord[] | null;
  extras?: StoryAtomPacketRecord[] | null;
  props?: StoryAtomPacketRecord[] | null;
  places?: StoryAtomPacketRecord[] | null;
  names?: Record<string, string>;
}): PacketEntityPill[] {
  const out: PacketEntityPill[] = [];
  const seen = new Set<string>();
  for (const row of options.bodies || []) pushRow(out, seen, row, options.names);
  for (const row of options.extras || []) pushRow(out, seen, row, options.names);
  for (const row of options.props || []) pushRow(out, seen, row, options.names);
  for (const row of options.places || []) pushRow(out, seen, row, options.names);
  return out;
}

export function packetEntityPillsByGroup(
  pills: PacketEntityPill[],
): Record<PacketEntityPillGroup, PacketEntityPill[]> {
  return {
    cast: pills.filter((pill) => pill.group === 'cast'),
    prop: pills.filter((pill) => pill.group === 'prop'),
    location: pills.filter((pill) => pill.group === 'location'),
    extra: pills.filter((pill) => pill.group === 'extra'),
  };
}
