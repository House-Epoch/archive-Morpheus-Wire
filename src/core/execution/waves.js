import { ROUTES, gate, planningView, plateKey, clipKey, refused, CLIP_MAX_SECONDS, CLIP_MIN_SECONDS } from './plates.js';
import { atomClass } from '../vault/kinds.js';
import { readVault } from '../vault/write.js';
import { providerById } from '../providers.js';

// Generation waves: the paid media of a project in four approvable chunks, counted from the graph before anything renders.
//   references  the moodboard samples (when there is no style reference yet) and every plate the graph still needs
//   cover       the 2:3 one-sheet
//   frames      one Director Board per block of the cut
//   output      one clip per block (480p, priced by its seconds), or one comic page per block, plus voiceover lines
// Only what is missing is counted: a current plate, board or clip is never priced again.
export const WAVES = Object.freeze({
  references: { order: 1, title: 'Reference plates', stages: ['moodboard', 'references'] },
  cover: { order: 2, title: 'Cover', stages: ['cover'] },
  frames: { order: 3, title: 'Director Boards', stages: ['frames'] },
  output: { order: 4, title: 'Output media', stages: ['video', 'frames'] },
});
export const CEILING_FACTOR = 1.25;
export const UNIT = 'Higgsfield credits';

// Higgsfield prices for the routes as Morpheus sends them, read with generate_*'s get_cost (no job) on 2026-10-16.
// The live quote is used when the account is connected; this table is the fallback and says so on every item.
export const PRICE_TABLE = Object.freeze({
  checked: '2026-10-16',
  entries: [
    // SAMO 04 specifies a one-credit fallback estimate; a live provider quote may differ.
    { model: 'seedream_5_0_flash', credits: 1 },
    { model: 'soul_2', credits: 1 },
    { model: 'z_image', credits: 0.15 },
    { model: 'gpt_image_2_5', match: { quality: 'high', resolution: '4k' }, credits: 4.25 },
    { model: 'gpt_image_2_5', match: { quality: 'high', resolution: '2k' }, credits: 2.75 },
    // Read-only Higgsfield estimate_image_cost verified 2026-10-19 for the SAMO cast sheet fallback.
    { model: 'gpt_image_2_5', match: { quality: 'medium', resolution: '2k' }, credits: 1 },
    { model: 'gpt_image_2_5', match: { quality: 'medium' }, credits: 0.5 },
    { model: 'gpt_image_2_5', credits: 0.25 },
    { model: 'nano_banana_2_1', match: { resolution: '4k' }, credits: 3 },
    { model: 'nano_banana_2_1', match: { resolution: '2k' }, credits: 2 },
    { model: 'nano_banana_2_1', credits: 1.5 },
    { model: 'seedance_2_5', match: { mode: 'omni_reference', resolution: '480p' }, per_second: 3 },
    { model: 'grok_video_v15', match: { resolution: '480p' }, per_second: 2.5 },
    { model: 'kling_video_edit', match: { mode: 'std' }, per_second: 1.5 },
    { model: 'text2speech_v2', credits: 0.15 },
    { model: 'seed_audio', credits: 0.3 },
  ],
});
const round2 = n => Math.round(n * 100) / 100;
export function tablePrice(params, seconds = null) {
  const e = PRICE_TABLE.entries.find(x => x.model === params.model && Object.entries(x.match || {}).every(([k, v]) => params[k] === v));
  if (!e) return null;
  return e.per_second ? (seconds ? round2(e.per_second * seconds) : null) : e.credits;
}

const list = v => (Array.isArray(v) ? v : v == null ? [] : [v]).filter(x => typeof x === 'string' && x);
const bound = n => list(n.fields?.at).length > 0 || list(n.fields?.during).length > 0;
const slugs = arr => (Array.isArray(arr) ? arr : []).map(x => x?.slug).filter(s => typeof s === 'string' && /^[A-Za-z0-9_-]{1,80}$/.test(s));
const current = (n, role, pred = () => true) => (n?.media || []).some(m => m.role === role && m.current !== false && pred(m));

// One item: what it is, which route makes it, and its price on the primary model and the fallback.
function item(key, label, stage, route, { seconds = null, fallbackSeconds = null } = {}) {
  const r = ROUTES[route];
  const params = { model: r.model, ...r.args, ...(seconds ? { duration: seconds } : {}) };
  const fallback = r.fallback ? { model: r.fallback, ...r.fallback_args, ...(fallbackSeconds ? { duration: fallbackSeconds } : {}) } : null;
  return { key, label, stage, route, tool: r.tool, model: r.model, fallback: r.fallback || null, params, fallback_params: fallback,
    ...(seconds ? { seconds } : {}), ...(fallbackSeconds ? { fallback_seconds: fallbackSeconds } : {}) };
}

// The cut's blocks (set_cut), or a refusal naming it.
async function cutBlocks(ctx, project_id) {
  const doc = await ctx.ws.readAll(project_id, 'story/cut.json').catch(e => { if (e.status === 404) throw refused('Save the cut first (set_cut): boards and clips are counted per block', ['story/cut.json']); throw e; });
  return JSON.parse(doc.content).blocks || [];
}
const blockSeconds = b => Math.min(CLIP_MAX_SECONDS, Math.max(CLIP_MIN_SECONDS, Math.round((b.duration_ms || 0) / 1000)));
const blockHas = (view, b, role) => b.cids.some(cid => current(view.nodes.get(cid), role, m => !m.association_meta?.board_id || m.association_meta.board_id === b.board_id));

export async function waveItems(ctx, project_id, wave, { tours = true, voiceover_lines = 0 } = {}) {
  if (!WAVES[wave]) throw refused('Waves are references, cover, frames and output');
  const [vault, state, project] = await Promise.all([readVault(ctx, project_id), ctx.ws.gateway('project_state', { project_id }), ctx.ws.gateway('open_project', { project_id })]);
  gate(vault, state.stage?.stages?.find(s => s.id === 'story')?.status);
  const view = planningView(vault);
  const nodes = vault.nodes.filter(n => n.scope == null);
  const of = cls => nodes.filter(n => atomClass(n.type) === cls);
  const items = [];
  if (wave === 'references') {
    if (!view.style) for (let i = 1; i <= 6; i++) items.push(item('moodboard:' + i, 'Style sample ' + i + ' of 6', 'moodboard', 'moodboard_sample'));
    const plate = (n, plateKind, route, label, slug) => { if (!view.plateOf(n, plateKind, slug ?? null)) items.push(item(plateKey(n.cid, plateKind, slug), view.title(n) + ': ' + label, 'references', route)); };
    const cast = of('character').filter(bound);
    for (const n of cast) {
      plate(n, 'base', 'person_base', 'identity plate');
      // The first age is the identity plate; every later age is an edit of it.
      for (const s of slugs(n.fields?.ages).slice(1)) plate(n, 'age', 'person_age', 'age ' + s, s);
    }
    for (const w of of('wardrobe').filter(w => list(w.fields?.depends_on).some(d => cast.some(c => c.cid === d)))) {
      plate(w, 'base', 'wardrobe', 'wardrobe plate');
      for (const s of slugs(w.fields?.conditions)) plate(w, 'condition', 'condition', 'condition ' + s, s);
    }
    for (const n of of('prop').filter(bound)) {
      plate(n, 'base', 'prop_base', 'object plate');
      for (const s of slugs(n.fields?.modes)) plate(n, 'mode', 'prop_mode', 'mode ' + s, s);
    }
    for (const n of of('location').filter(bound)) {
      plate(n, 'base', 'place_base', 'establishing plate');
      for (const s of slugs(n.fields?.places)) plate(n, 'place', 'sublocation', 'place ' + s, s);
      if (tours) plate(n, 'tour', 'tour', 'six-view tour');
    }
  } else if (wave === 'cover') {
    const root = of('span').find(n => n.fields?.root === true);
    if (!root) throw refused('Write the root span first: the cover is its primary thumbnail', ['root span']);
    if (!current(root, 'thumbnail', m => m.is_primary_thumbnail)) items.push(item('cover', 'Cover: 2:3 one-sheet', 'cover', view.style ? 'cover_edit' : 'cover_base'));
  } else if (wave === 'frames') {
    for (const b of await cutBlocks(ctx, project_id)) if (!blockHas(view, b, 'director_board'))
      items.push(item('board:' + b.board_id, 'Director Board ' + b.board_id.replace('board_', '') + ' (' + blockSeconds(b) + ' s)', 'frames', 'director_board'));
  } else {
    const comic = String(project.manifest?.scope || '').toLowerCase() === 'comic';
    for (const b of await cutBlocks(ctx, project_id)) {
      if (comic) { items.push(item('page:' + b.board_id, 'Comic page for ' + b.board_id, 'frames', 'comic_page')); continue; }
      if (blockHas(view, b, 'shot_render')) continue;
      const s = blockSeconds(b);
      items.push(item(clipKey(b.board_id), 'Clip ' + b.board_id.replace('board_', '') + ': ' + s + ' s at 480p with sound', 'video', 'clip',
        { seconds: s, fallbackSeconds: Math.min(s, ROUTES.clip.fallback_max_seconds) }));
    }
    for (let i = 1; i <= voiceover_lines; i++) items.push(item('vo:' + i, 'Voiceover line ' + i, 'video', 'voiceover'));
  }
  return { view, project, items };
}

// Live quote through the provider's own get_cost (no job is created). It runs only when the tool's schema says it takes
// get_cost, so a provider that dropped the flag can never be sent a real generation by an estimate.
const takesGetCost = tool => JSON.stringify(tool?.inputSchema || {}).includes('"get_cost"');
const costOf = result => {
  const direct = result?.structuredContent?.cost?.credits;
  if (typeof direct === 'number') return direct;
  try { const c = JSON.parse(result?.content?.[0]?.text || '{}').cost?.credits; return typeof c === 'number' ? c : null; } catch { return null; }
};
async function liveQuotes(ctx, items) {
  const quotes = new Map();
  const wanted = new Map();
  for (const it of items) for (const p of [it.params, it.fallback_params].filter(Boolean)) wanted.set(it.tool + '|' + JSON.stringify(p), { tool: it.tool, params: p });
  try {
    await ctx.providers.session(providerById('higgsfield'), ctx.identity.owner, async session => {
      const tools = await session.tools();
      for (const [sig, { tool, params }] of wanted) {
        const t = tools.find(x => x.name === tool);
        if (!takesGetCost(t)) continue;
        const r = await session.call(tool, { params: { ...params, prompt: 'Price check', get_cost: true } });
        const c = costOf(r);
        if (c != null) quotes.set(sig, c);
      }
    });
  } catch { /* not connected or unavailable: the price table prices everything */ }
  return quotes;
}

export async function priceItems(ctx, items, { live = true } = {}) {
  const quotes = live && items.length ? await liveQuotes(ctx, items) : new Map();
  let quoted = 0, tabled = 0;
  const priced = items.map(it => {
    const price = p => {
      if (!p) return { credits: null, source: null };
      const q = quotes.get(it.tool + '|' + JSON.stringify(p));
      if (q != null) return { credits: q, source: 'provider_quote' };
      return { credits: tablePrice(p, p.duration ?? null), source: 'price_table' };
    };
    const main = price(it.params), fb = price(it.fallback_params);
    if (main.credits == null) throw refused('No price for ' + it.model + ' as Morpheus sends it; quote it with the provider first', [it.key]);
    main.source === 'provider_quote' ? quoted++ : tabled++;
    return { ...it, credits: main.credits, fallback_credits: fb.credits, price_source: main.source };
  });
  const estimate = round2(priced.reduce((sum, it) => sum + it.credits, 0));
  return { items: priced, estimate_credits: estimate, ceiling_credits: Math.ceil(estimate * CEILING_FACTOR * 100) / 100,
    price_source: quoted && tabled ? 'mixed' : quoted ? 'provider_quote' : 'price_table', unit: UNIT, price_table_checked: PRICE_TABLE.checked };
}

export const selected = (items, { include = [], exclude = [] } = {}) => {
  const hit = (key, pats) => pats.some(p => key === p || (p.endsWith(':') || p.endsWith('*') ? key.startsWith(p.replace(/\*$/, '')) : false));
  return items.filter(it => (!include.length || hit(it.key, include)) && !hit(it.key, exclude));
};
