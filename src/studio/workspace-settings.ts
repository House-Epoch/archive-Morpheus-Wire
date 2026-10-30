// The chat header's workspace slate (WorkspaceHeader.tsx) in plain data, so the Studio's node tests read it without React.

export type HeaderConversation = {
  id: string; title: string; workspace_id: string | null; output?: string | null; aspect_ratio?: string | null; media_style?: string | null;
  style_label?: string | null; scope_label?: string | null;
  // The style reference sheet (a media id on the story's look node, role style_ref) and the look in words.
  style_ref?: string | null; style_line?: string | null;
};

const OUTPUT_LABELS: Record<string, string> = { film: 'Film', trailer: 'Trailer', social: 'Social', comic: 'Comic', music_video: 'Music video' };
// A look id (media_style_ink_wash) in plain words (Ink wash).
const lookLabel = (value?: string | null) => {
  const words = value ? value.replace(/^media_style_/, '').replace(/[_-]+/g, ' ').trim() : '';
  return words ? words[0].toUpperCase() + words.slice(1) : null;
};

export type Setting = { key: string; label: string; value: string | null; set: string; change: string; sheet: boolean };
/**
 * The workspace settings, each set or not, with what the composer offers to send for each (the person's own words, editable).
 * sheet: the Style cell opens the style reference sheet instead of asking, once one is set.
 */
export function workspaceSettings(c: HeaderConversation | null): Setting[] {
  const output = c?.output ? OUTPUT_LABELS[c.output] ?? c.output : null;
  const sheet = Boolean(c?.style_ref);
  return [
    { key: 'scope', label: 'Scope', value: c?.scope_label || null, set: "Let's set the scope.", change: 'Change the scope.', sheet: false },
    { key: 'aspect', label: 'Aspect ratio', value: c?.aspect_ratio ?? null, set: "Let's set the aspect ratio.", change: 'Change the aspect ratio.', sheet: false },
    { key: 'style', label: 'Style', value: lookLabel(c?.media_style) ?? c?.style_label ?? (sheet ? 'From your picture' : null),
      set: "Let's set the style.", change: 'Change the style.', sheet },
    { key: 'output', label: 'Output', value: output, set: "Let's choose the output: a film, a trailer or a comic.", change: 'Change the output.', sheet: false },
  ];
}
// A menu row's second line: what that conversation's workspace holds, in plain words.
export const workspaceSummary = (c: HeaderConversation) => workspaceSettings(c).filter(s => s.value).map(s => s.value).join(', ') || 'No settings yet';
