import { createHash } from 'node:crypto';
import { reference } from '../tools/data.js';
import { atomClass } from '../vault/kinds.js';
import { resolveBlockAppearances } from './temporal-appearance.js';
import { composeGenerationPrompt, resolveMediaStylePrefix } from './media-style.js';

// The desktop media program, ported (pinned Electron 49b5ca9): reference plates (pipeline/media/reference_prompts.py,
// reference_plates.py), the moodboard (moodboard.py), Director Boards and clips (directing/director_boards.py), comic
// pages (R_templates/comic_page.md), clip edits (media/clip_edit.py), master audio (media/audio_sync.py) and voiceover
// (media/voiceover.py). Every plan compiles a provider request; nothing here dispatches. Model ids, sizes, presets and
// ingredient order are the desktop's, not chosen by the host.
// model is the Higgsfield MCP catalog id the provider call names (models_explore, checked 2026-10-16); desktop_model is the
// Higgsfield CLI id the desktop passes where the two differ. tool is the provider tool, media_role the medias[] role of an
// image input. Higgsfield video models default to 720p, so every video route names 480p standard bitrate explicitly.
const SOUL2 = 'soul_2', Z_IMAGE = 'z_image', GPT = 'gpt_image_2_5', NANO = 'nano_banana_2_1';
const IMAGE = { tool: 'generate_image', media_role: 'image_references' };
const soul = (ratio, extra = {}) => ({ ...IMAGE, model: SOUL2, desktop_model: 'text2image_soul_v2', args: { aspect_ratio: ratio, quality: '2k' }, ...extra });
// Nik 2026-10-18: Nano Banana 2.1 is the preferred model for every edit / multi-ingredient image, even at 1.5 vs GPT medium 0.5.
const edit = ratio => ({ ...IMAGE, model: NANO, args: { aspect_ratio: ratio }, fallback: GPT, fallback_args: { variant: 'flare', aspect_ratio: ratio, quality: 'medium' } });
export const VIDEO_RESOLUTION = '480p';
export const ROUTES = Object.freeze({
  person_base: soul('3:4', { fallback: Z_IMAGE, fallback_args: { aspect_ratio: '3:4' } }),
  person_age: edit('3:4'), wardrobe: edit('3:4'), condition: edit('3:4'),
  prop_base: { ...IMAGE, model: Z_IMAGE, args: { aspect_ratio: '1:1' }, fallback: SOUL2, fallback_args: { aspect_ratio: '1:1', quality: '2k' } },
  prop_mode: edit('1:1'),
  place_base: soul('16:9', { fallback: Z_IMAGE, fallback_args: { aspect_ratio: '16:9' } }),
  place_landmark: edit('16:9'), sublocation: edit('16:9'), tour: edit('21:9'),
  moodboard_sample: soul('16:9', { fallback: Z_IMAGE, fallback_args: { aspect_ratio: '16:9' } }),
  // director_boards.py: --variant flare --quality high --resolution 4k; the fallback keeps 4k.
  director_board: { ...IMAGE, model: GPT, args: { variant: 'flare', quality: 'high', resolution: '4k', aspect_ratio: '16:9' }, fallback: NANO, fallback_args: { resolution: '4k', aspect_ratio: '16:9' } },
  // Grok Video 1.5 runs 2–15 s with no native audio: a clip that falls back is silent and at most 15 s.
  clip: { tool: 'generate_video', media_role: 'image_references', model: 'seedance_2_5', api_path: 'bytedance/seedance-2.5/reference-to-video',
    args: { mode: 'omni_reference', resolution: VIDEO_RESOLUTION, bitrate_mode: 'standard', generate_audio: true },
    fallback: 'grok_video_v15', fallback_args: { resolution: VIDEO_RESOLUTION }, fallback_max_seconds: 15 },
  // Seedance video_edit bills by the source segment and ignores duration and aspect_ratio. Kling's cheapest mode is std.
  clip_edit: { tool: 'generate_video', media_role: 'image_references', video_role: 'video_references', model: 'seedance_2_5', api_path: 'bytedance/seedance-2.5/video-edit',
    args: { mode: 'video_edit', resolution: VIDEO_RESOLUTION, bitrate_mode: 'standard', generate_audio: true },
    fallback: 'kling_video_edit', fallback_args: { mode: 'std' } },
  comic_page: { ...IMAGE, model: GPT, args: { variant: 'flare', aspect_ratio: '2:3' }, fallback: NANO, fallback_args: { aspect_ratio: '2:3' } },
  // cover_art.py: the 2:3 one-sheet. An edit from the leads' plates with the moodboard last; without a style reference a
  // first image from text (Z Image has no 2:3, so its fallback is the nearest portrait).
  cover_edit: { ...IMAGE, model: NANO, args: { aspect_ratio: '2:3', resolution: '2k' }, fallback: GPT, fallback_args: { variant: 'flare', aspect_ratio: '2:3', quality: 'high', resolution: '2k' } },
  cover_base: soul('2:3', { fallback: Z_IMAGE, fallback_args: { aspect_ratio: '3:4' } }),
  // The desktop's ElevenLabs v4 is the elevenlabs engine of Higgsfield's text2speech_v2; voice_id comes from the reviewed voice.
  voiceover: { tool: 'generate_audio', model: 'text2speech_v2', desktop_model: 'elevenlabs_v4', args: { variant: 'elevenlabs', voice_type: 'preset' },
    fallback: 'seed_audio', fallback_args: { voice_type: 'preset' } },
});
export const VIDEO_MODELS = new Set(['seedance_2_5', 'grok_video_v15', 'kling_video_edit']);

// The provider arguments a plan hands prepare_provider_job: { params: { model, ...route args } }, the prompt at params.prompt.
export function providerArguments(route, extra = {}, fallbackExtra = {}) {
  if (!route?.model) return null;
  return {
    tool: route.tool, prompt_field: 'params.prompt',
    arguments: { params: { model: route.model, ...route.args, ...extra } },
    ...(route.fallback ? { fallback_arguments: { params: { model: route.fallback, ...route.fallback_args, ...fallbackExtra } } } : {}),
  };
}
// Each plan input in submission order, with the medias[] role it takes. The value is filled with a Higgsfield media_id
// (media_import_url) or the job_id of the Higgsfield generation that made the asset; a Morpheus asset_id is not accepted there.
const mediaRole = (route, i) => (i.role === 'video' ? route.video_role || 'video_references' : route.media_role || 'image_references');
export const providerMedias = (route, inputs) => (route?.model ? inputs.map(i => ({ role: mediaRole(route, i), asset_id: i.asset_id, input: i.role })) : []);

// reference_prompts.py, verbatim.
export const CAST_BASE_LEAD = 'White gray gradient background fullbody image of this character in safe undergarments, neutral pose.';
export const CAST_BASE_GUARD = 'Hands empty and relaxed at the sides; no props, outerwear, uniform or work gear.';
export const CAST_AGE_LOCK = 'Edit only age-authorized physical characteristics. Preserve recognizable facial identity, species, permanent anatomy, marks, and canonical coloring. ' +
  'One full-body age identity reference, head to toe, neutral pose, plain background.';
export const CAST_STATE_LOCK = 'Use the supplied cast image as absolute authority for age and permanent appearance. Change only the exact authored wardrobe, carried objects, ' +
  'headware/hair styling that is clothing-level, and temporary surface condition (wet cloth, dirt, damp hems). Do not change age, face shape, facial features, skin, body ' +
  'proportions, species, permanent anatomy, marks, or canonical coloring. Ignore any wording that would age, youth, or redesign the person - keep the input person exactly. ' +
  'One full-body wardrobe/state reference, same person and age as the input image, neutral pose, plain background.';
export const CAST_CONDITION_LEAD = 'Edit image: keep the same person, outfit, pose, framing and background; apply only this condition to them.';
export const PROP_LEAD = 'One clear object identity reference, square composition, no people, plain background.';
export const PROP_MODE_LEAD = 'One clear object-state identity reference, square composition, no people, plain background.';
export const LOCATION_LEAD = 'One empty wide establishing identity reference, landscape 16:9, no people.';
export const STYLE_NOTE = 'The image stamped STYLE REFERENCE is a palette, light and texture guide only: never copy its content or its stamp.';
const DEGREE_BEARINGS = ['000', '060', '120', '180', '240', '300'];
const DEGREE_CELL_SLOTS = ['top left', 'top middle', 'top right', 'bottom left', 'bottom center', 'bottom right'];
const WARDROBE_GARMENT_KEYS = ['headware', 'headwear', 'top', 'bottoms', 'footware', 'footwear', 'accessory', 'accessories'];
const WARDROBE_LABEL_KEYS = new Set(['culture_id', 'register', 'faction_id', 'dress_source']);

const template = path => (reference.files.find(f => f.path === path)?.text || '').replace(/\r\n/g, '\n').trim();
// R_templates/edit_age_change.md and edit_outfit_change.md through edit_presets.render_preset.
export const ageChangePrompt = slot => template('pipeline/prompts/R_templates/edit_age_change.md').replace('{age_of_life}', String(slot || '').trim() || 'this age of life');
export const outfitChangePrompt = () => template('pipeline/prompts/R_templates/edit_outfit_change.md');
export const boardPreset = () => template('skills/frame_director/director_board_preset.md');

const text = v => (v == null ? '' : String(v).trim());
const SOURCING = /\b(source|authored)\b/i;
export function unsourced(value) {
  const kept = [];
  for (let sentence of text(value).split(/(?<=[.!?])\s+/)) {
    if (SOURCING.test(sentence)) {
      const head = sentence.includes(';') ? sentence.split(';')[0].trim() : '';
      sentence = !head || SOURCING.test(head) ? '' : head + '.';
    }
    if (sentence) kept.push(sentence);
  }
  return kept.join(' ').trim();
}
const empty = v => v == null || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);
export const renderValue = v => Array.isArray(v) ? v.filter(x => !empty(x)).map(renderValue).join(', ')
  : v && typeof v === 'object' ? Object.entries(v).filter(([, x]) => !empty(x)).map(([k, x]) => k + ': ' + renderValue(x)).join('; ') : unsourced(v);
export const fieldLines = fields => Object.entries(fields).filter(([, v]) => !empty(v)).map(([k, v]) => k + ': ' + renderValue(v)).filter(l => !l.endsWith(': ')).join('\n');
const detailLines = (row, keys) => keys.flatMap(k => {
  const v = row[k];
  if (k === 'wardrobe') { const w = wardrobeLine(v); return w ? ['wardrobe: ' + w] : []; }
  if (v && typeof v === 'object') return [];
  return empty(v) ? [] : [k.replace(/_/g, ' ') + ': ' + String(v).trim().replace(/\.$/, '')];
});
function wardrobeLine(v) {
  if (!v || typeof v !== 'object') return text(v);
  const worn = WARDROBE_GARMENT_KEYS.filter(k => text(v[k]) && !WARDROBE_LABEL_KEYS.has(k)).map(k => k + ': ' + v[k]).join(', ');
  const extras = Object.entries(v).filter(([k, x]) => !WARDROBE_GARMENT_KEYS.includes(k.toLowerCase()) && !WARDROBE_LABEL_KEYS.has(k.toLowerCase()) && (typeof x !== 'object' || x === null) && text(x))
    .map(([k, x]) => k + ': ' + x).join(', ');
  return [worn, extras].filter(Boolean).join(', ');
}
const withNote = (parts, note) => [...parts, ...(text(note) ? ['Director note: ' + text(note)] : [])].filter(Boolean).join('. ');
const noteLine = note => (text(note) ? 'Director note: ' + text(note) : '');

// ---------------------------------------------------------------- the vault as the planner reads it
const list = v => (Array.isArray(v) ? v : v == null ? [] : [v]).filter(x => typeof x === 'string' && x);
export function planningView(vault) {
  const nodes = new Map(vault.nodes.map(n => [n.cid, n]));
  const title = n => n?.fields?.name || n?.fields?.title || n?.title || n?.cid;
  const plates = n => (n?.media || []).filter(m => m.role === 'reference');
  const plateOf = (n, plate = 'base', slug = null) => plates(n).find(m => (m.plate || 'base') === plate && (slug == null || m.slug === slug) && m.current !== false) || null;
  const style = vault.nodes.flatMap(n => n.media || []).find(m => m.role === 'style_guide' && m.current !== false) || null;
  const deps = (n, cls) => list(n?.fields?.depends_on).map(d => nodes.get(d)).filter(d => d && atomClass(d.type) === cls);
  return { vault, nodes, title, plateOf, style, deps };
}

// Media waits for the six confirmed levels on a vault project (and for the story stage on a v1.5 project).
export function gate(vault, stageStatus) {
  if (vault.skeleton === 'vault-v1') {
    const missing = vault.levels.filter(l => l.status !== 'confirmed').map(l => 'level ' + l.level + ' pass');
    if (missing.length) throw refused('Media is planned after the six levels are confirmed and the graph has been shown', missing);
  } else if (stageStatus !== 'completed') throw refused('Media is planned after the story stage is completed', ['story stage']);
}
export const refused = (reason, missing = [], extra = {}) => Object.assign(Error('PLAN_REFUSED'), { status: 409, category: 'invalid_input', details: { reason, missing, ...extra } });

// itemKey names the wave item this plan is (waves.js); prepare_provider_job takes it with the approved wave's id.
const job = ({ kind, stage, route, preset, details, prompt, inputs = [], association = null, notes = [], params = {}, fallbackParams = {}, itemKey = null }) => ({
  kind: 'morpheus.media_plan/v1', job: kind, stage, provider: 'higgsfield', route: ROUTES[route] ? { name: route, ...ROUTES[route] } : route,
  prompt, inputs,
  // What prepare_provider_job takes: the style sentence is added there from the project, so preset and details are the rest.
  prepare: { provider: 'higgsfield', stage, preset, details, ...(itemKey ? { item_key: itemKey } : {}), ...(providerArguments(ROUTES[route], params, fallbackParams) || {}),
    ...(ROUTES[route] ? { medias: providerMedias(ROUTES[route], inputs) } : {}) },
  ...(association ? { association } : {}), ...(notes.length ? { notes } : {}),
});
const input = (role, m) => ({ role, asset_id: m.asset_id, ...(m.plate ? { plate: m.plate } : {}), ...(m.slug ? { slug: m.slug } : {}) });

// ---------------------------------------------------------------- reference plates
export const plateKey = (cid, plate = 'base', slug) => 'plate:' + cid + ':' + plate + (slug ? ':' + slug : '');
export function planPlate(view, styleSentence, { target, plate = 'base', slug, note = '' }) {
  const n = view.nodes.get(target);
  if (!n) throw refused('No note ' + target);
  const cls = atomClass(n.type), name = view.title(n), f = n.fields || {};
  const needStyle = () => { if (!view.style) throw refused('Render the style moodboard first: every edit carries it as its last input image', ['a current style_guide']); return view.style; };
  const editOf = (base, why) => { if (!base) throw refused('A state plate is edited from its base; render the base first', [why]); return [input('base', base), input('style', needStyle())]; };
  const assoc = (cid, p, s) => ({ role: 'reference', cid, association_meta: { plate: p, ...(s ? { slug: s } : {}) } });
  const finish = (lead, body, route, inputs, a) => {
    const details = inputs.length ? body + ' ' + STYLE_NOTE : body;
    return job({ kind: 'plate', stage: 'references', route, preset: lead, details, prompt: composeGenerationPrompt(styleSentence, lead, details), inputs, association: a,
      itemKey: plateKey(target, plate, slug) });
  };
  if (cls === 'character') {
    if (plate === 'base') {
      const species = view.deps(n, 'existence')[0];
      const fields = Object.fromEntries(Object.entries({
        name, label: f.label, description: n.body, appearance: f.appearance, physical_description: f.physical_description,
        ...(empty(f.color) ? { phenotype: f.phenotype } : { color: f.color }), build: f.build, face: f.face, hair: f.hair, marks: f.marks,
        ...(empty(f.genotype) ? { species: f.species } : { genotype: f.genotype }), gender: f.gender, spc_name: species ? view.title(species) : undefined, spc_general: species?.body,
      }).filter(([, v]) => !empty(v)));
      if (!empty(f.body)) fields.body = f.body;
      return finish(CAST_BASE_LEAD, [fieldLines(fields), CAST_BASE_GUARD, noteLine(note)].filter(Boolean).join('\n'), 'person_base', [], assoc(n.cid, 'base'));
    }
    if (plate === 'age') {
      const age = (Array.isArray(f.ages) ? f.ages : []).find(a => a?.slug === slug);
      if (!age) throw refused(n.cid + ' has no age ' + slug + ' in fields.ages');
      const lead = [ageChangePrompt('the exact age of life authored below'), CAST_AGE_LOCK].join('\n');
      const body = [fieldLines({ age: age.age, build: age.build, height: age.height, face: age.face, hair: age.hair, marks: age.marks }), noteLine(note)].filter(Boolean).join('\n');
      return finish(lead, body, 'person_age', editOf(view.plateOf(n, 'base'), n.cid + ' base plate'), assoc(n.cid, 'age', slug));
    }
  }
  if (cls === 'wardrobe') {
    const owner = view.deps(n, 'character')[0];
    if (!owner) throw refused(n.cid + ' depends_on no character');
    if (plate === 'base') {
      // The outfit is edited from the age plate when the wardrobe names that age, else from the character's base.
      const from = f.age ? view.plateOf(owner, 'age', f.age) : view.plateOf(owner, 'base');
      const carried = list(f.carried).map(c => { const p = view.nodes.get(c); return p ? (view.title(p) + ': ' + unsourced(p.body || p.fields?.appearance || '')).replace(/: $/, '') : c; }).join('; ');
      const wardrobe = f.wardrobe && typeof f.wardrobe === 'object' ? Object.fromEntries(Object.entries(f.wardrobe).filter(([k]) => !WARDROBE_LABEL_KEYS.has(k))) : (f.wardrobe || n.body);
      const lead = [outfitChangePrompt(), CAST_STATE_LOCK].join('\n');
      const body = [fieldLines({ wardrobe, carried, condition: undefined }), noteLine(note)].filter(Boolean).join('\n');
      return finish(lead, body, 'wardrobe', editOf(from, f.age ? owner.cid + ' age ' + f.age + ' plate' : owner.cid + ' base plate'), assoc(n.cid, 'base'));
    }
    if (plate === 'condition') {
      const c = (Array.isArray(f.conditions) ? f.conditions : []).find(x => x?.slug === slug);
      if (!c) throw refused(n.cid + ' has no condition ' + slug);
      return finish(CAST_CONDITION_LEAD, [fieldLines({ condition: c.label }), noteLine(note)].filter(Boolean).join('\n'), 'condition',
        editOf(view.plateOf(n, 'base'), n.cid + ' wardrobe plate'), assoc(n.cid, 'condition', slug));
    }
  }
  if (cls === 'prop') {
    const modes = Array.isArray(f.modes) ? f.modes : [];
    if (plate === 'base') {
      const details = detailLines({ name, description: n.body, function: f.function }, ['name', 'label', 'description', 'function', 'appearance']);
      if (modes.length) details.push('modes: ' + modes.map(m => (m.title || m.slug) + ': ' + (m.appearance || m.description || '')).map(s => s.replace(/: $/, '')).join('; '));
      return finish(PROP_LEAD, withNote(details, note) || name, 'prop_base', [], assoc(n.cid, 'base'));
    }
    if (plate === 'mode') {
      const m = modes.find(x => x?.slug === slug);
      if (!m) throw refused(n.cid + ' has no mode ' + slug);
      return finish(PROP_MODE_LEAD, withNote([m.appearance || m.description || m.title], note), 'prop_mode', editOf(view.plateOf(n, 'base'), n.cid + ' base plate'), assoc(n.cid, 'mode', slug));
    }
  }
  if (cls === 'location') {
    const place = { name, description: n.body };
    if (plate === 'base') return finish(LOCATION_LEAD, withNote(detailLines(place, ['name', 'label', 'description']), note) || n.cid, 'place_base', [], assoc(n.cid, 'base'));
    if (plate === 'place') {
      const sub = (Array.isArray(f.places) ? f.places : []).find(x => x?.slug === slug);
      if (!sub) throw refused(n.cid + ' has no place ' + slug + ' in fields.places');
      const details = ['Main location: ' + name + (n.body ? ' — ' + n.body : ''), ...detailLines({ name: sub.title, description: sub.description }, ['name', 'label', 'description'])];
      return finish(LOCATION_LEAD, withNote(details, note), 'sublocation', editOf(view.plateOf(n, 'base'), n.cid + ' base plate'), assoc(n.cid, 'place', slug));
    }
    if (plate === 'tour') {
      const family = f.radial && !f.orbital ? 'radial' : f.orbital && !f.radial ? 'orbital' : f.has_exterior && !f.has_interior ? 'orbital' : 'radial';
      const bag = Object.fromEntries(Object.entries(f[family] || {}).map(([k, v]) => [String(k).replace(/^(rad|orb)_/, '').padStart(3, '0'), text(v)]));
      const cells = DEGREE_BEARINGS.map((b, i) => '[' + DEGREE_CELL_SLOTS[i] + ' cell: ' + family + ' ' + b + '° (' + (family === 'radial' ? 'from the centre looking out' : 'from outside looking in') + ')' + (bag[b] ? ' — ' + bag[b] + ']' : ']')).join(', ');
      const wrap = family === 'orbital' ? 'orbital (from outside looking in)' : 'radial (from the centre looking out)';
      const details = [...detailLines(place, ['name', 'label', 'description']), 'Tour this place as the authored Story Atom ' + wrap + ' degree views on a 21:9 2x3 grid. Segment and label each cell. ' + cells + '. Preserve layout identity across the cells. No people'].join('. ');
      return finish('', details, 'tour', editOf(view.plateOf(n, 'base'), n.cid + ' base plate'), assoc(n.cid, 'tour'));
    }
  }
  throw refused('No ' + plate + ' plate for a ' + n.type + ' (plates: character base/age, wardrobe base/condition, prop base/mode, location base/place/tour)');
}

// ---------------------------------------------------------------- moodboard
const SCENE_KINDS = [
  ['a wide exterior: a rain-slicked city street at dusk', 'a wide exterior: a rocky coastline under gathering storm clouds', 'a wide exterior: a fishing harbor with moored boats at golden hour', 'a wide exterior: a snowy mountain village at blue hour'],
  ['an interior: a cluttered artisan workshop with tools on the walls', 'an interior: a quiet kitchen in soft morning light', 'an interior: a library aisle between tall wooden shelves', 'an interior: a dim candlelit hall with stone columns'],
  ['people: a close portrait of an adult stranger lit by a window', 'people: two adults talking at a cafe table, medium shot', 'people: adults waiting on a crowded train platform', 'people: an adult walking alone through a market, full figure'],
  ['nature: a sunlit forest clearing between tall trees', 'nature: a still lake at dawn with mist on the water', 'nature: a field of tall grass under a wide sky', 'nature: an overgrown glass greenhouse full of plants'],
  ['night light: a neon-lit alley after rain', 'night light: a busy night market under hanging lamps', 'night light: a rooftop over a dense city skyline at night', 'night light: a lone streetlamp on an empty road'],
  ['close detail: a still life of fruit, glassware and cloth on a wooden table', 'close detail: weathered hands holding an old brass instrument', 'close detail: worn leather, metal and fabric textures side by side', 'close detail: a desk of paper, ink and small objects in raking light'],
];
// One scene of each kind, picked by the project's seed. The desktop seeds Python's random.Random; the cloud uses
// SHA-256 of the same seed, so the set is stable per project but may differ from a desktop run of the same project.
export function planMoodboard(styleSentence, { seed, look = '', visual_style = '' }) {
  return SCENE_KINDS.map((kind, i) => {
    const subject = kind[createHash('sha256').update(seed + ':' + i).digest()[0] % kind.length];
    const prompt = (styleSentence + ' ' + look + ' ' + visual_style + ' ' + subject + '. One single standalone frame rendered fully in this media style: its palette, light, texture ' +
      'and rendering. Adults only when people appear. No panels, no borders, no text, no logos, no watermark.').replace(/ {2,}/g, ' ').trim();
    return { ...job({ kind: 'moodboard_sample', stage: 'moodboard', route: 'moodboard_sample', preset: '', details: prompt.slice(styleSentence.length).trim(), prompt, itemKey: 'moodboard:' + (i + 1) }),
      sample: i + 1, subject };
  });
}

// ---------------------------------------------------------------- Director Boards and clips
export const CLIP_MAX_SECONDS = 30, CLIP_MIN_SECONDS = 4, SHOTS_PER_BOARD = 6, CELL_DIRECTION_CHARS = 1400, BOARD_PROMPT_CHARS = 31000, MAX_REFERENCES = 13, FRAME_RATE = 24;
export const COVERAGE = [['wide establishing', 'eye level', 'slow push-in'], ['medium', 'eye level', 'tracking with the action'], ['close-up', 'slightly low angle', 'static'],
  ['over-the-shoulder', 'eye level', 'gentle pan'], ['medium-wide', 'high angle', 'crane down'], ['close-up', 'eye level', 'slow dolly out']];
export const ANCHOR_LABELS = ['1. ESTABLISHING SHOT (Cam A)', '2. APPROACH / MOVEMENT (Cam B)', '3. DIALOGUE / ACTION - PART 1 (Cam C)', '4. ESCALATION / SHIFT (Cam D)',
  '5. CLIMAX / DIALOGUE - PART 2 (Cam E)', '6. REACTION / LANDING (Cam F)'];
export const LAYOUT = 'STRICT LAYOUT: a header band across the top 8% of the image. Directly below it, the six storyboard frames in two rows of three, filling the full width and ' +
  'the band from 8% to 62% of the image height; each frame is a 16:9 picture with its numbered anchoring-moment banner at the top of the cell and its Camera + Action/Dialogue ' +
  'caption strip under it inside its own cell. The bottom 38% holds, left to right: the top-down scene map (floor plan with Cam A–Cam F viewing cones and character paths), the ' +
  'character continuity sheets (front/side/back turnarounds + labeled facial expressions), then a column with the environment perspective, prop breakdown and lighting & mood swatches.';
const clock = s => String(Math.floor(s / 60)).padStart(2, '0') + ':' + (s % 60).toFixed(1).padStart(4, '0');
const sentences = (t, limit) => { let out = ''; for (const s of unsourced(t).split(/(?<=[.!?])\s+/)) { if (out && out.length + s.length + 1 > limit) break; out = (out + ' ' + s).trim(); } return out; };
const anchorIndices = count => count <= SHOTS_PER_BOARD ? [...Array(count).keys()] : [...Array(SHOTS_PER_BOARD).keys()].map(i => Math.round(i * (count - 1) / (SHOTS_PER_BOARD - 1)));

// What a cut block shows: its moments in order, the people (in the wardrobe each moment calls for), props and place.
export function boardScene(view, block) {
  const at = cid => view.vault.nodes.filter(n => list(n.fields?.at).includes(cid));
  const castIds = [], propIds = [], placeIds = [];
  for (const m of block.cids) for (const n of at(m)) {
    const cls = atomClass(n.type);
    const bucket = cls === 'character' ? castIds : cls === 'prop' ? propIds : cls === 'location' ? placeIds : null;
    if (bucket && !bucket.includes(n.cid)) bucket.push(n.cid);
  }
  const temporal = resolveBlockAppearances(view.vault, block.cids);
  for (const row of temporal.cast) if (!castIds.includes(row.cid)) castIds.push(row.cid);
  const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
  const cast = castIds.map((cid, i) => {
    const c = view.nodes.get(cid);
    const selected = temporal.cast.find(row => row.cid === cid);
    const appearances = selected?.appearances || [];
    return { cid, letter: letters[i] || String(i + 1), name: view.title(c),
      state: appearances.length ? appearances.map(id => view.title(view.nodes.get(id))).join(' → ') : 'no authored appearance',
      wardrobe: appearances.length === 1 ? appearances[0] : null, appearance_states: appearances,
      moment_appearances: selected?.moments || [], ambiguous_appearance: selected?.ambiguous || false, description: c.body || '' };
  });
  const props = propIds.map(cid => ({ cid, name: view.title(view.nodes.get(cid)), state: 'as authored' }));
  const place = view.nodes.get(placeIds[0]) || null;
  const lightNotes = view.vault.nodes.filter(n => ['ambience', 'color'].includes(atomClass(n.type)) && (list(n.fields?.at).some(a => block.cids.includes(a)) || list(n.fields?.during).length))
    .map(n => view.title(n) + ': ' + sentences(n.body || '', 200)).slice(0, 3).join(' ');
  const dialogue = block.cids.flatMap(m => at(m).filter(n => atomClass(n.type) === 'dialogue').map(d => ({
    cid: d.cid, moment: m, speaker: view.title(view.nodes.get(d.fields?.speaker)) || 'Narrator', line: d.body || view.title(d),
    on_screen: d.fields?.on_screen === false || d.fields?.voiceover ? 'no' : 'yes', voice: d.fields?.voice || d.fields?.speech_tag || '',
  })));
  return { cast, props, place, placeIds, lighting: lightNotes, dialogue, temporal };
}

// The board's ingredients, in provider order: the cast, props and places as sheets (one row each: base, then its states,
// modes, sublocations and tour), and the STYLE REFERENCE last. Until the service composes sheets, flat lists the same plates
// in the same order, capped at MAX_REFERENCES with the style always kept last.
export function ingredients(view, scene) {
  const missing = [];
  const rows = (cids, kind) => cids.map(cid => {
    const n = view.nodes.get(cid);
    const plates = (n.media || []).filter(m => m.role === 'reference' && m.current !== false);
    const base = plates.find(m => (m.plate || 'base') === 'base');
    if (!base) missing.push(cid + ' base plate');
    const tagged = plates.filter(m => m.plate === 'tagged');
    if (kind === 'cast') {
      const subject = scene.cast.find(c => c.cid === cid);
      if (subject?.ambiguous_appearance) missing.push(cid + ' has overlapping/ambiguous age or wardrobe states');
      const moments = subject?.moment_appearances || [];
      if (!moments.length) missing.push(cid + ' has no time-scoped appearance');
      const stateIds = [...new Set(moments.map(m => m.appearance).filter(Boolean))];
      for (const moment of moments) {
        if (!moment.appearance) missing.push(cid + ' needs a dressed wardrobe state at ' + moment.point);
        if (moment.age_mismatch || moment.age_ambiguous) missing.push(cid + ' needs an unambiguous matching age at ' + moment.point);
      }
      const states = stateIds.flatMap(stateId => {
        const state = view.nodes.get(stateId);
        const taggedStates = (state?.media || []).filter(m => m.role === 'reference' && m.plate === 'tagged' && m.current !== false);
        if (!taggedStates.length) missing.push(stateId + ' needs an approved, current tagged wardrobe reference');
        return taggedStates.slice(0, 1).map(m => ({ ...m, state_id: stateId }));
      });
      for (const moment of moments) if (moment.age_slug) {
        const agePlate = plates.find(m => m.plate === 'age' && m.slug === moment.age_slug);
        if (!agePlate) missing.push(cid + ' needs age plate ' + moment.age_slug + ' for ' + moment.point);
      }
      return { label: view.title(n), cid, plates: states.map(m => input('plate', m)) };
    }
    if (!tagged.length) missing.push(cid + ' missing verified tagged reference');
    return { label: view.title(n), cid, plates: tagged.map(m => input('plate', m)) };
  });
  const sheets = [{ kind: 'cast', rows: rows(scene.cast.map(c => c.cid), 'cast') }, { kind: 'props', rows: rows(scene.props.map(p => p.cid), 'props') },
    { kind: 'locations', rows: rows(scene.placeIds, 'locations') }].filter(s => s.rows.length);
  if (!view.style) missing.push('a current style_guide (the moodboard)');
  const flat = sheets.flatMap(s => s.rows.flatMap(r => r.plates)).slice(0, MAX_REFERENCES - 1);
  return { sheets, flat: [...flat, ...(view.style ? [input('style', view.style)] : [])], missing, over_budget: sheets.flatMap(s => s.rows.flatMap(r => r.plates)).length > MAX_REFERENCES - 1 };
}

// shots: the host's direction for the six anchoring moments (frame_director emit), each { action, positions?, continuity?,
// renderer_prompt?, shot?: { lens_intent, camera_height, camera_axis, composition, focus, performance, motion_phase } }.
export function planBoard(view, styleSentence, { project_name, look = '', block, index, shots, ingredientAssets = null }) {
  const scene = boardScene(view, block);
  const ing = ingredients(view, scene);
  if (ing.missing.length) throw refused('A board needs approved tagged appearance plates and the style reference before it is priced', ing.missing);
  const seconds = block.duration_ms / 1000;
  const idx = anchorIndices(block.cids.length);
  const span = seconds / Math.max(1, idx.length);
  const built = idx.map((m, i) => {
    const d = shots?.[i] || {};
    const [size, angle, movement] = COVERAGE[i % COVERAGE.length];
    const point = view.nodes.get(block.cids[m]);
    return { id: 'S0' + (i + 1), start: i * span, end: (i + 1) * span, moment: block.cids[m], action: d.action || view.title(point) + (point?.body ? ': ' + sentences(point.body, 300) : ''),
      size: d.size || size, angle: d.angle || angle, movement: d.movement || movement, camera: 'Cam ' + 'ABCDEF'[i], positions: d.positions || [], continuity: d.continuity || '',
      dialogue: scene.dialogue.filter(x => x.moment === block.cids[m]), direction: d.renderer_prompt || d.shot ? { renderer_prompt: d.renderer_prompt || '', shot: d.shot || {} } : null };
  });
  const placeName = scene.place ? view.title(scene.place) : 'the scene';
  const compose = cellChars => {
    const lines = [styleSentence, '', 'DIRECTOR BOARD PRESET:', boardPreset(), '', 'THIS BOARD:', LAYOUT, '',
      'HEADER: DIRECTOR BOARD ' + String(index).padStart(2, '0') + ' — ' + project_name + ' | Scene: "' + placeName + '" | Duration ' + seconds.toFixed(1) + 's | Cast: ' +
        (scene.cast.map(c => c.letter + ' = ' + c.name).join(', ') || 'none') + ' | Style: ' + (look || styleSentence) + ' | Goal: Visual reference for video generation | "Same Scene. Multiple Perspectives. Full Context."',
      '', 'STORYBOARD (six sequential anchoring-moment frames, two rows of three):'];
    built.forEach((s, i) => {
      const design = s.direction?.shot || {};
      const comp = [['Lens', 'lens_intent'], ['Height', 'camera_height'], ['Axis', 'camera_axis'], ['Composition', 'composition'], ['Focus', 'focus'], ['Performance', 'performance'], ['Phase', 'motion_phase']]
        .filter(([, k]) => design[k]).map(([l, k]) => l + ': ' + design[k]).join('; ');
      const speech = s.dialogue.map(d => d.speaker + ': "' + d.line + '"').join(' ');
      lines.push('- ' + s.id + ' (' + ANCHOR_LABELS[i % 6] + ') [' + clock(s.start) + '–' + clock(s.end) + '] ' + s.size + ', ' + s.angle + ', camera ' + s.camera + ' ' + s.movement + '. Action: ' + s.action + '.' +
        (comp ? ' Staging & Camera: ' + comp + '.' : '') + (s.positions.length ? ' Positions: ' + s.positions.join(', ') + '.' : '') + (speech ? ' Dialogue: ' + speech + '.' : '') + (s.continuity ? ' Continuity: ' + s.continuity + '.' : ''));
      if (s.direction?.renderer_prompt) lines.push(sentences(s.direction.renderer_prompt, cellChars));
    });
    lines.push('', 'ATTACHED INGREDIENTS, IN PROVIDER INPUT ORDER:',
      ...ing.sheets.map((sh, i) => 'Image ' + (i + 1) + ': ' + sh.kind.toUpperCase() + ' SHEET\n' + sh.rows.map((r, j) => '   row ' + (j + 1) + ': ' + r.label + ' - panels: ' + r.plates.map((p, k) => (k + 1) + ' ' + r.cid + (p.plate && p.plate !== 'base' ? '_' + p.plate + (p.slug ? '_' + p.slug : '') : '')).join(', ')).join('\n')),
      'Image ' + (ing.sheets.length + 1) + ': STYLE REFERENCE (moodboard)',
      '', 'TOP-DOWN SCENE MAP (FLOOR PLAN) of ' + placeName + ' with a scale bar: character positions ' + scene.cast.map(c => c.letter + '1–' + c.letter + block.cids.length + ' (' + c.name + ')').join(', ') +
        '; camera positions C1 (Cam A Start)–C' + built.length + ' (Cam F End) with viewing cones and dashed trajectories; solid arrows for character movement paths.',
      'CHARACTER SHEETS (TURNAROUNDS & FACIAL EXPRESSIONS): ' + (scene.cast.map(c => c.letter + ' ' + c.name + ' (Front / Side / Back + key facial expressions) — ' + c.state + ': ' + sentences(c.description, 360).replace(/\.$/, '')).join('; ') || 'no characters') + '. Match the attached name-tagged reference plates exactly.',
      'ENVIRONMENT PERSPECTIVE: ' + placeName + '. ' + String(scene.place?.body || '').slice(0, 400) + ' Scale markers.',
      'PROPS (PROP BREAKDOWN): ' + (scene.props.map(p => p.name + ' (' + p.state + ')').join('; ') || 'none') + '.',
      'LIGHTING & MOOD: ' + (scene.lighting || 'motivated practical light') + '. ' + look,
      'GLOBAL CONSTRAINTS: aspect 16:9, target duration ' + seconds.toFixed(1) + 's, ' + FRAME_RATE + ' fps, style: ' + styleSentence + ' Depth cues: foreground, midground, background layering.',
      'INVARIANTS: no character jumps between frames, no prop or layout drift, identical IDs in every panel.',
      'The reference images are stitched sheets, one per type: the cast (one row per person, in the state each moment calls for), the props (one row per prop: the prop, then its modes) ' +
        'and the places (one row per place: the place, its sublocations, then its six-view tour); every panel carries its name stamp. The last is a STYLE REFERENCE grid (palette, light and texture only; never copy its content or its stamp).',
      '', 'STORY MOMENTS:', ...block.cids.map((c, i) => { const p = view.nodes.get(c); const per = seconds / block.cids.length; return '[' + clock(i * per) + '–' + clock((i + 1) * per) + '] ' + c + ': ' + view.title(p) + (p?.body ? ' — ' + sentences(p.body, 400) : ''); }));
    return lines.join('\n');
  };
  let prompt;
  for (const chars of [CELL_DIRECTION_CHARS, 1000, 700, 450, 250]) { prompt = compose(chars); if (prompt.length <= BOARD_PROMPT_CHARS) break; }
  return { ...job({ kind: 'director_board', stage: 'frames', route: 'director_board', preset: '', details: prompt.slice(styleSentence.length).trim(), prompt, itemKey: 'board:' + block.board_id,
    inputs: ingredientAssets ? [...ingredientAssets, input('style', view.style)] : ing.flat, association: { role: 'director_board', targets: block.cids.map(cid => ({ cid, association_meta: { board_id: block.board_id } })) },
    notes: [...(ing.over_budget ? ['More plates than one job takes; flat holds the first ' + (MAX_REFERENCES - 1) + ' and the style reference. Sheets keep them all.'] : []),
      'sheets lists the stitched cast, prop and place sheets the board is meant to receive.'] }), board_id: block.board_id, shots: built, sheets: ing.sheets, scene: { cast: scene.cast, props: scene.props, place: scene.place?.cid || null } };
}

export function planClip(view, styleSentence, { block, board, direction, shots = [], ingredientAssets = null }) {
  const seconds = block.duration_ms / 1000;
  if (!Number.isFinite(seconds) || seconds < CLIP_MIN_SECONDS || seconds > CLIP_MAX_SECONDS || Math.abs(seconds - Math.round(seconds)) > 1e-6)
    throw refused('The board duration must be an agreed whole number of seconds from 4 to 30', [block.board_id + ' is ' + seconds + ' s']);
  const scene = boardScene(view, block);
  const ing = ingredients(view, scene);
  if (ing.missing.length) throw refused('A clip needs approved tagged appearance plates and the style reference', ing.missing);
  const refs = ['Image 1 (' + block.board_id + '.png) is the DIRECTOR BOARD (primary visual specification): follow its six anchoring-moment frames S01–S06 in chronological order, its ' +
    'top-down floor plan\'s character paths and camera positions (Cam A–Cam F / C1–C6), and its continuity notes. Never show the board grid, its text or its labels on screen.'];
  const what = { cast: 'the people, one row each in the state the clip calls for, matched by their name tags (a tag never appears)', props: 'the props, one row each: the prop, then its modes',
    locations: 'the places, one row each: the place, its sublocations, then its six-view tour' };
  ing.sheets.forEach((s, i) => refs.push('Image ' + (i + 2) + ' (' + s.kind + '_sheet.png) is the ' + s.kind.toUpperCase() + ' SHEET, ' + what[s.kind] + ' (' + s.rows.map((r, j) => 'row ' + (j + 1) + ': ' + r.label).join('; ') + ').'));
  refs.push('Image ' + (ing.sheets.length + 2) + ' (moodboard.png) is STYLE REFERENCE: palette, light and texture only.');
  const placeName = scene.place ? view.title(scene.place) : 'the scene';
  const lines = [styleSentence + ' One continuous ' + Math.round(seconds) + '-second clip in ' + placeName + '.', refs.join(' '), '', 'TIMELINE (six anchoring moments across the clip):'];
  const idx = anchorIndices(block.cids.length), span = seconds / Math.max(1, idx.length);
  idx.forEach((m, i) => {
    const s = shots[i] || {}, [size, angle, movement] = COVERAGE[i % 6], point = view.nodes.get(block.cids[m]);
    const design = s.shot || {};
    const detail = [['composition', 'composition'], ['focus', 'focus'], ['performance', 'performance'], ['motion phase', 'motion_phase']].filter(([, k]) => design[k]).map(([l, k]) => l + ': ' + design[k]).join('; ');
    lines.push('[' + clock(i * span) + '–' + clock((i + 1) * span) + '] S0' + (i + 1) + ' (' + ANCHOR_LABELS[i] + '): ' + (s.size || size) + ', ' + (s.angle || angle) + ', ' + (s.movement || movement) + '. ' +
      (s.action || view.title(point)) + '.' + (detail ? ' (' + detail + '.)' : ''));
    for (const d of scene.dialogue.filter(x => x.moment === block.cids[m])) lines.push('    ' + d.speaker + ' (' + (d.on_screen === 'yes' ? 'on screen, lips synced' : 'voiceover, off screen') + (d.voice ? '; ' + d.voice : '') + ') says: "' + d.line + '"');
  });
  if (block.cids.length > SHOTS_PER_BOARD) {
    lines.push('CHRONOLOGICAL STORY BEATS ACROSS THE CLIP:');
    const per = seconds / block.cids.length;
    block.cids.forEach((c, i) => { const p = view.nodes.get(c); lines.push('[' + clock(i * per) + '–' + clock((i + 1) * per) + '] ' + c + ': ' + String(p?.body || view.title(p)).replace(/\.$/, '') + '.'); });
  }
  const spoken = scene.dialogue.length > 0;
  if (spoken) lines.push('Every quoted line is spoken in full, in this order, by the named speaker, in the voice described.');
  lines.push('Keep the world alive behind the action: background movement, weather and light. NATIVE SOUND: generate the sound of what is on screen, in sync with it: the place\'s ' +
    'ambience and weather, footsteps, breathing and the objects the characters handle' + (spoken ? ', and every quoted line spoken, lip-synced to its speaker' : '') +
    '. No music, narration or sound the picture does not motivate. No on-screen text, captions, subtitles or watermarks.');
  for (const [label, key] of [['START', 'start_condition'], ['END', 'end_condition'], ['CAMERA', 'camera_motion'], ['PERFORMANCE', 'performance']]) {
    if (!text(direction?.[key])) throw refused('The video direction names ' + key, [key]);
    lines.push(label + ': ' + direction[key]);
  }
  const prompt = lines.join('\n');
  const whole = Math.round(seconds);
  return { ...job({ kind: 'clip', stage: 'video', route: 'clip', preset: '', details: prompt.slice(styleSentence.length).trim(), prompt, itemKey: 'clip:' + block.board_id,
    inputs: [input('board', board), ...(ingredientAssets ? [...ingredientAssets, input('style', view.style)] : ing.flat)], association: { role: 'shot_render', targets: block.cids.map(cid => ({ cid, association_meta: { board_id: block.board_id } })) },
    params: { duration: whole }, fallbackParams: { duration: Math.min(whole, ROUTES.clip.fallback_max_seconds) },
    notes: whole > ROUTES.clip.fallback_max_seconds ? ['The Grok Video fallback runs at most ' + ROUTES.clip.fallback_max_seconds + ' s and has no audio; falling back shortens and silences this clip.'] : [] }),
    board_id: block.board_id, duration_seconds: Math.round(seconds), sheets: ing.sheets };
}

export const RETAKE = (prompt, shots, observation, note = '') => prompt + '\nRETAKE: the previous take did not follow the board. It showed: ' + observation +
  ' This take must play every beat of the board, in order and in its time: ' + shots.map(s => s.id + ' [' + clock(s.start) + '-' + clock(s.end) + '] ' + s.action).join('; ') + '.' + (note ? ' ' + note : '');
export const BOARD_CHECKS = ['story_continuity', 'spatial_consistency', 'character_consistency', 'camera_consistency', 'environmental_consistency', 'instruction_completeness'];
export const CLIP_CHECKS = ['follows_board', 'character_consistency', 'spoken_lines_present', 'no_text_or_board_visible'];

// ---------------------------------------------------------------- comic pages
export function planPage(view, styleSentence, { frames, beats, layout, balloons = [], board_id = null }) {
  const t = template('pipeline/prompts/R_templates/comic_page.md');
  const prompt = t.replace('{style_token_qualities}', styleSentence).replace('{n}', String(frames.length)).replace('{beat_ids}', beats.join(', '))
    .replace('{compositor_layout}', layout).replace('{speaker -> line}', balloons.map(b => 'panel ' + b.panel + ' ' + b.speaker + ': ' + b.line).join('; ') || 'none');
  return job({ kind: 'comic_page', stage: 'frames', route: 'comic_page', preset: '', details: prompt.slice(styleSentence.length).trim(), prompt, itemKey: board_id ? 'page:' + board_id : null,
    inputs: [...frames.map(id => ({ role: 'frame', asset_id: id })), ...(view.style ? [input('style', view.style)] : [])] });
}

// ---------------------------------------------------------------- the cover (media/cover_art.py)
export const COVER_MAX_WORDS = 2000;
// The leads a cover is made from: who carries the story, where, and with what (INGREDIENT_LIMITS).
const COVER_LIMITS = [['character', 2], ['location', 1], ['prop', 1]];
const looks = n => [n?.fields?.appearance, n?.fields?.physical_description, n?.body].map(text).find(Boolean) || '';
export function coverScene(view) {
  // Ranked by how many points each is in; graph order breaks ties.
  const count = n => list(n.fields?.at).length;
  const ranked = cls => view.vault.nodes.filter(n => atomClass(n.type) === cls && n.scope == null).map((n, i) => [n, i]).sort((a, b) => count(b[0]) - count(a[0]) || a[1] - b[1]).map(([n]) => n);
  const leads = [], inputs = [];
  for (const [cls, limit] of COVER_LIMITS) for (const n of ranked(cls).slice(0, limit)) {
    // A person is shown as the story dresses them: their most-worn wardrobe plate, outfits before conditions. Never the
    // identity base, which shows plain base layers.
    let plate = null;
    if (cls === 'character') {
      const worn = view.vault.nodes.filter(w => atomClass(w.type) === 'wardrobe' && list(w.fields?.depends_on).includes(n.cid)).sort((a, b) => list(b.fields?.at).length - list(a.fields?.at).length);
      plate = worn.map(w => view.plateOf(w, 'base')).find(Boolean) || null;
    } else plate = view.plateOf(n, 'base');
    leads.push({ cid: n.cid, kind: cls, name: view.title(n), about: looks(n).slice(0, 160), plate });
    if (plate) inputs.push(input('plate', plate));
  }
  return { leads, inputs };
}
export function planCover(view, styleSentence, { title, synopsis = '', look = '', words = '' }) {
  const { leads, inputs } = coverScene(view);
  const edit = Boolean(view.style);
  const shown = edit ? leads.filter(l => l.plate) : [];
  const lines = [styleSentence, 'Theatrical one-sheet movie poster, vertical 2:3 key art, for the film "' + text(title) + '".'];
  if (text(synopsis)) lines.push('The film: ' + text(synopsis).slice(0, 600));
  if (text(look)) lines.push('Look: ' + text(look));
  const said = text(words).slice(0, COVER_MAX_WORDS);
  lines.push(said ? "The creator's direction for this cover comes first: " + said
    : 'One emotionally clear image from the heart of the film: its lead, their world, its mood. A strong single focal point and a calm, uncluttered composition.');
  if (shown.length) lines.push('Featuring ' + shown.map((l, i) => l.name + ' (input image ' + (i + 1) + ')').join(', ') + ". Keep each person's face, build and the wardrobe they wear " +
    'in their reference image, and each place and object, as the references show them. The name labels on the reference images are for you: never draw them.');
  const rest = leads.filter(l => !shown.includes(l) && (!shown.length || l.kind === 'character'));
  if (rest.length) lines.push((shown.length ? 'Also featuring ' : 'Featuring ') + rest.map(l => l.name + (l.about ? ' (' + l.about + ')' : '')).join('; ') + ', dressed as the story has them.');
  if (edit) lines.push(STYLE_NOTE);
  lines.push('Title lettering, clearly legible and spelled exactly: "' + text(title) + '". No other text: no tagline, credits, logos or watermarks. One image, never a collage, grid or split panel.');
  const prompt = lines.filter(Boolean).join(' ');
  const root = view.vault.nodes.find(n => atomClass(n.type) === 'span' && n.fields?.root === true) || null;
  return { ...job({ kind: 'cover', stage: 'cover', route: edit ? 'cover_edit' : 'cover_base', preset: '', details: prompt.slice(styleSentence.length).trim(), prompt,
    inputs: edit ? [...inputs, input('style', view.style)] : [], itemKey: 'cover',
    association: root ? { role: 'thumbnail', cid: root.cid, is_primary_thumbnail: true } : null,
    notes: root ? [] : ['Write the root span first: the cover is its primary thumbnail.'] }), leads: leads.map(({ plate, ...l }) => ({ ...l, has_plate: Boolean(plate) })) };
}

// ---------------------------------------------------------------- clip edits (media/clip_edit.py)
export const EDIT_HANDLE_SEC = 0.5;
export function editSegment(duration, startSec, endSec, handle = EDIT_HANDLE_SEC) {
  const r = x => Math.round(x * 1000) / 1000;
  const start = Math.max(0, Math.min(startSec, duration)), end = Math.max(start + 0.1, Math.min(endSec, duration));
  const segStart = Math.max(0, start - handle), segEnd = Math.min(duration, end + handle);
  return { seg_start: r(segStart), seg_end: r(segEnd), fix_start: r(start - segStart), fix_end: r(end - segStart), duration_sec: r(segEnd - segStart),
    whole: segStart <= 0.05 && segEnd >= duration - 0.05 };
}
export function editPrompt(instruction, plan, refs) {
  const parts = [];
  const style = refs.map((r, i) => (r.role === 'style' ? i : -1)).filter(i => i >= 0);
  const identity = refs.map((r, i) => [i, r]).filter(([i]) => !style.includes(i));
  if (identity.length) parts.push('Use ' + identity.map(([i, r]) => 'reference image ' + (i + 1) + ' (' + (r.name || r.asset_id) + ')').join(', ') + ' as the exact visual identity/appearance reference.');
  for (const i of style) parts.push('Reference image ' + (i + 1) + ' is the STYLE REFERENCE: match its colour, light, texture and rendering only; never copy its content or its stamp.');
  parts.push('From ' + plan.fix_start.toFixed(1) + 's to ' + plan.fix_end.toFixed(1) + 's in this ' + plan.duration_sec.toFixed(1) + 's video segment: ' + instruction.trim().replace(/\.$/, '') + '.');
  parts.push('Preserve the original camera trajectory, surrounding environment, lighting continuity, and motion outside the edited subject.');
  return parts.join(' ');
}
export function planClipEdit(view, { clip, duration_sec, start_sec, end_sec, instruction, plates = [] }) {
  const plan = editSegment(duration_sec, start_sec, end_sec);
  if (plan.whole) throw refused('This window covers the whole clip; redo the video instead of editing it', [], { segment: plan, redo_stage: 'video' });
  const refs = [...plates.map(id => ({ role: 'identity', asset_id: id })), ...(view.style ? [input('style', view.style)] : [])];
  const prompt = editPrompt(instruction, plan, refs);
  return { ...job({ kind: 'clip_edit', stage: 'video', route: 'clip_edit', preset: '', details: prompt, prompt, inputs: [{ role: 'video', asset_id: clip, crop: { start_sec: plan.seg_start, end_sec: plan.seg_end } }, ...refs] }),
    segment: plan, splice: { clip_asset_id: clip, replace_from_sec: plan.seg_start, replace_to_sec: plan.seg_end, keep_outside: true, codec: 'H.264/AAC' } };
}

// ---------------------------------------------------------------- audio (media/audio_sync.py, audio_tracks.py, clip_audio.py, voiceover.py)
export function masterBlocks(totalSec, bpm = 120, beatsPerBar = 4, target = 30) {
  const secPerBeat = 60 / Math.max(20, Math.min(300, bpm)), secPerBar = secPerBeat * Math.max(1, beatsPerBar);
  const barsPerBlock = Math.max(1, Math.round(target / secPerBar)), totalBars = Math.ceil(totalSec / secPerBar);
  const blocks = [];
  for (let bar = 0, k = 1; bar < totalBars; k++) {
    const n = Math.min(barsPerBlock, totalBars - bar);
    blocks.push({ block_id: 'block_' + String(k).padStart(2, '0'), bar_start: bar + 1, bar_end: bar + n, start_sec: +(bar * secPerBar).toFixed(3), end_sec: +Math.min(totalSec, (bar + n) * secPerBar).toFixed(3) });
    bar += n;
  }
  return { bpm, beats_per_bar: beatsPerBar, seconds_per_bar: +secPerBar.toFixed(4), bars_per_block: barsPerBlock, blocks };
}
export const clipId = value => { const m = /(\d+)$/.exec(String(value).trim().replace(/\.[a-z0-9]+$/i, '').split('/').pop()); if (!m) throw refused(value + ' does not name a clip'); return 'clip_' + String(Number(m[1])).padStart(2, '0'); };
export const MAX_VO_LINES = 40, MAX_VO_CHARS = 600;
export function normalizeScript(lines) {
  const clean = lines.map(l => ({ ...l, text: text(l.text), voice: text(l.voice) })).filter(l => l.text);
  if (!clean.length) throw refused('The voiceover script has no lines');
  if (clean.length > MAX_VO_LINES || clean.some(l => l.text.length > MAX_VO_CHARS)) throw refused('A script holds at most ' + MAX_VO_LINES + ' lines of ' + MAX_VO_CHARS + ' characters');
  const timed = clean.filter(l => l.start_sec != null);
  if (timed.length && timed.length !== clean.length) throw refused('Either every voiceover line needs a start time or none may have one');
  if (timed.length) {
    for (let i = 1; i < clean.length; i++) if (clean[i].start_sec <= clean[i - 1].start_sec) throw refused('Timed voiceover starts must increase in script order');
    if (clean.some(l => !l.dialogue_id || !l.moment_id)) throw refused('Timed voiceover lines need both dialogue ids and story moment ids');
    if (clean.some(l => !l.voice)) throw refused('Timed voiceover lines need an explicit reviewed voice');
  }
  return clean;
}

export const styleOf = (manifest, onboarding = {}) => resolveMediaStylePrefix(onboarding.mediaStylePrefix || onboarding.media_style_prefix, manifest.mediaStyle || onboarding.mediaStyle);
