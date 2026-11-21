import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

// What initialize itself carries (audit #8): the short CONNECT text (skill/CONNECT.md) plus one outside-host line.
// Everything longer is served on demand through get_skill / story_atom_skill / get_workflow_contract, never at connect.
const CONNECT_TEXT = readFileSync(new URL('../../skill/CONNECT.md', import.meta.url), 'utf8').trim();
const CONNECT_OUTSIDE_HOST = 'Outside hosts: no cards or buttons are needed; start a wave or job with story_atom_approval approve. Full instructions on demand: get_workflow_contract.';

const hash = text => createHash('sha256').update(text).digest('hex');
const visible = tool => tool._meta?.['openai/visibility'] !== 'private'
  && !(tool._meta?.ui?.visibility?.length && !tool._meta.ui.visibility.includes('model'));
// The served skill without its file header: the instruction text starts at the OPERATOR FLOW.
const skillBody = skill => String(skill || '').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '').replace(/^\s*# Story Atom\s*\r?\n/, '').trim();
// Studio operation names -> the tools that do the same job on this connection. Read when a Studio skill (get_studio_skill)
// names a Studio operation. Only bindings appear in the map; Studio-only operations with no tool here are left out.
const bindings = {
  projects: ['open_workspace', 'story_atom_projects'],
  build_graph: ['story_atom_pregraph_stage', 'story_atom_start', 'story_atom_pregraph_start', 'story_atom_run', 'story_atom_pregraph_promote'],
  build_graph_status: ['story_atom_run', 'get_project_state'],
  graph_note: ['story_atom_graph_note_write', 'story_atom_graph_note_inbox'],
  graph_find: ['story_atom_find'], graph_node: ['story_atom_node'], graph_window: ['story_atom_window'],
  graph_flags: ['story_atom_flags'], workspace: ['story_atom_workspace'], states: ['story_atom_states'],
  read_skill: ['get_skill'], skill_load: ['get_studio_skill'], skill: ['get_studio_skill'],
  media: ['list_media', 'morpheus_link_node_media', 'morpheus_generate_style_reference', 'morpheus_generate_all', 'morpheus_submit_review'],
  approval: ['story_atom_approval'],
  approve: ['story_atom_approve'], frame_review: ['story_atom_frame_review'], rebase: ['story_atom_rebase'],
  graph: ['story_atom_graph'], source: ['story_atom_source'], enrich: ['story_atom_enrich_start'],
  pregraph_recover: ['story_atom_pregraph_recover'], pregraph_retry: ['story_atom_pregraph_retry'],
  graph_note_investigate: ['story_atom_graph_note_investigate'],
  graph_edit: ['story_atom_change'],
  add_source: ['story_atom_addsource_build'],
  media_link: ['morpheus_link_node_media'], wave: ['morpheus_request_wave_approval', 'morpheus_read_wave'],
  assembly: ['morpheus_start_assembly', 'morpheus_read_assembly'],
  cover: ['story_atom_projects'], storyboard_approval: ['morpheus_approve_storyboard'],
  review: ['morpheus_review_results', 'morpheus_submit_review'],
  explore: ['morpheus_explore_image', 'morpheus_import_exploration_image'],
  style_reference: ['morpheus_generate_style_reference'],
};

export function createHostInstructions({ url, serviceToken, fetchImpl = fetch, now = Date.now, ttl = 60000 } = {}) {
  let cached = null, fetchedAt = 0, pending = null;
  const source = url ? new URL(url) : null;
  if (source && (source.protocol !== 'https:' || source.username || source.password || source.search || source.hash)) throw Error('INVALID_STUDIO_INSTRUCTION_URL');
  async function readJson(target) {
    const response = await fetchImpl(target, { redirect: 'error', signal: AbortSignal.timeout(5000), headers: { Accept: 'application/json', ...(serviceToken ? { Authorization: 'Bearer ' + serviceToken } : {}) } });
    if (!response.ok) throw Error('STUDIO_INSTRUCTIONS_UNAVAILABLE');
    const text = await response.text();
    if (text.length > 256000) throw Error('INVALID_STUDIO_INSTRUCTIONS');
    return JSON.parse(text);
  }
  async function load() {
    if (!source) return { status: 'not_configured' };
    if (cached && now() - fetchedAt < ttl) return { status: 'current', document: cached };
    pending ??= (async () => {
      try {
        const doc = await readJson(source.href);
        if (doc.id !== 'storyhouse.studio-agent-instructions' || typeof doc.version !== 'string' || doc.version.length > 100
          || typeof doc.content !== 'string' || doc.content.length > 64000 || doc.sha256 !== hash(doc.content)
          || !Array.isArray(doc.skill_catalog) || doc.skill_catalog.length > 100 || !Array.isArray(doc.tools)
          || !['conversation', 'opening', 'final_reply'].every(key => typeof doc.prompts?.[key] === 'string' && doc.content.includes(doc.prompts[key]))) throw Error('INVALID_STUDIO_INSTRUCTIONS');
        cached = doc; fetchedAt = now();
        return { status: 'current', document: doc };
      } catch {
        return { status: cached ? 'stale' : 'unavailable', ...(cached ? { document: cached } : {}), code: 'STUDIO_INSTRUCTIONS_UNAVAILABLE' };
      } finally { pending = null; }
    })();
    return pending;
  }
  async function document() {
    const state = await load(), doc = state.document;
    return { state, receipt: { status: state.status, ...(state.code ? { code: state.code } : {}),
      ...(doc ? { id: doc.id, version: doc.version, sha256: doc.sha256, source: doc.source, source_commit: doc.source_commit } : {}) } };
  }
  // The one instruction text an outside host receives: the Story Atom skill (one operator flow), then the exact tool list of
  // this connection. The Studio's own chat instructions are written for the Studio surface and are not pasted in: an outside
  // agent never has to apply overrides on top of a second rule set. The Studio source still supplies the skill catalog
  // (get_studio_skill) and the receipt.
  async function compose({ tools = [], skill = '' } = {}) {
    const { state, receipt } = await document(), doc = state.document;
    const available = [...new Set(tools.filter(visible).map(tool => tool.name))].sort();
    const names = new Set(available);
    const map = Object.fromEntries(Object.entries(bindings).map(([name, targets]) => {
      const supplied = targets.filter(target => names.has(target));
      return [name, { status: !supplied.length ? 'not_exposed' : supplied.length === targets.length ? 'available' : 'not_fully_exposed', tools: supplied }];
    }));
    const media = Object.fromEntries(available.filter(name => name.startsWith('morpheus_')).map(name => [name.slice(9), name]));
    const text = [skillBody(skill),
      'TOOLS ON THIS CONNECTION (call only these; every tool named above that is not here is unavailable on this connection): ' + available.join(', '),
      'Morpheus Wire skills (get_skill skill="morpheus:list") use native names; call the matching tool from this map: ' + JSON.stringify(media),
    ].filter(Boolean).join('\n\n');
    return { text, connectText: [CONNECT_TEXT, CONNECT_OUTSIDE_HOST].join('\n\n'), studio_policy: receipt, available_tools: available, studio_tool_map: map, media_tool_name_map: media,
      studio_skills: doc?.skill_catalog || [] };
  }
  async function readSkill(name) {
    const { state, receipt } = await document();
    if (state.status !== 'current' || !state.document?.skill_catalog.some(skill => skill.name === name)) throw Error('STUDIO_SKILL_UNAVAILABLE');
    const data = await readJson(source.href.replace(/\/$/, '') + '/skills/' + encodeURIComponent(name));
    if (data.name !== name || data.version !== state.document.version || data.result === undefined) throw Error('INVALID_STUDIO_SKILL');
    const rawContent = typeof data.result === 'string' ? data.result : JSON.stringify(data.result);
    const hostNote = '[OUTSIDE HOST: this Studio skill names Studio operations. Run each through the tool studio_tool_map in get_workflow_contract gives for it; skip an operation with no tool. Start waves and jobs with story_atom_approval approve; no button is needed.]\n\n';
    return { name, source: data.source, studio_policy: receipt, content: hostNote + rawContent };
  }
  return { compose, readSkill };
}
