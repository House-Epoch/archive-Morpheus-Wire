import type { Project } from '../types';

export function isCanonicalProjectName(value: unknown): value is string {
  if (typeof value !== 'string' || value.replace(/^ +| +$/g, '') !== value
      || !value || Array.from(value).length > 256 || /[\x00-\x1f\x7f]/.test(value)) return false;
  try { encodeURIComponent(value); return true; } catch { return false; }
}

export function isServerTimestamp(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$/.exec(value);
  if (!match) return false;
  const [, y, m, d, h, minutes, seconds, zone] = match;
  const year = Number(y), month = Number(m), day = Number(d);
  if (year < 1 || month < 1 || month > 12 || day < 1 || Number(h) > 23
      || Number(minutes) > 59 || Number(seconds) > 59) return false;
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const maxDay = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
  if (day > maxDay || (zone !== 'Z' && (Number(zone.slice(1, 3)) > 23 || Number(zone.slice(4, 6)) > 59))) return false;
  return Number.isFinite(Date.parse(value));
}

export function isMetadataRevision(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

/** Keep name/revision monotonic within one record location; other projections merge normally. */
export function mergeProjectMetadata(previous: Project | undefined, incoming: Project): Project {
  if (!previous || previous.id !== incoming.id
      || (previous.localPath ?? null) !== (incoming.localPath ?? null)) return incoming;
  const merged = { ...previous, ...incoming };
  if (isMetadataRevision(previous.metadataRevision)
      && (!isMetadataRevision(incoming.metadataRevision)
          || incoming.metadataRevision <= previous.metadataRevision)) {
    merged.name = previous.name;
    merged.metadataRevision = previous.metadataRevision;
  }
  return merged;
}

export function mergeProjectListMetadata(previous: Project[], incoming: Project[]): Project[] {
  return incoming.map(project => mergeProjectMetadata(previous.find(candidate =>
    candidate.id === project.id && (candidate.localPath ?? null) === (project.localPath ?? null)), project));
}
