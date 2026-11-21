// The new-project dialog hands its first message and files to the chat here.
const firstTurns = new Map<string, { text: string; files: File[] }>();

export function queueFirstTurn(projectDir: string, turn: { text: string; files: File[] }) {
  if (turn.text.trim() || turn.files.length) firstTurns.set(projectDir, turn);
}

/** The queued first turn for a project, taken once. */
export function takeFirstTurn(projectDir: string) {
  const turn = firstTurns.get(projectDir);
  firstTurns.delete(projectDir);
  return turn;
}

/** `/api/projects/<id>/file/<relative path>` → relative path inside the project. */
export function projectRelativePath(url?: string | null): string | undefined {
  if (!url) return undefined;
  const match = /\/file\/(.+?)(?:[?#]|$)/.exec(url);
  if (!match) return undefined;
  try { return decodeURIComponent(match[1]); } catch { return match[1]; }
}
