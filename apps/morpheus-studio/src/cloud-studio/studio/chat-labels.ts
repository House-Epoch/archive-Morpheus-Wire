import type { ToolChip } from './ChatMessage.tsx';

/** A chip's plain words: [while the call runs, once it is done]. */
type Pair = [string, string];

/** The chips the Studio always shows, by tool name. */
export const LABELS: Record<string, Pair> = {
  projects: ['Checking your projects', 'Checked your projects'],
  add_source: ['Working on your scene', 'Worked on your scene'],
  graph_note: ['Working on your note', 'Noted'],
  graph_find: ['Looking through your story', 'Read your story'],
  graph_node: ['Looking through your story', 'Read part of your story'],
  graph_window: ['Looking through your story', 'Read part of your story'],
  graph_flags: ['Checking your story for problems', 'Checked your story for problems'],
  build_graph: ['Getting ready', 'Ready to approve'],
  build_graph_status: ['Checking the build', 'Checked the build'],
  workspace: ['Checking what you have made', 'Checked what you have made'],
  media: ['Checking your images and video', 'Checked your images and video'],
  wave: ['Working out the cost', 'Worked out the cost'],
  generate_image: ['Getting your image ready', 'Image ready to approve'],
};
/** The rest of the tool list (N45): a plain label for each, so no chip is ever empty. A tool missing here gets GENERIC. */
const MORE: Record<string, Pair> = {
  cover: ['Working on your cover', 'Worked on your cover'],
  fill_fields: ['Filling in the details', 'Filled in the details'],
  states: ['Working on the looks', 'Worked on the looks'],
  review: ['Reviewing your story', 'Reviewed your story'],
  read_skill: ['Looking up the steps', 'Looked up the steps'],
  skill: ['Getting the right steps', 'Got the right steps'],
  image_status: ['Checking your image', 'Checked your image'],
};
/** A projects call that stores something: the chip reads as a save (N45). Keyed by the action argument. */
const PROJECT_SAVES: Record<string, Pair> = {
  making: ["Saving what we're making", "Saved what we're making"],
  create: ['Saving your project', 'Saved your project'],
  rename: ['Saving your project', 'Saved your project'],
  archive: ['Saving your project', 'Saved your project'],
  unarchive: ['Saving your project', 'Saved your project'],
};
export const GENERIC: Pair = ['Working on it', 'Done'];
const FAILED: Record<string, string> = {
  add_source: "Couldn't work on your scene", graph_note: "Couldn't work on your note", build_graph: "Couldn't prepare your story graph",
  wave: "Couldn't work out the cost", generate_image: "Couldn't get your image ready",
};
/** True for a tool whose chip is an action the person can see as done or failed (the summary of a folded turn). */
export const isActionTool = (name: string) => name in FAILED;

/** The folded summary of a finished turn: its last action tool, else its last counted tool, else "Read your story". `counted` = visible, non-failed tools in order. */
export function summaryLabel(counted: Pick<ToolChip, 'name' | 'state' | 'args'>[]): string {
  const action = [...counted].reverse().find(t => isActionTool(t.name));
  const pick = action ?? counted[counted.length - 1];
  return pick ? chipLabel(pick) : 'Read your story';
}

/** The `action` argument of a tool call, read from its stored JSON arguments ('' when there is none). */
const actionOf = (args?: string) => {
  try { const a = JSON.parse(args || '{}'); return typeof a?.action === 'string' ? a.action : ''; } catch { return ''; }
};

/** The plain label of one chip, by its tool, its state and its action: never an empty string (N45). */
export function chipLabel(t: Pick<ToolChip, 'name' | 'state' | 'args'>): string {
  const action = actionOf(t.args);
  const save = t.name === 'projects' ? PROJECT_SAVES[action] : undefined;
  const [running, done] = save ?? LABELS[t.name] ?? MORE[t.name] ?? GENERIC;
  // A call that never ran (round cap, budget, deadline) is "Not run", not a failure (N41).
  if (t.state === 'running') return running + '…';
  if (t.state === 'ok') return done;
  if (t.state === 'skipped') return 'Not run';
  if (save && action === 'making') return "Couldn't save what we're making";
  return FAILED[t.name] ?? "Couldn't finish that";
}
