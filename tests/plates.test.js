import { test } from 'node:test';
import assert from 'node:assert/strict';
import { CAST_BASE_GUARD, CAST_BASE_LEAD, CAST_CONDITION_LEAD, LOCATION_LEAD, PROP_LEAD, PROP_MODE_LEAD, STYLE_NOTE, ageChangePrompt, boardPreset, clipId, editSegment,
  gate, masterBlocks, normalizeScript, outfitChangePrompt, planBoard, planClip, planClipEdit, planMoodboard, planPage, planPlate, planningView } from '../src/core/execution/plates.js';
import { MEDIA_STYLE_PREFIX } from '../src/core/execution/media-style.js';

// The desktop media program, ported: routes, presets, details and ingredient order (pinned Electron 49b5ca9).
const style = MEDIA_STYLE_PREFIX.live_soft_light.trim();
const ref = (asset_id, plate = 'base', slug = null) => ({ asset_id, role: 'reference', plate, slug, current: true });
const n = (cid, type, fields = {}, body = '', media = []) => ({ cid, type, scope: null, title: fields.name, fields: { name: cid, ...fields }, body, media, version: 1 });
const vault = (withPlates = true) => ({
  skeleton: 'vault-v1', levels: [1, 2, 3, 4, 5, 6].map(level => ({ level, status: 'confirmed' })),
  nodes: [
    n('span_main', 'span', { name: 'Crossing', root: true }, 'Synopsis.', withPlates ? [{ asset_id: 'style-1', role: 'style_guide', current: true }] : []),
    n('point_0001', 'point', { name: 'Arrival', during: ['span_main'] }, 'Ren arrives at the harbour.'),
    n('point_0002', 'point', { name: 'Storm', during: ['span_main'] }, 'The storm breaks.'),
    n('existence_human', 'existence', { name: 'Human', during: ['span_main'] }, 'Wiry coast people.'),
    n('character_ren', 'character', { name: 'Ren', at: ['point_0001', 'point_0002'], depends_on: ['existence_human'], hair: 'cropped black', gender: 'female',
      ages: [{ at: 'point_0001', age: 12, slug: 'twelve', build: 'slight' }] }, 'Seventeen, quick.', withPlates ? [ref('ren-base'), ref('ren-12', 'age', 'twelve')] : []),
    n('wardrobe_ren_arrival', 'wardrobe', { name:'Arrival outfit', at:['point_0001'], depends_on:['character_ren'], wardrobe:{top:'blue jacket'} }, '', withPlates ? [ref('arrival-base'),ref('arrival-tagged','tagged')] : []),
    n('wardrobe_ren_oilskin', 'wardrobe', { name: 'Oilskin', at: ['point_0002'], depends_on: ['character_ren'], age: 'twelve', wardrobe: { top: 'oilskin coat', register: 'work' },
      carried: ['prop_lantern'], conditions: [{ at: 'point_0002', label: 'soaked', slug: 'soaked' }] }, '', withPlates ? [ref('oil-base'),ref('oil-tagged','tagged')] : []),
    n('prop_lantern', 'prop', { name: 'Lantern', at: ['point_0002'], function: 'light', modes: [{ slug: 'lit', title: 'Lit', appearance: 'glowing amber' }] }, 'Brass, smoked glass.', withPlates ? [ref('lantern-base'),ref('lantern-tagged','tagged')] : []),
    n('location_harbour', 'location', { name: 'Harbour', at: ['point_0001', 'point_0002'], places: [{ slug: 'loft', title: 'Net loft' }], radial: { rad_000: 'the quay', '60': 'the lighthouse' } },
      'Stone quays.', withPlates ? [ref('harbour-base'),ref('harbour-tagged','tagged')] : []),
    n('dialogue_0002_ren', 'dialogue', { name: 'Hold', at: ['point_0002'], speaker: 'character_ren' }, 'Hold the line!'),
  ],
});

test('plates: migrated SAMO routes with existing planner leads and inputs', () => {
  const view = planningView(vault());
  const base = planPlate(view, style, { target: 'character_ren' });
  assert.deepEqual([base.route.model, base.route.args, base.route.fallback, base.route.fallback_args], ['seedream_5_0_flash', { aspect_ratio: '16:9', resolution: '2k' }, undefined, undefined]);
  assert.deepEqual(base.inputs, []);
  assert.ok(base.prompt.startsWith(style + '\n' + CAST_BASE_LEAD + '\n'));
  assert.match(base.prompt, /name: Ren\ndescription: Seventeen, quick\.\nhair: cropped black\ngender: female\nspc_name: Human\nspc_general: Wiry coast people\./);
  assert.ok(base.prompt.endsWith(CAST_BASE_GUARD));
  assert.deepEqual(base.association, { role: 'reference', cid: 'character_ren', association_meta: { plate: 'base' } });

  const age = planPlate(view, style, { target: 'character_ren', plate: 'age', slug: 'twelve' });
  assert.deepEqual([age.route.model, age.route.args, age.route.fallback], ['nano_banana_2_1', { aspect_ratio: '16:9', resolution: '2k' }, 'gpt_image_2_5']);
  assert.deepEqual(age.inputs.map(i => [i.role, i.asset_id]), [['base', 'ren-base'], ['style', 'style-1']]);
  assert.ok(age.prompt.includes(ageChangePrompt('the exact age of life authored below')));
  assert.match(age.prompt, /age: 12\nbuild: slight The image stamped STYLE REFERENCE/);

  // The outfit is edited from the age plate it names; the condition from the outfit; label keys never reach the prompt.
  const outfit = planPlate(view, style, { target: 'wardrobe_ren_oilskin' });
  assert.deepEqual(outfit.inputs.map(i => i.asset_id), ['ren-12', 'style-1']);
  assert.ok(outfit.prompt.includes(outfitChangePrompt()));
  assert.match(outfit.prompt, /wardrobe: top: oilskin coat\ncarried: Lantern: Brass, smoked glass\./);
  assert.doesNotMatch(outfit.prompt, /register/);
  const soaked = planPlate(view, style, { target: 'wardrobe_ren_oilskin', plate: 'condition', slug: 'soaked' });
  assert.deepEqual(soaked.inputs.map(i => i.asset_id), ['oil-base', 'style-1']);
  assert.ok(soaked.prompt.includes(CAST_CONDITION_LEAD + '\ncondition: soaked'));
  assert.deepEqual(soaked.association.association_meta, { plate: 'condition', slug: 'soaked' });

  const prop = planPlate(view, style, { target: 'prop_lantern' });
  assert.deepEqual([prop.route.model, prop.route.args, prop.route.fallback, prop.route.fallback_args], ['z_image', { aspect_ratio: '1:1' }, 'soul_2', { aspect_ratio: '1:1', quality: '2k' }]);
  assert.equal(prop.prompt, style + '\n' + PROP_LEAD + '\nname: Lantern. description: Brass, smoked glass. function: light. modes: Lit: glowing amber');
  const mode = planPlate(view, style, { target: 'prop_lantern', plate: 'mode', slug: 'lit' });
  assert.equal(mode.prompt, style + '\n' + PROP_MODE_LEAD + '\nglowing amber ' + STYLE_NOTE);
  assert.deepEqual(mode.route.args, { aspect_ratio: '1:1' });

  const place = planPlate(view, style, { target: 'location_harbour' });
  assert.deepEqual([place.route.model, place.route.args], ['soul_2', { aspect_ratio: '16:9', quality: '2k' }]);
  assert.ok(place.prompt.startsWith(style + '\n' + LOCATION_LEAD));
  const loft = planPlate(view, style, { target: 'location_harbour', plate: 'place', slug: 'loft' });
  // The desktop joins "Main location: <name> — <description>" and the details with ". ", so a description ending in a full stop doubles it.
  assert.match(loft.prompt, /Main location: Harbour — Stone quays\.\. name: Net loft/);
  assert.equal(loft.route.args.aspect_ratio, '16:9');
  const tour = planPlate(view, style, { target: 'location_harbour', plate: 'tour' });
  assert.deepEqual(tour.route.args, { aspect_ratio: '21:9' });
  assert.match(tour.prompt, /\[top left cell: radial 000° \(from the centre looking out\) — the quay\], \[top middle cell: radial 060° \(from the centre looking out\) — the lighthouse\]/);
  assert.match(tour.prompt, /on a 21:9 2x3 grid/);
});

test('plates refuse without a base or a style reference, and media waits for the six levels', () => {
  const bare = planningView(vault(false));
  assert.throws(() => planPlate(bare, style, { target: 'character_ren', plate: 'age', slug: 'twelve' }), e => e.message === 'PLAN_REFUSED');
  assert.throws(() => planPlate(bare, style, { target: 'prop_lantern', plate: 'mode', slug: 'lit' }), e => e.message === 'PLAN_REFUSED' && /base/.test(e.details.reason));
  const noStyle = vault(); noStyle.nodes[0].media = [];
  assert.throws(() => planPlate(planningView(noStyle), style, { target: 'prop_lantern', plate: 'mode', slug: 'lit' }), e => e.message === 'PLAN_REFUSED' && /style/.test(e.details.reason));
  assert.ok(planPlate(bare, style, { target: 'character_ren' }), 'a base is text only');
  const open = { ...vault(), levels: [{ level: 1, status: 'confirmed' }, { level: 6, status: 'open' }] };
  assert.throws(() => gate(open), e => e.message === 'PLAN_REFUSED' && e.details.missing.includes('level 6 pass'));
  assert.throws(() => gate({ skeleton: 'v1.5' }, 'available'), e => e.details.missing[0] === 'story stage');
  gate({ skeleton: 'v1.5' }, 'completed');
});

test('moodboard samples, Director Board, clip and comic page follow the desktop program', () => {
  const view = planningView(vault());
  const samples = planMoodboard(style, { seed: 'live_soft_light||p', look: 'salt' });
  assert.equal(samples.length, 6);
  assert.deepEqual(samples[0].route.args, { aspect_ratio: '16:9', quality: '2k' });
  assert.match(samples[2].prompt, /^live action, 35mm.* salt people: .*One single standalone frame rendered fully in this media style/);
  assert.deepEqual(planMoodboard(style, { seed: 'live_soft_light||p', look: 'salt' }).map(s => s.subject), samples.map(s => s.subject));

  const block = { board_id: 'board_01', cids: ['point_0001', 'point_0002'], duration_ms: 10000 };
  const board = planBoard(view, style, { project_name: 'Crossing', block, index: 1, shots: [{ action: 'Ren steps onto the quay', renderer_prompt: 'Low sun. Wet stone. ' + 'x'.repeat(3000) }] });
  assert.deepEqual([board.route.model, board.route.args], ['gpt_image_2_5', { variant: 'flare', quality: 'high', resolution: '4k', aspect_ratio: '16:9' }]);
  assert.ok(board.prompt.startsWith(style + '\n\nDIRECTOR BOARD PRESET:\n' + boardPreset() + '\n\nTHIS BOARD:\nSTRICT LAYOUT'));
  assert.match(board.prompt, /HEADER: DIRECTOR BOARD 01 — Crossing \| Scene: "Harbour" \| Duration 10\.0s \| Cast: A = Ren/);
  assert.match(board.prompt, /- S01 \(1\. ESTABLISHING SHOT \(Cam A\)\) \[00:00\.0–00:05\.0\] wide establishing, eye level, camera Cam A slow push-in\. Action: Ren steps onto the quay\./);
  assert.match(board.prompt, /Dialogue: Ren: "Hold the line!"/);
  assert.ok(board.prompt.length <= 31000);
  // Ingredients: cast, props, places, then the STYLE REFERENCE last; the cast row carries the wardrobe the moment calls for.
  assert.deepEqual(board.sheets.map(s => s.kind), ['cast', 'props', 'locations']);
  assert.deepEqual(board.sheets[0].rows[0].plates.map(p => p.asset_id), ['arrival-tagged', 'oil-tagged']);
  assert.equal(board.inputs.at(-1).asset_id, 'style-1');
  assert.deepEqual(board.association.targets.map(t => t.cid), ['point_0001', 'point_0002']);

  const direction = { start_condition: 'Ren at the quay edge', end_condition: 'The boat clears the mole', camera_motion: 'slow push', performance: 'determined' };
  const clip = planClip(view, style, { block, board: { asset_id: 'board-1', role: 'director_board' }, direction });
  assert.deepEqual([clip.route.model, clip.route.args], ['seedance_2_5', { mode: 'omni_reference', resolution: '480p', bitrate_mode: 'standard', generate_audio: true }]);
  assert.equal(Object.hasOwn(clip.prepare, 'fallback_arguments'), false);
  const longestClip = planClip(view, style, { block: { ...block, duration_ms: 30000 }, board: { asset_id: 'board_reference' }, direction });
  assert.equal(longestClip.prepare.arguments.params.duration, 30);
  assert.throws(() => planClip(view, style, { block: { ...block, duration_ms: 31000 }, board: { asset_id: 'board_reference' }, direction }), e => e.message === 'PLAN_REFUSED');
  assert.equal(clip.inputs[0].asset_id, 'board-1');
  assert.equal(clip.inputs.at(-1).asset_id, 'style-1');
  assert.match(clip.prompt, /One continuous 10-second clip in Harbour\.\nImage 1 \(board_01\.png\) is the DIRECTOR BOARD/);
  assert.match(clip.prompt, /Ren \(on screen, lips synced\) says: "Hold the line!"/);
  assert.match(clip.prompt, /\nSTART: Ren at the quay edge\nEND: The boat clears the mole\nCAMERA: slow push\nPERFORMANCE: determined$/);
  assert.throws(() => planClip(view, style, { block: { ...block, duration_ms: 3500 }, board: { asset_id: 'b' }, direction }), e => e.message === 'PLAN_REFUSED');
  assert.throws(() => planClip(view, style, { block, board: { asset_id: 'b' }, direction: { ...direction, performance: '' } }), e => e.message === 'PLAN_REFUSED');

  const page = planPage(view, style, { frames: ['f1', 'f2'], beats: ['point_0001', 'point_0002'], layout: 'two tiers', balloons: [{ panel: 2, speaker: 'Ren', line: 'Hold the line!' }] });
  assert.deepEqual([page.route.model, page.route.args.aspect_ratio], ['gpt_image_2_5', '2:3']);
  assert.match(page.prompt, /Compose a single comic page\. Input: 2 frames from beats point_0001, point_0002 in story order/);
  assert.match(page.prompt, /Dialogue as lettered balloons: panel 2 Ren: Hold the line!\./);
});

test('clip edits keep 0.5 s handles and refuse the whole clip; audio blocks, mutes and voiceover scripts', () => {
  const view = planningView(vault());
  assert.deepEqual(editSegment(10, 3, 4), { seg_start: 2.5, seg_end: 4.5, fix_start: 0.5, fix_end: 1.5, duration_sec: 2, whole: false });
  const plan = planClipEdit(view, { clip: 'clip-1', duration_sec: 10, start_sec: 3, end_sec: 4, instruction: 'Ren raises the lantern.', plates: ['lantern-base'] });
  assert.deepEqual([plan.route.model, plan.route.args.mode, plan.route.args.resolution, plan.route.fallback], ['seedance_2_5', 'video_edit', '480p', undefined]);
  assert.deepEqual(plan.inputs[0], { role: 'video', asset_id: 'clip-1', crop: { start_sec: 2.5, end_sec: 4.5 } });
  assert.equal(plan.prompt, 'Use reference image 1 (lantern-base) as the exact visual identity/appearance reference. Reference image 2 is the STYLE REFERENCE: match its colour, light, ' +
    'texture and rendering only; never copy its content or its stamp. From 0.5s to 1.5s in this 2.0s video segment: Ren raises the lantern. Preserve the original camera trajectory, ' +
    'surrounding environment, lighting continuity, and motion outside the edited subject.');
  assert.deepEqual(plan.splice, { clip_asset_id: 'clip-1', replace_from_sec: 2.5, replace_to_sec: 4.5, keep_outside: true, codec: 'H.264/AAC' });
  assert.throws(() => planClipEdit(view, { clip: 'c', duration_sec: 4, start_sec: 0.2, end_sec: 3.8, instruction: 'x' }), e => e.message === 'PLAN_REFUSED' && e.details.redo_stage === 'video');

  const a1 = masterBlocks(65, 120, 4);
  assert.deepEqual([a1.seconds_per_bar, a1.bars_per_block, a1.blocks.length, a1.blocks[0].end_sec, a1.blocks.at(-1).end_sec], [2, 15, 3, 30, 65]);
  assert.deepEqual(['clip_01', 'board_3', '7', 'video/clips/clip_12.mp4'].map(clipId), ['clip_01', 'clip_03', 'clip_07', 'clip_12']);
  assert.equal(normalizeScript([{ text: ' Hello ', voice: 'Ava' }])[0].text, 'Hello');
  assert.throws(() => normalizeScript([{ text: 'a', start_sec: 1, voice: 'x', dialogue_id: 'd', moment_id: 'm' }, { text: 'b' }]), /PLAN_REFUSED/);
  assert.throws(() => normalizeScript([{ text: 'a', start_sec: 2, voice: 'x', dialogue_id: 'd', moment_id: 'm' }, { text: 'b', start_sec: 1, voice: 'x', dialogue_id: 'e', moment_id: 'm' }]), /PLAN_REFUSED/);
});
