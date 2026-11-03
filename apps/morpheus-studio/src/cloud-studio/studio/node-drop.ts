// A picture dropped on a node in the Graph Navigator (Nik 2026-10-30): the node under the pointer, whether it can take an identity
// picture (a character, place or prop), and what the person reads when the save fails. The save is studio/node-picture.mjs.

export type DropKind = 'cast' | 'location' | 'prop';
export type DropTarget = { id: string; name: string; kind: DropKind };
type HitNode = { id: string; type: string; label: string };
type Point = { x: number; y: number };

const KINDS: Record<string, DropKind> = { CAST: 'cast', LOCATION: 'location', PROP: 'prop' };
// Morpheus Wire stores these picture types only (no GIF), mirroring studio/attachments.mjs.
export const DROP_TYPES = ['image/png', 'image/jpeg', 'image/webp'];
export const DROP_MAX = 25 * 1024 * 1024;

/** The drop target a navigator node is, or null when it cannot take an identity picture (a time point, a beat, dialogue...). */
export function dropTargetOf(node: HitNode | null | undefined): DropTarget | null {
  const kind = node ? KINDS[String(node.type).replace(/^L[1-6]\./, '').toUpperCase()] : undefined;
  return node && kind ? { id: node.id, name: String(node.label || node.id), kind } : null;
}

/**
 * The navigator node under a screen point. The vendored navigator (rebuilt from Story Atom, see SOURCE.txt) keeps its pointer
 * hit-test private, so the Studio reads it through this narrow shape rather than patching the built file.
 */
export function nodeAt(nav: object, clientX: number, clientY: number): HitNode | null {
  const n = nav as { toWorld?: (e: { clientX: number; clientY: number }) => Point; hit?: (p: Point) => HitNode | null };
  if (typeof n.toWorld !== 'function' || typeof n.hit !== 'function') return null;
  return n.hit(n.toWorld({ clientX, clientY }));
}

/** The first file a drop carries that can become a picture, or why none can. */
export function pickPicture(files: File[]): { file: File } | { error: string } {
  const image = files.find(f => f.type.startsWith('image/'));
  if (!image) return { error: 'Drop a picture (PNG, JPEG or WebP).' };
  if (!DROP_TYPES.includes(image.type)) return { error: 'That picture type can’t be used. Try a PNG, JPEG or WebP.' };
  if (image.size > DROP_MAX) return { error: 'That picture is too large (25 MB max).' };
  return { file: image };
}

/** What the person reads when a drop on a node did not save. */
/** The words under a node's name when the details panel's rename did not save (studio/node-rename.mjs answers). */
export function renameFailure(name: string, error: unknown): string {
  const code = error instanceof Error ? error.message : '';
  const detail = error instanceof Error ? String((error as Error & { detail?: unknown }).detail ?? '') : '';
  if (code === 'story_building') return 'The story is still being built. Rename it once the build finishes.';
  if (code === 'rename_refused' && detail) return detail;
  if (code === 'invalid_name') return 'Give it a name of up to 120 characters.';
  if (code === 'node_not_found') return `${name} isn’t in the story any more.`;
  return `${name} couldn’t be renamed. Try again in a moment.`;
}

/** The words the person reads when marking two characters as one person did not save (studio/node-merge.mjs answers). */
export function mergeFailure(name: string, into: string, error: unknown): string {
  const code = error instanceof Error ? error.message : '';
  const detail = error instanceof Error ? String((error as Error & { detail?: unknown }).detail ?? '') : '';
  if (code === 'story_building') return 'The story is still being built. Try this once the build finishes.';
  if (code === 'merge_refused' && detail) return detail;
  if (code === 'same_node') return `${name} is already that person.`;
  if (code === 'node_not_found') return `${name} or ${into} isn’t in the story any more.`;
  return `${name} and ${into} couldn’t be marked as one person. Try again in a moment.`;
}

/** The words the person reads when unlinking a name from its person did not save (studio/node-merge.mjs answers). */
export function unmergeFailure(name: string, error: unknown): string {
  const code = error instanceof Error ? error.message : '';
  const detail = error instanceof Error ? String((error as Error & { detail?: unknown }).detail ?? '') : '';
  if (code === 'story_building') return 'The story is still being built. Try this once the build finishes.';
  if (code === 'unmerge_refused' && detail) return detail;
  if (code === 'node_not_found') return `${name} isn’t in the story any more.`;
  return `${name} couldn’t be unlinked. Try again in a moment.`;
}

export function dropFailure(name: string, error: unknown): string {
  const code = error instanceof Error ? error.message : '';
  const detail = error instanceof Error ? String((error as Error & { detail?: unknown }).detail ?? '') : '';
  if (code === 'picture_refused' && detail) return detail;
  if (code.includes('too_large')) return 'That picture is too large (25 MB max).';
  if (code === 'attachment_type' || code === 'not_a_picture') return 'That file can’t be used as a picture.';
  if (code === 'picture_not_stored') return `The picture couldn’t be stored for ${name}. Try again in a moment.`;
  if (code === 'node_kind') return `${name} can’t take a picture. Drop it on a character, place or prop.`;
  if (code === 'node_not_found') return `${name} isn’t in the story any more.`;
  return `The picture couldn’t be saved on ${name}. Try again in a moment.`;
}
