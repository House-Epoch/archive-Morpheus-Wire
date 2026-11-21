// The pictures' state on a graph (Story Atom's bridge puts it in project.media): a small notice while previews are still being
// made or could not be read, nothing once they are in. The live view reads the graph again until they are.
export type MediaState = { status?: string; pending?: number };

/** Client-facing words for the notice, or null when there is nothing to say (ready, or a graph from before this field). */
export function mediaStatusText(media: MediaState | undefined | null): string | null {
  if (media?.status === 'partial') return 'Loading pictures';
  if (media?.status === 'unavailable') return 'Retrying pictures';
  return null;
}
