import { z } from 'zod';
import { CID } from '../graph.js';
import { BOARD_CHECKS, CLIP_CHECKS, ROUTES, clipId, providerArguments, gate, masterBlocks, normalizeScript, planBoard, planClip, planClipEdit, planCover, planMoodboard, planPage, planPlate,
  planningView, boardScene, clipIngredients, ingredients, refused, styleOf } from '../execution/plates.js';
import { composeProjectSheet } from '../execution/reference-assets.js';
import { readVault } from '../vault/write.js';

// Production planning in the desktop's order (moodboard → plates → boards → clips or pages → edits → voiceover → assembly).
// plan_* tools compile one provider request each and return it for prepare_provider_job; they never dispatch or spend.
// They refuse until the six levels are confirmed (vault projects) or the story stage is completed (v1.5 projects).
const cid = z.string().regex(CID, 'Invalid id');
const project = { project_id: z.uuid() };
const plan = { bucket: 'media_drive', scope: 'projects:read', readOnly: true, render: 'plan' };
const strip = ({ _view, ...rest }) => rest;
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

async function context(ctx, project_id) {
  const [vault, state, onboardingDoc] = await Promise.all([
    readVault(ctx, project_id), ctx.ws.gateway('project_state', { project_id }),
    ctx.ws.readAll(project_id, 'source_files/onboarding_config.json').catch(() => ({ content: '{}' })),
  ]);
  const onboarding = JSON.parse(onboardingDoc.content || '{}');
  const story = state.stage?.stages?.find(s => s.id === 'story')?.status;
  gate(vault, story);
  const project = await ctx.ws.gateway('open_project', { project_id });
  return { vault, view: planningView(vault), style: styleOf(project.manifest, onboarding), manifest: project.manifest, state };
}
async function block(ctx, project_id, board_id) {
  const doc = await ctx.ws.readAll(project_id, 'story/cut.json').catch(e => { if (e.status === 404) throw refused('Save the cut first (set_cut)', ['story/cut.json']); throw e; });
  const cut = JSON.parse(doc.content);
  const b = (cut.blocks || []).find(x => x.board_id === board_id);
  if (!b) throw refused('No ' + board_id + ' in the cut; boards are ' + (cut.blocks || []).map(x => x.board_id).join(', '));
  return { cut, block: b, index: (cut.blocks || []).indexOf(b) + 1 };
}
const sheetSpec = z.object({kind:z.enum(['cast','props','locations']),asset_id:z.uuid()}).strict();
async function verifiedSheetInputs(ctx,project_id,expected,provided) {
  if (!Array.isArray(provided) || provided.length !== expected.length) throw refused('Prepare the verified board ingredient sheets before planning', ['prepare_board_ingredients']);
  const used = new Set(), resolved=[];
  for (const kind of expected) {
    const match=provided.find(x=>x.kind===kind.kind);
    if(!match || used.has(match.asset_id))throw refused('Prepared sheets do not match this board', [kind.kind]);
    used.add(match.asset_id);
    const asset=await ctx.ws.gateway('media_capability',{project_id,asset_id:match.asset_id});
    const ids=kind.rows.flatMap(r=>r.plates.map(p=>p.asset_id));
    if(asset.status!=='ready'||asset.mime_type!=='image/png'||asset.metadata?.derived_kind!=='ingredient_sheet' ||
      JSON.stringify(asset.metadata?.source_asset_ids)!==JSON.stringify(ids))
      throw refused('Ingredient sheet no longer matches the current approved references', [kind.kind]);
    resolved.push({role:'sheet',asset_id:match.asset_id});
  }
  return resolved;
}
const shot = z.object({ action: z.string().max(2000).optional(), size: z.string().max(80).optional(), angle: z.string().max(80).optional(), movement: z.string().max(120).optional(),
  positions: z.array(z.string().max(200)).max(12).optional(), continuity: z.string().max(1000).optional(), renderer_prompt: z.string().max(6000).optional(),
  shot: z.record(z.string().max(40), z.string().max(600)).optional() }).strict();

export const productionTools = [
  {
    ...plan, name: 'plan_moodboard', title: 'Plan the style moodboard',
    description: 'The six text-only style samples (Soul 2, 16:9 2k; Z Image fallback) that become the stamped STYLE REFERENCE grid every later image carries. visual_style describes the person\'s own reference images.',
    input: z.object({ ...project, look: z.string().max(400).default(''), visual_style: z.string().max(1200).default('') }).strict(),
    run: async (ctx, p) => {
      const c = await context(ctx, p.project_id);
      const samples = planMoodboard(c.style, { seed: [c.manifest.mediaStyle, p.look, p.project_id].join('|'), look: p.look, visual_style: p.visual_style });
      return { data: { project_id: p.project_id, samples, association: { role: 'style_guide', note: 'Link the stitched grid as style_guide; the stage gate reads it.' } },
        summary: 'Planned ' + plural(samples.length, 'style sample') + '.' };
    },
  },
  {
    ...plan, name: 'plan_plate', title: 'Plan a reference plate',
    description: 'One reference plate as the desktop renders it: a character, prop or location base (text only), or an edit of that base (age, wardrobe, condition, prop mode, ' +
      'place-within-place, six-view tour) with the base and the STYLE REFERENCE as inputs. Returns the route, prompt, inputs and the association to link the result with.',
    input: z.object({ ...project, target: cid, plate: z.enum(['base', 'age', 'place', 'mode', 'condition', 'tour']).default('base'), slug: z.string().max(80).optional(), note: z.string().max(2000).default('') }).strict(),
    run: async (ctx, p) => {
      const c = await context(ctx, p.project_id);
      const data = planPlate(c.view, c.style, p);
      return { data: { project_id: p.project_id, target: p.target, plate: p.plate, ...data }, summary: 'Planned the ' + p.plate + ' plate for ' + p.target + ' on ' + data.route.model + '.' };
    },
  },
  {
    name:'prepare_board_ingredients',title:'Prepare board ingredient sheets',bucket:'media_drive',scope:['projects:read','media:read','media:write'],mutation:true,render:'receipt',ui:true,
    description:'Compose reusable, graph-scoped cast, prop and location reference sheets from verified tagged assets for the selected Director Board.',
    input:z.object({...project,board_id:z.string().regex(/^board_\d{2,3}$/)}).strict(),
    run:async(ctx,p)=>{
      const c=await context(ctx,p.project_id);
      const {block:b}=await block(ctx,p.project_id,p.board_id);
      const ing=ingredients(c.view,boardScene(c.view,b));
      if(ing.missing.length)return {data:{project_id:p.project_id,board_id:p.board_id,status:'needs_references',sheets:[],missing:ing.missing,can_generate:false},summary:'Reference selection is incomplete for '+p.board_id+'; missing or ambiguous state plates are listed for recovery.',view:{project_id:p.project_id,tab:'media'}};
      const sheets=[];
      for(const s of ing.sheets){
        const output=await composeProjectSheet(ctx,{project_id:p.project_id,kind:s.kind,rows:s.rows.map(r=>({cid:r.cid,asset_ids:r.plates.map(x=>x.asset_id)}))});
        sheets.push({kind:s.kind,asset_id:output.asset_id});
      }
      return {data:{project_id:p.project_id,board_id:p.board_id,sheets,style_asset_id:c.view.style.asset_id},summary:'Prepared '+sheets.length+' verified ingredient sheets.',view:{project_id:p.project_id,tab:'media'}};
    },
  },
  {
    ...plan, name: 'plan_board', title: 'Plan a Director Board',
    description: 'One Director Board for a board block of the cut: the preset verbatim, the six anchoring-moment frames with the host\'s direction (frame_director emit), ' +
      'the cast, prop and place sheets and the STYLE REFERENCE, on GPT Image 2.5 Flare 4k 16:9. Inspect the render against the board checks; one tune is allowed.',
    input: z.object({ ...project, board_id: z.string().regex(/^board_\d{2,3}$/), look: z.string().max(400).default(''), shots: z.array(shot).max(6).default([]), prepared_sheets:z.array(sheetSpec).max(3).default([]) }).strict(),
    run: async (ctx, p) => {
      const c = await context(ctx, p.project_id);
      const { block: b, index } = await block(ctx, p.project_id, p.board_id);
      const preliminary = planBoard(c.view, c.style, { project_name: c.manifest.name, look: p.look, block: b, index, shots: p.shots });
      const ingredientAssets=await verifiedSheetInputs(ctx,p.project_id,preliminary.sheets,p.prepared_sheets);
      const data = planBoard(c.view, c.style, { project_name: c.manifest.name, look: p.look, block: b, index, shots: p.shots,ingredientAssets });
      return { data: { project_id: p.project_id, ...data, inspection: { checks: BOARD_CHECKS, tune_once: true } }, summary: 'Planned ' + p.board_id + ' (' + data.prompt.length + ' characters).' };
    },
  },
  {
    ...plan, name: 'plan_clip', title: 'Plan a clip',
    description: 'Compile the frozen SAMO video template from the authoritative Story Atom genre and six consecutive verbatim time points. ' +
      'Seedance 2.5 omni_reference, 30 seconds, 480p, native audio. Inputs: director board, location sheet, cast sheet, prop sheet; no style reference. ' +
      'Source and genre come only from the trusted service bridge. Missing bridge, source or sheets refuse; partial boards await the specified template decision.',
    input: z.object({ project_id: z.string().regex(/^[a-z]+(?:_[a-z0-9]+)*$/), workspace_id: z.string().regex(/^[a-z]+(?:_[a-z0-9]+)*$/),
      board_id: z.string().regex(/^board_[0-9]+$/), prepared_sheets:z.array(sheetSpec).max(3).default([]) }).strict(),
    run: async (ctx, p) => {
      if (typeof ctx.storyatom?.readWorkspaceMediaContext !== 'function')
        throw refused('The trusted Story Atom workspace media bridge is unavailable', ['readWorkspaceMediaContext']);
      const mediaContext = await ctx.storyatom.readWorkspaceMediaContext({ project_id: p.project_id, workspace_id: p.workspace_id });
      if (mediaContext?.project_id !== p.project_id || mediaContext?.workspace_id !== p.workspace_id)
        throw refused('Story Atom media context does not match the selected project and workspace', ['project_id', 'workspace_id']);
      const c = await context(ctx, p.project_id);
      const { block: b } = await block(ctx, p.project_id, p.board_id);
      const board = c.vault.nodes.flatMap(n => b.cids.includes(n.cid) ? (n.media || []).filter(m => m.role === 'director_board' && m.current !== false) : [])[0];
      if (!board) throw refused('Render and link ' + p.board_id + ' first: the clip follows its board', [p.board_id + ' director_board']);
      const required = clipIngredients(c.view, b);
      const ingredientAssets = (await verifiedSheetInputs(ctx, p.project_id, required.sheets, p.prepared_sheets))
        .map((asset, index) => ({ ...asset, kind: required.sheets[index].kind }));
      const data = planClip(c.view, c.style, { block: b, board, mediaContext, ingredientAssets });
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, ...data, inspection: { checks: CLIP_CHECKS } }, summary: 'Planned the ' + data.duration_seconds + '-second clip for ' + p.board_id + '.' };
    },
  },
  {
    ...plan, name: 'plan_page', title: 'Plan a comic page',
    description: 'One comic page (GPT Image 2.5 Flare, 2:3) from rendered frames in story order, with the page layout and lettered balloons, from the desktop comic page template.',
    input: z.object({ ...project, board_id: z.string().regex(/^board_\d{2,3}$/).optional(), frames: z.array(z.uuid()).min(1).max(9), beats: z.array(cid).min(1).max(30), layout: z.string().min(1).max(400),
      balloons: z.array(z.object({ panel: z.number().int().min(1).max(9), speaker: z.string().max(80), line: z.string().max(400) }).strict()).max(30).default([]) }).strict(),
    run: async (ctx, p) => {
      const c = await context(ctx, p.project_id);
      return { data: { project_id: p.project_id, ...planPage(c.view, c.style, p) }, summary: 'Planned a comic page from ' + plural(p.frames.length, 'frame') + '.' };
    },
  },
  {
    ...plan, name: 'plan_cover', title: 'Plan the cover',
    description: 'The project\'s 2:3 one-sheet as the desktop makes it: the style sentence, the film from the root span, the two leads in the wardrobe they wear most, their main place ' +
      'and a key prop, then the title lettered exactly. With a STYLE REFERENCE it is an edit from those plates (GPT Image 2.5 Flare, high, 2K; Nano Banana 2.1); without one, a first ' +
      'image from text (Soul 2.0; Z Image). Linked as the root span\'s primary thumbnail. words is the person\'s own direction for the cover.',
    input: z.object({ ...project, look: z.string().max(400).default(''), words: z.string().max(2000).default('') }).strict(),
    run: async (ctx, p) => {
      const c = await context(ctx, p.project_id);
      const root = c.vault.nodes.find(n => n.type === 'span' && n.fields?.root === true);
      const data = planCover(c.view, c.style, { title: c.manifest.name, synopsis: root?.body || '', look: p.look, words: p.words });
      return { data: { project_id: p.project_id, ...data }, summary: 'Planned the cover on ' + data.route.model + ' with ' + data.inputs.length + ' input images.' };
    },
  },
  {
    ...plan, name: 'plan_clip_edit', title: 'Plan a clip edit',
    description: 'Fix one window of a clip that is mostly right: crop the window plus 0.5 s handles, edit it with Seedance 2.5 video_edit (480p; Kling video edit as fallback) ' +
      'and splice it back on the same frame boundaries. A window covering the whole clip is refused toward a video redo.',
    input: z.object({ ...project, clip_asset_id: z.uuid(), duration_sec: z.number().positive().max(60), start_sec: z.number().min(0).max(60), end_sec: z.number().positive().max(60),
      instruction: z.string().min(1).max(2000), replacement_plates: z.array(z.uuid()).max(6).default([]) }).strict(),
    run: async (ctx, p) => {
      const c = await context(ctx, p.project_id);
      const data = planClipEdit(c.view, { clip: p.clip_asset_id, duration_sec: p.duration_sec, start_sec: p.start_sec, end_sec: p.end_sec, instruction: p.instruction, plates: p.replacement_plates });
      return { data: { project_id: p.project_id, ...data }, summary: 'Planned an edit of ' + data.segment.seg_start + '–' + data.segment.seg_end + ' s.' };
    },
  },
  {
    ...plan, name: 'plan_voiceover', title: 'Plan a voiceover',
    description: 'A voiceover from an approved script on the ElevenLabs engine of Higgsfield text2speech_v2 (Seed Audio as fallback), track VO, one provider request per line. ' +
      'Lines are all timed or none; timed lines name their dialogue and story moment and a reviewed voice.',
    input: z.object({ ...project, lines: z.array(z.object({ text: z.string().min(1).max(600), voice: z.string().max(120).default(''), start_sec: z.number().min(0).optional(),
      dialogue_id: cid.optional(), moment_id: cid.optional() }).strict()).min(1).max(40) }).strict(),
    run: async (ctx, p) => {
      await context(ctx, p.project_id);
      const lines = normalizeScript(p.lines);
      // Speech takes no picture style: prepare_provider_job sends an audio tool's details as the prompt, unprefixed.
      const prepare = lines.map((l, i) => ({ line: i + 1, item_key: 'vo:' + (i + 1), provider: 'higgsfield', stage: 'video', preset: '', details: l.text,
        ...providerArguments(ROUTES.voiceover, l.voice ? { voice_id: l.voice } : {}, {}), medias: [] }));
      return { data: { project_id: p.project_id, kind: 'morpheus.media_plan/v1', job: 'voiceover', stage: 'video', provider: 'higgsfield', route: { name: 'voiceover', ...ROUTES.voiceover },
        lines, dialogue: lines.map(l => ({ text: l.text, voice: l.voice })), prepare,
        ...(lines.some(l => !l.voice) ? { notes: ['Lines without a voice need a voice_id from the provider\'s voice list before they are prepared.'] } : {}),
        association: { role: 'audio_track', association_meta: { track: 'VO' } } },
        summary: 'Planned a voiceover of ' + plural(lines.length, 'line') + '.' };
    },
  },
  {
    name: 'set_master_audio', title: 'Set the master song', bucket: 'media_drive', scope: ['projects:write', 'media:read'], render: 'receipt', mutation: true,
    description: 'Make an uploaded song track A1, the pacing spine: link it as an audio_track and save its bar-aligned blocks (about 30 s each) in story/audio.json.',
    input: z.object({ ...project, idempotency_key: z.string().min(8).max(100), asset_id: z.uuid(), duration_sec: z.number().positive().max(7200), bpm: z.number().min(20).max(300).default(120),
      beats_per_bar: z.number().int().min(1).max(12).default(4), cid: cid.optional() }).strict(),
    run: async (ctx, p) => {
      const vault = await readVault(ctx, p.project_id);
      const anchor = p.cid || vault.nodes.find(n => n.type === 'span' && n.fields?.root === true)?.cid || vault.nodes.find(n => n.type === 'syn')?.cid || vault.nodes[0]?.cid;
      if (!anchor) throw refused('Write the root span first; the song is linked to it');
      const timing = masterBlocks(p.duration_sec, p.bpm, p.beats_per_bar);
      const link = strip(await ctx.ws.gateway('node_link', { project_id: p.project_id, idempotency_key: p.idempotency_key + ':link', cid: anchor, asset_id: p.asset_id, role: 'audio_track',
        is_primary_thumbnail: false, association_meta: { track: 'A1' } }));
      const saved = await ctx.ws.writeDocument(p.project_id, 'story/audio.json', JSON.stringify({ kind: 'morpheus.audio/v1', A1: { asset_id: p.asset_id, duration_sec: p.duration_sec, ...timing } }),
        'application/json', p.idempotency_key + ':doc');
      return { data: { project_id: p.project_id, track: 'A1', anchor, blocks: timing.blocks.length, document_revision: saved.document_revision, project_revision: link.project_revision },
        summary: 'Set the master song: ' + plural(timing.blocks.length, 'block') + ' of ' + timing.bars_per_block + ' bars.' };
    },
  },
  {
    name: 'set_clip_audio', title: 'Mute clips in the edit', bucket: 'media_drive', scope: 'projects:write', render: 'receipt', mutation: true,
    description: 'Which clips play silent in the stitched film (story/clip_audio.json). An empty list unmutes all; every other clip keeps its own sound under the music and voiceover.',
    input: z.object({ ...project, idempotency_key: z.string().min(8).max(100), muted: z.array(z.string().min(1).max(120)).max(200) }).strict(),
    run: async (ctx, p) => {
      const muted = [...new Set(p.muted.map(clipId))].sort();
      const saved = await ctx.ws.writeDocument(p.project_id, 'story/clip_audio.json', JSON.stringify({ muted }), 'application/json', p.idempotency_key);
      return { data: { project_id: p.project_id, muted, document_revision: saved.document_revision }, summary: muted.length ? 'Muted ' + muted.join(', ') + '.' : 'Every clip plays its own sound.' };
    },
  },
];
