import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { pillarsChanged } from './conversation-runtime.mjs';

const PROMPTS_DIR = path.join(path.dirname(fileURLToPath(import.meta.url)), 'socratic-prompts');
const SPOKE_FILES = Object.freeze({
  WORKSPACE_INTAKE: 'SPOKE_WORKSPACE_INTAKE.md',
  CHARACTER_LOOKS: 'SPOKE_CHARACTER_LOOKS.md',
  LOCATIONS_PROPS: 'SPOKE_LOCATIONS_PROPS.md',
  MEDIA_READINESS: 'SPOKE_MEDIA_READINESS.md',
});

const HYPOTHETICAL_RE = /\b(what if|maybe|perhaps|might|could we maybe|suppose)\b/i;
const ASPECT_RE = /\b(16:9|9:16|1:1|4:5|2:3|3:2|21:9|4:3|3:4)\b/;

function loadMarkdown(file) {
  try {
    return readFileSync(path.join(PROMPTS_DIR, file), 'utf8').replace(/\r\n?/g, '\n').trim();
  } catch {
    return '';
  }
}

/**
 * Mount the ~600-token Hub plus at most ONE lazy Spoke for the current turn's active gap.
 */
export function buildHubAndSpokePrompt(spoke = 'WORKSPACE_INTAKE') {
  const hub = loadMarkdown('00_HUB.md');
  const spokeFile = SPOKE_FILES[spoke] ?? SPOKE_FILES.WORKSPACE_INTAKE;
  const spokeText = loadMarkdown(spokeFile);
  return [hub, spokeText].filter(Boolean).join('\n\n---\n\n');
}

/**
 * Parse runtime duration in seconds from natural phrasing ("2:30", "two and a half minutes", "60 seconds", "90s").
 * Time math law: 1 beat ≈ 25 words ≈ 5 seconds ≈ 1 time point.
 */
export function parseRuntimeSeconds(text) {
  const src = String(text ?? '');
  const mmss = src.match(/\b(\d{1,2}):([0-5]\d)\b/);
  if (mmss && !ASPECT_RE.test(mmss[0])) {
    const secs = Number(mmss[1]) * 60 + Number(mmss[2]);
    if (secs > 0 && secs <= 86400) return secs;
  }
  if (/\btwo[- ]and[- ]a[- ]half[- ]minute/i.test(src)) return 150;
  if (/\bone[- ]and[- ]a[- ]half[- ]minute/i.test(src)) return 90;
  const minSec = src.match(/\b(\d{1,3})\s*(?:minutes?|mins?)\s*(?:and\s*)?(\d{1,2})\s*(?:seconds?|secs?|s)\b/i);
  if (minSec) return Number(minSec[1]) * 60 + Number(minSec[2]);
  const mins = src.match(/\b(\d{1,3}(?:\.\d+)?)\s*(?:minutes?|mins?)\b/i);
  if (mins) {
    const secs = Math.round(Number(mins[1]) * 60);
    if (secs > 0 && secs <= 86400) return secs;
  }
  const secs = src.match(/\b(\d{1,5})\s*(?:seconds?|secs?|s)\b/i);
  if (secs) {
    const val = Number(secs[1]);
    if (val > 0 && val <= 86400) return val;
  }
  return undefined;
}

export function timeMathForRuntime(runtimeSeconds) {
  if (!Number.isInteger(runtimeSeconds) || runtimeSeconds <= 0) return null;
  const target_time_points = Math.max(1, Math.round(runtimeSeconds / 5));
  const target_words = target_time_points * 25;
  return { runtime_seconds: runtimeSeconds, target_time_points, target_beats: target_time_points, target_words };
}

/**
 * Extract the 4 Core Workspace Pillars (output, aspect_ratio, scope/runtime_seconds, media_style)
 * from a user's message. Hypotheticals ("what if...") are flagged tentative and do not auto-branch.
 */
export function extractWorkspacePillars(text) {
  const src = String(text ?? '').trim();
  if (!src) return { tentative: false, pillars: {} };
  const tentative = HYPOTHETICAL_RE.test(src);
  const pillars = {};

  // Pillar 1: Output Type (film | trailer | social | comic | music_video)
  if (/\bmusic\s+video\b/i.test(src)) pillars.output = 'music_video';
  else if (/\b(?:trailer|teaser|promo\s+cut)\b/i.test(src)) pillars.output = 'trailer';
  else if (/\b(?:comic\s+book|comic\s+issue|graphic\s+novel|\bcomic\b)(?!\s+style)/i.test(src)) pillars.output = 'comic';
  else if (/\b(?:tiktok|reels?|shorts?|social\s+cut|vertical\s+cut|social\s+video)\b/i.test(src)) pillars.output = 'social';
  else if (/\b(?:full\s+film|feature\s+film|short\s+film|\bfilm\b|\bmovie\b)\b/i.test(src)) pillars.output = 'film';

  // Pillar 2: Aspect Ratio
  const explicitAspect = src.match(ASPECT_RE);
  if (explicitAspect) {
    pillars.aspect_ratio = explicitAspect[1];
  } else if (/\bvertical\b/i.test(src)) {
    pillars.aspect_ratio = '9:16';
  } else if (/\b(?:widescreen|horizontal)\b/i.test(src)) {
    pillars.aspect_ratio = '16:9';
  } else if (/\bsquare\b/i.test(src)) {
    pillars.aspect_ratio = '1:1';
  }

  // Pillar 3: Scope (Runtime & Scene Slice)
  const runtime_seconds = parseRuntimeSeconds(src);
  if (runtime_seconds !== undefined) pillars.runtime_seconds = runtime_seconds;
  const sceneRange = src.match(/\bscenes?\s+(\d+)\s*(?:to|through|-|–)\s*(\d+)\b/i);
  const sceneScope = src.match(/\b(?:just|only|for|cut\s+of)\s+the\s+([a-z0-9][a-z0-9\s'-]{2,40}?\s+(?:scene|sequence|fight|chase|opening|ending))\b/i);
  if (sceneRange) {
    pillars.scope_label = `Scenes ${sceneRange[1]}–${sceneRange[2]}`;
  } else if (sceneScope) {
    pillars.scope_label = sceneScope[1].trim().replace(/\b[a-z]/g, c => c.toUpperCase());
  }

  // Pillar 4: Media Style (major visual medium shifts)
  if (/\banime\b/i.test(src)) pillars.media_style = 'anime';
  else if (/\b(?:comic\s+book\s+style|comic\s+style|cel[- ]shaded|inked\s+comic)\b/i.test(src)) pillars.media_style = 'comic_book';
  else if (/\b(?:live[- ]action|photorealistic|real\s+life|realistic\s+live)\b/i.test(src)) pillars.media_style = 'live_action';
  else if (/\bnoir\b/i.test(src)) pillars.media_style = 'noir';

  return { tentative, pillars };
}

/**
 * Compute Two-Horizon Gaps:
 * - Horizon 1: Immediate workspace blockers (unset 4 pillars or missing fields in active slice)
 * - Horizon 2: Downstream reuse count across time points so one question solves both horizons
 */
export function auditWorkspaceAndGraphGaps({ conversation = null, nodes = [] } = {}) {
  const missingPillars = [];
  if (!conversation?.workspace_id || !conversation?.output) missingPillars.push('output');
  if (!conversation?.workspace_id || !conversation?.aspect_ratio) missingPillars.push('aspect_ratio');
  if (conversation?.output && ['music_video', 'trailer', 'social'].includes(conversation.output) && !conversation.runtime_seconds) {
    missingPillars.push('runtime_seconds');
  }

  if (missingPillars.length > 0) {
    return {
      spoke: 'WORKSPACE_INTAKE',
      horizon1: { kind: 'workspace_pillars', missing: missingPillars },
      horizon2: null,
      question: missingPillars.includes('output')
        ? 'What are we working on first—a film, trailer, music video, social cut, or comic book—and what aspect ratio or visual style do you want?'
        : missingPillars.includes('aspect_ratio')
          ? `What aspect ratio should this ${conversation.output.replace('_', ' ')} use (for example 16:9 widescreen or 9:16 vertical), and do you have a target duration or visual style in mind?`
          : `What target runtime should we size this ${conversation.output.replace('_', ' ')} to?`,
    };
  }

  // Scan graph nodes for hollow fields and rank by downstream time_points reuse count (Horizon 2)
  const hollow = [];
  for (const node of nodes) {
    if (!node || typeof node !== 'object') continue;
    const reuseCount = Array.isArray(node.time_points) ? node.time_points.length : 0;
    if (node.kind === 'characters' && !String(node.appearance ?? '').trim()) {
      hollow.push({ kind: 'characters', id: node.id ?? node.node, name: node.name, missing: ['appearance', 'wardrobe'], reuseCount });
    } else if (node.kind === 'locations' && !String(node.description ?? '').trim()) {
      hollow.push({ kind: 'locations', id: node.id ?? node.node, name: node.name, missing: ['description', 'lighting'], reuseCount });
    } else if (node.kind === 'props' && !String(node.description ?? node.appearance ?? '').trim()) {
      hollow.push({ kind: 'props', id: node.id ?? node.node, name: node.name, missing: ['appearance'], reuseCount });
    }
  }
  hollow.sort((a, b) => b.reuseCount - a.reuseCount);

  if (hollow.length > 0) {
    const top = hollow[0];
    const spoke = top.kind === 'characters' ? 'CHARACTER_LOOKS' : 'LOCATIONS_PROPS';
    const reuseNote = top.reuseCount > 1 ? ` (which reappears across ${top.reuseCount} story beats)` : '';
    const question = top.kind === 'characters'
      ? `To lock in **${top.name}**${reuseNote}, what do they look like and wear, and do you have a photo, actor, or drawing to start from?`
      : `To lock in **${top.name}**${reuseNote}, what does the space look like and how is it lit, or do you have a reference image to start from?`;
    return {
      spoke,
      horizon1: { kind: top.kind, target: top.id, name: top.name, missing: top.missing },
      horizon2: { reuseCount: top.reuseCount, sharedNodes: hollow.slice(0, 3).map(h => h.name) },
      question,
    };
  }

  return {
    spoke: 'MEDIA_READINESS',
    horizon1: { kind: 'media_ready', missing: [] },
    horizon2: null,
    question: `Your **${conversation.title}** workspace has its core details in place—would you like to generate the cover or preview character and location references next?`,
  };
}

/**
 * Evaluate a user turn against the active conversation's 4 pillars:
 * - If the conversation is unbound and has enough pillars (output + aspect_ratio, or defaults when switching output), binds in place.
 * - If the conversation is ALREADY bound to a workspace and the user states a change to ANY of the 4 pillars
 *   (output, aspect_ratio, scope/runtime_seconds, media_style), automatically defers/spawns a new workspace conversation!
 */
export async function routeTurnWorkspace({ conversations, person, project, conversation, text }) {
  if (!conversations || !conversation) return null;
  const { tentative, pillars } = extractWorkspacePillars(text);
  if (tentative || Object.keys(pillars).length === 0) return null;

  // When an established workspace exists, check if any of the 4 pillars changed.
  if (conversation.workspace_id) {
    const diff = pillarsChanged(conversation, pillars);
    if (!diff.changed) return null;
    return conversations.deferOrConfigure(person, project, conversation.id, pillars);
  }

  // For an unbound conversation, bind as soon as output + aspect_ratio are known (or default comic to 2:3 / film & trailer to 16:9 if output is explicit).
  const output = pillars.output ?? conversation.output;
  if (!output) return null;
  const defaultAspect = output === 'comic' ? '2:3' : output === 'social' ? '9:16' : '16:9';
  const aspect_ratio = pillars.aspect_ratio ?? conversation.aspect_ratio ?? defaultAspect;
  return conversations.deferOrConfigure(person, project, conversation.id, {
    ...pillars,
    output,
    aspect_ratio,
  });
}
