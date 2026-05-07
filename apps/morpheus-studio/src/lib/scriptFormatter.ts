import type { DialogueBlock, StoryboardFrame } from '../types';

// Denoises creative_output.md into a readable, traditional-script
// surface for the studio's Script tab.
//
// What the raw file carries (and we strip):
//   • ///CAST: / ///LOCATION: / ///LOCATION_DIR: / ///PROP: / ///SCENE: /
//     ///SCENE_STAGING: / ///FRAME_CONTRACT: / ///FRAME: tag-prefixed
//     metadata lines that the cc_parser consumes.
//   • Per-frame `/// cast:... | cam:... | looking_at:...` strip headers
//     that prefix each prose paragraph.
//   • Long pipe-prefixed field lists (composition.shot, environment.lighting,
//     directing.dramatic_purpose, cast.<id>.emotion, etc.) — the FRAME_CONTRACT
//     continuation rows. Anything starting with `|` and carrying a `key: value`
//     or `key=value` shape.
//   • Audit / construction-spec section headers ("Identified Entities",
//     "Per-Scene Construction Specs", "Source anchors") and their bodies
//     up to the next ## header.
//
// What we keep:
//   • Story premise / Arc summary / Thematic through-lines headers + prose
//   • Beat narration ("1. [camera: north] Dolly walks in easy and warm...")
//   • Free-running prose paragraphs between the tag blocks
//
// Dialogue blocks (when present in the workspace snapshot) get spliced in
// after the matching scene heading in standard centered-script format:
//
//     CHARACTER NAME
//     What they say.
//
export function denoiseScript(
  raw: string | null | undefined,
  dialogueBlocks: DialogueBlock[] = [],
  storyboardFrames: StoryboardFrame[] = [],
): string {
  if (!raw) return '';

  const lines = raw.split('\n');
  const out: string[] = [];
  let lastWasBlank = true;
  // Skip-block stack for noisy section headers — true while we're inside
  // a "## Identified Entities" / "## Per-Scene Construction Specs" / etc.
  // block. Cleared when a new ## header arrives.
  let skipSection = false;

  const sectionSkipRe =
    /^##\s+(?:[A-Z]\.\s+)?(Identified Entities|Per-Scene Construction|Source anchors|Audit trail|Character Roster|Location Roster|Prop Roster)/i;
  const tagLineRe = /^\s*\/\/\//; // ///CAST: / ///FRAME_CONTRACT: / etc.
  const fieldRowRe = /^\s*\|\s*[\w.]+\s*[:=]/; // continuation field rows
  const beatCameraRe = /^\s*\d+\.\s*\[camera:\s*[^\]]+\]\s*/i;

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();

    // New section header — reset the skip flag, then decide whether to
    // skip THIS section.
    if (/^##\s+/.test(trimmed)) {
      skipSection = sectionSkipRe.test(trimmed);
      if (skipSection) continue;
      // Keep the section heading itself for prose-friendly sections
      // (Story Foundation, etc.) — push and move on.
      out.push(rawLine);
      lastWasBlank = false;
      continue;
    }

    if (skipSection) continue;
    if (tagLineRe.test(trimmed)) continue;
    if (fieldRowRe.test(trimmed)) continue;

    // Beats often start with "1. [camera: north] " — drop the camera
    // bracket so the line reads like a beat ("1. Dolly walks in easy...").
    const cleaned = rawLine.replace(beatCameraRe, (m) =>
      m.replace(/\[camera:\s*[^\]]+\]\s*/i, ''),
    );

    // Drop the warning-bell density header — it's an internal audit note,
    // not script content.
    if (/^⚠\s*source-density-warning/i.test(trimmed)) continue;

    if (!cleaned.trim()) {
      if (!lastWasBlank) out.push('');
      lastWasBlank = true;
      continue;
    }
    lastWasBlank = false;
    out.push(cleaned);
  }

  let prose = out.join('\n').trim();

  // Splice dialogue blocks in after the matching scene heading. Match
  // dialogue.startFrame against scene-heading regex; when no scene
  // heading is found, append at the end.
  if (dialogueBlocks.length > 0) {
    const dialogueByScene = groupDialogueByScene(dialogueBlocks);
    prose = injectDialogue(prose, dialogueByScene);
  }

  // Mirror the storyboard tab: every frame's sequence + shot type +
  // description belongs in the script too. The user reads this surface
  // as the canonical "what does this scene look like" — withholding
  // the per-frame beats here would force them to flip tabs to follow
  // the action.
  if (storyboardFrames.length > 0) {
    prose = injectStoryboard(prose, storyboardFrames);
  }

  return prose;
}

function groupDialogueByScene(
  blocks: DialogueBlock[],
): Map<string, DialogueBlock[]> {
  const byScene = new Map<string, DialogueBlock[]>();
  for (const block of blocks) {
    // Dialogue blocks don't carry an explicit scene id; fall back to a
    // synthetic key by ordered startFrame so we can append in chronological
    // order if no scene mapping exists.
    const key = `__order__`;
    const list = byScene.get(key) || [];
    list.push(block);
    byScene.set(key, list);
  }
  // Sort by startFrame so dialogue lands in the same chronological order
  // as the timeline.
  for (const list of byScene.values()) {
    list.sort((a, b) => a.startFrame - b.startFrame);
  }
  return byScene;
}

function formatDialogueLine(block: DialogueBlock): string {
  const character = (block.character || 'CHARACTER').toUpperCase();
  const text = (block.text || '').trim();
  if (!text) return '';
  return `\n    ${character}\n${text}\n`;
}

function injectDialogue(
  prose: string,
  dialogueByScene: Map<string, DialogueBlock[]>,
): string {
  // Without a per-scene mapping (current backend), append the full
  // dialogue track at the end under a clearly labelled section so it
  // still reads as a script extension rather than vanishing.
  const all = dialogueByScene.get('__order__') || [];
  if (all.length === 0) return prose;

  const dialogueText = all.map(formatDialogueLine).filter(Boolean).join('\n');
  if (!dialogueText.trim()) return prose;
  return `${prose}\n\n## Dialogue\n${dialogueText}`;
}

function injectStoryboard(prose: string, frames: StoryboardFrame[]): string {
  // Group frames by scene id so the script reads scene-by-scene the
  // same way the storyboard tab presents them. Within each scene the
  // frames are ordered by sequence number — same ordering the
  // storyboard grid uses.
  const byScene = new Map<string, StoryboardFrame[]>();
  for (const frame of frames) {
    const key = frame.sceneId || '__unsorted__';
    const list = byScene.get(key) || [];
    list.push(frame);
    byScene.set(key, list);
  }

  const sceneIds = Array.from(byScene.keys()).sort((a, b) => {
    if (a === '__unsorted__') return 1;
    if (b === '__unsorted__') return -1;
    return a.localeCompare(b, undefined, { numeric: true });
  });

  const sceneBlocks: string[] = [];
  for (const sceneId of sceneIds) {
    const list = (byScene.get(sceneId) || []).slice().sort(
      (a, b) => a.sequence - b.sequence,
    );
    if (list.length === 0) continue;
    const sceneHeading =
      sceneId === '__unsorted__'
        ? 'Storyboard frames'
        : `Scene ${sceneId.replace(/^scene_?/i, '').replace(/_/g, ' ')}`;
    const frameLines = list.map((frame) => {
      const shot = (frame.shotType || '').replace(/_/g, ' ').trim();
      const seq = `Frame ${frame.sequence}`;
      const head = shot ? `${seq} · ${shot}` : seq;
      const body = (frame.description || '').trim();
      return body ? `**${head}**\n${body}` : `**${head}**`;
    });
    sceneBlocks.push(`### ${sceneHeading}\n\n${frameLines.join('\n\n')}`);
  }

  if (sceneBlocks.length === 0) return prose;
  return `${prose}\n\n## Storyboard\n\n${sceneBlocks.join('\n\n')}`;
}
