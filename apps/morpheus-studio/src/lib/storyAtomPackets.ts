import type {
  OutlinePackageSnapshot,
  ScriptsPackageSnapshot,
  StoryAtomPacketRecord,
} from '../types';

export function isOutlinePackageAvailable(
  packet: OutlinePackageSnapshot | null | undefined,
): packet is OutlinePackageSnapshot {
  return Boolean(packet?.available);
}

export function isScriptsPackageAvailable(
  packet: ScriptsPackageSnapshot | null | undefined,
): packet is ScriptsPackageSnapshot {
  return Boolean(packet?.available);
}

export function humanizePacketKey(key: string): string {
  return String(key || '')
    .replace(/[._]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function formatPacketValue(value: unknown): string {
  if (value == null) return '';
  if (typeof value === 'string') return value.trim();
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) {
    return value
      .map((item) => (typeof item === 'string' || typeof item === 'number' ? String(item) : ''))
      .filter(Boolean)
      .join(' · ');
  }
  return '';
}

export function packetRecordTitle(row: StoryAtomPacketRecord | null | undefined, fallback = ''): string {
  const strings = row?.strings || {};
  const named = formatPacketValue(strings.name)
    || formatPacketValue(strings.title)
    || formatPacketValue(strings.label)
    || formatPacketValue(strings.line)
    || formatPacketValue(strings.text)
    || formatPacketValue(strings.premise);
  if (named) return named;
  const cid = String(row?.cid || '').trim();
  return cid || fallback;
}

export function packetRecordEntries(row: StoryAtomPacketRecord | null | undefined): Array<[string, string]> {
  const strings = row?.strings || {};
  return Object.entries(strings)
    .map(([key, value]) => [key, formatPacketValue(value)] as [string, string])
    .filter(([, value]) => Boolean(value));
}

export function outlineEventTitle(event: { cid?: string; chr?: StoryAtomPacketRecord }): string {
  const chr = event.chr;
  const lane = formatPacketValue(chr?.strings?.lane);
  const line = formatPacketValue(chr?.strings?.line);
  if (lane && line) return `${lane}: ${line}`;
  if (line) return line;
  if (lane) return lane;
  return String(event.cid || chr?.cid || 'Event').trim();
}

export function scriptsContainerTitle(container: {
  cid?: string;
  kind?: string;
  strings?: Record<string, unknown>;
}): string {
  const title = formatPacketValue(container.strings?.title)
    || formatPacketValue(container.strings?.movement)
    || formatPacketValue(container.strings?.sells);
  const number = formatPacketValue(container.strings?.number)
    || formatPacketValue(container.strings?.order);
  const kind = String(container.kind || 'scene').trim();
  if (title && number) return `${kind} ${number} · ${title}`;
  if (title) return title;
  if (number) return `${kind} ${number}`;
  return String(container.cid || kind).trim();
}

export function scriptsFrameTitle(frame: {
  cid?: string;
  kind?: string;
  picture?: StoryAtomPacketRecord;
}): string {
  const order = formatPacketValue(frame.picture?.strings?.delivery_order);
  const shot = formatPacketValue(frame.picture?.strings?.shot)
    || formatPacketValue(frame.picture?.strings?.description);
  const kind = String(frame.kind || frame.picture?.kind || 'frame').trim();
  if (order && shot) return `${kind} ${order} · ${shot}`;
  if (shot) return shot;
  if (order) return `${kind} ${order}`;
  return String(frame.cid || kind).trim();
}
