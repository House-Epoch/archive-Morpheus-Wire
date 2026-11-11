import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

// The canonical operator flow (skill/OPERATOR-FLOW.md) leads the full on-demand instruction text.
const OPERATOR_FLOW = readFileSync(new URL('../../skill/OPERATOR-FLOW.md', import.meta.url), 'utf8').trim();
// What initialize itself carries (audit #8): the same short CONNECT text the direct host sends (skill/CONNECT.md,
// at most ~1.5 KB), plus the outside-host approval line. Everything longer - operator flow, Studio body, full
// skill - is served on demand through get_skill / story_atom_skill / get_workflow_contract, never at connect.
const CONNECT_TEXT = readFileSync(new URL('../../skill/CONNECT.md', import.meta.url), 'utf8').trim();
const CONNECT_OUTSIDE_HOST = 'Outside hosts: there are no Studio cards or buttons. Approvals are conversational - story_atom_approval approve (delegated_in_chat:true accepted) or present/confirm - and no price ever blocks. Full instructions on demand: get_skill.';

const hash = text => createHash('sha256').update(text).digest('hex');
const visible = tool => tool._meta?.['openai/visibility'] !== 'private'
  && !(tool._meta?.ui?.visibility?.length && !tool._meta.ui.visibility.includes('model'));
const bindings = {
  projects: ['open_workspace', 'story_atom_projects'],
  build_graph: ['story_atom_start', 'story_atom_pregraph_start', 'story_atom_run'],
  build_graph_status: ['story_atom_run', 'get_project_state'],
  graph_note: ['story_atom_graph_note_write', 'story_atom_graph_note_inbox'],
  graph_find: ['story_atom_find'], graph_node: ['story_atom_node'], graph_window: ['story_atom_window'],
  graph_flags: ['story_atom_flags'], workspace: ['story_atom_workspace'], states: ['story_atom_states'],
  read_skill: ['get_skill', 'morpheus_get_skill'], skill_load: ['get_studio_skill'], skill: ['get_studio_skill'],
  media: ['morpheus_list_media', 'morpheus_link_node_media', 'morpheus_generate_style_reference', 'morpheus_generate_all', 'morpheus_submit_review'],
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
  async function compose({ tools = [], skill = '' } = {}) {
    const { state, receipt } = await document(), doc = state.document;
    const available = [...new Set(tools.filter(visible).map(tool => tool.name))].sort();
    const names = new Set(available);
    const studioNames = (doc?.tools || []).map(tool => tool.function?.name || tool.name).filter(name => typeof name === 'string');
    const map = Object.fromEntries([...new Set([...studioNames, ...Object.keys(bindings)])].map(name => {
      const targets = bindings[name];
      if (!targets) return [name, { status: 'not_exposed', tools: [] }];
      const supplied = targets.filter(target => names.has(target));
      return [name, { status: targets.length === supplied.length ? 'available' : 'not_fully_exposed', tools: supplied }];
    }));
    const media = Object.fromEntries(available.filter(name => name.startsWith('morpheus_')).map(name => [name.slice(9), name]));
    const frameLimit = tools.find(tool => tool.name === 'story_atom_frame_review')?.inputSchema?.properties?.time_points?.maxItems;
    const adaptation = [
      'MCP EXECUTION BINDINGS FOR THIS CONNECTION',
      'The full Studio text below is the actual Studio conversation, opening and final-reply instruction body. Its internal tool names and UI references describe the Studio surface. Preserve its behavior and production order; execute through the current MCP catalog and schemas below, never invented Studio-only calls.',
      'OVERRIDES FOR OUTSIDE HOSTS (these win over the Studio body below wherever they differ): there are no Studio UI cards or buttons. Graph authoring has two clean lanes: Lane A (Direct Agent Authoring) creates a project via story_atom_projects action:"create" and directly writes time_point beats, 40 LEVEL DAG kinds, states, and semantic_relation edges via story_atom_change without running story_atom_start; Lane B (Automated Script Ingestion) cuts a script into sequential time points (~25 tokens each, with no fixed duration lock in the graph) via story_atom_start, and one story_atom_pregraph_start call then runs the whole hybrid build in the background: roster of cast and places, Time Graph and grouped calls, culture and bind, per-entity enrichment, story levels, staging with the look of each frame, compile and write into the project graph. story_atom_run reports the wave in steps (roster, time_graph, grouped, culture_bind, enrich, l5, l6, staging, compile, write). Do not flag or try to manually repair nodes while it runs. A failed model call is retried by the next story_atom_pregraph_start (answered calls are never paid twice); story_atom_enrich_start reruns only the enrichment waves. Where the Studio body says you never approve, or that a chat yes is not approval: no price approval is needed (owner decision 2026-11-09); start a wave or job yourself with story_atom_approval approve (delegated_in_chat:true is accepted, not required); a known estimate comes back as information. Where the Studio body says to hide or never show internal frame sheets: all media is shown, including director boards and storyboard frames, as it is made with its seven-day link (the MCP App widget renders the pictures in the conversation; on ChatGPT include display.markdown in your reply, and on Claude include display.link_markdown instead—never use ![...](...) or <url> in Claude replies); final prompts are shown on request and on the approval.',
      'A new approved source uses story_atom_start (or for large scripts up to 100k words / 2 MB, story_atom_projects action:"reserve_source_upload", PUT the text to upload_url, and pass upload_token as source_path to story_atom_start), then story_atom_pregraph_start and story_atom_run. Never drive the retired next/submit window loop. Read the same saved project back after completion using the canonical bounded read order: scenes (story_atom_projects action:"scenes") -> readiness (story_atom_projects action:"readiness") -> find (story_atom_find) -> window (story_atom_window with snap:true) -> node (story_atom_node, with bounded inbound_relations) -> state_at (story_atom_projects action:"state_at").',
      'CONNECTOR FLOW (text only, no widgets): 1 story_atom_start (ingest) and poll story_atom_run. 2 story_atom_pregraph_start and poll story_atom_run until done (one call builds the whole graph, enrichment included). 3 story_atom_enrich_start only to rerun the enrichment waves (optional after a clean build), then poll story_atom_run. 4 The person confirms the story (story_atom_projects confirm_story). 5 Style reference first: morpheus_generate_style_reference makes ONE Z-Image picture with the diagonal STYLE REFERENCE ONLY banner (or if the person uploaded/supplied a style reference image, link it directly on the media_style node with role style_ref, or pass it in reference_media_ids to morpheus_explore_image on nano-banana-2.1); show it, wait for the person to confirm, then link it on the media_style node with role style_ref. Fast API exploration: morpheus_explore_image (or Studio fill_fields action:"explore") generates fast exploration pictures via the API tool (Z-Image Turbo with no input image for fast exploration; nano-banana-2.1 when reference_media_ids is given) and morpheus_import_exploration_image makes the picked image the base of a cast member or place; morpheus_compose_style_sheet is not the style reference. 6 Cover: lock the main cast and place identities, then the cover (story_atom_projects cover with a linked picture). 7 Cast & location images ("Generate the rest" & optional props): call morpheus_generate_all (or Studio wave action:"fill_rest" / POST /studio-api/fill-rest) for the "Generate the rest" option—it automatically generates and links first identity pictures for all remaining unpictured cast members and locations and freezes the references wave at one price; or request a references wave directly via morpheus_request_wave_approval. Props are optional: props do not require reference images and are excluded from auto-generation unless the person specifically asks to image a prop. Request the wave, then story_atom_approval present and confirm with the real answer from the person, or story_atom_approval approve with delegated_in_chat:true when the person delegated that approval to you in the chat. Once approved, the service prepares and runs the wave items itself (no per-item call, no provider argument); morpheus_read_wave shows the jobs. Review each item with morpheus_review_results and morpheus_submit_review (keep, or redo with a reason). 8 Storyboards: a wave of 4-cell boards (2K), same approval; keep or redo every frame; morpheus_approve_storyboard records the board approval. 9 Director board: Luna formats the video prompt from the board image and the time-point slices; show the board and the final prompt. 10 Clips (native Seedance on Morpheus Wire’s key, with clip duration_seconds determined by the workspace arrangement pick or board): a clip starts only after its frames are kept and its storyboard is approved, by design; a waiting clip is not an error. 11 Assembly: morpheus_start_assembly then morpheus_read_assembly. A single prepared job (the Studio Make this change cast edit on route cast_edit, or one image on studio_image) is approved by story_atom_approval approve with job_id and delegated_in_chat:true. A failed image job is redone with morpheus_retry_failed_image_job; a wrong picture on a node is removed with morpheus_unlink_node_media. No provider argument is needed: native routes are the default. Native routes: images on Replicate (Z-Image for the style reference and the first exploration with no input; nano-banana-2.1 with google_search and image_search for everything with an input image; cast and storyboards at 2K, others 1K); video is Seedance on Morpheus Wire’s own key, not the person’s account. A provider is optional: pass one only if the person asked for it.',
      'Source segmentation is performed by the service using token boundaries, not word counts. Never equate 25 words with 25 tokens or manually window the source. Time points in the graph are pure sequential narrative beats (ordered and laned via lane for concurrent/non-linear story threads) with zero duration; pacing, clip duration_seconds, and panel/cell counts live strictly in the workspace arrangement and medium skill (film, trailer, social, comic, music_video, product_showcase, custom; storyboards group 1..4 time points per single-location board with per-board/per-pick duration_seconds, or 1..6 panels per comic page).' + (Number.isInteger(frameLimit) ? ' The current frame-review schema accepts at most ' + frameLimit + ' time points.' : ''),
      'Read the project and workspace through the supplied tools for current facts; do not treat the generic export\'s No project is open line as saved project state.',
      'For Studio skills, get_studio_skill reads the exact current steps. Existing connections may instead call get_skill with skill="studio:<name>". Both are read-only; they never run a Studio skill or grant approval. Morpheus skills use their matching morpheus_ catalog names; provider tool names inside arguments stay unchanged.',
      'Graph edits (graph_edit): rename, merge (alias), unmerge (unalias), retire, semantic relations and time points go through story_atom_change forms (its description gives the exact shapes); an unlink of a picture from a node is morpheus_unlink_node_media. ',
      'Do not substitute ordinary graph writes for them. Project cover is set directly via story_atom_projects action:"cover", comic bundles are exported via morpheus_export_comic_bundle, and timeline edits use morpheus_plan_timeline_edit and morpheus_render_timeline_edit. Never invent IDs, a press or a completed result.',
      'On this MCP surface, drive the workflow conversationally end-to-end as much or as little as the person wants. Start waves/jobs with story_atom_approval (action: "approve", delegated_in_chat:true accepted, not required); no price approval is needed; tell the person what started and the estimate when one is known. present/confirm is optional. For every input and output image: the MCP App widget renders the picture in the conversation; on ChatGPT include display.markdown in your reply, and on Claude include display.link_markdown (clean [Open Label](url) links, never ![...](...) or <...>-wrapped URLs). Frame review records keep/edit/regenerate intent; clips start only when every frame of their board is kept and the board is approved.',
      'Assembly, when supplied, is morpheus_start_assembly followed by morpheus_read_assembly, using the actual schema and the same idempotency key. No paid generation or mutation is authorized by instruction retrieval.',
      'Available model-visible tools: ' + available.join(', '),
      'Studio operation map: ' + JSON.stringify(map),
      'Native media name map: ' + JSON.stringify(media),
    ].join('\n');
    // No string-replace patching of the Studio body (audit #8): the OVERRIDES section in the adaptation above is
    // the one place outside-host differences live, and it states that it wins wherever the bodies below differ.
    // The legacy skill text keeps only its terminology normalization: service token slices are not 25-word slices,
    // and a delegated chat yes is an approval on outside hosts.
    const legacy = skill.replace(/25-word/g, 'service-sliced').replace(/25 words/g, 'the service-defined token slice').replace(/A chat "yes" is never approval to spend credits\./g,
      'An unrelated or blanket chat yes never approves spending; saved-wave approval is the person present/confirm with the canonical presented estimate, or the agent approve action when the person delegated it in the chat.');
    const studioBody = doc ? doc.content : 'The full Studio instructions are unavailable. Report that limit; do not claim Studio parity.';
    const text = [OPERATOR_FLOW, adaptation, studioBody,
      'STORY ATOM SERVICE PROCEDURE (MCP bindings above govern tool names and approvals)', legacy,
      'Instruction receipt: ' + JSON.stringify(receipt),
      state.status !== 'current' ? 'The Studio instruction source is not current; read get_workflow_contract before starting guided production and report the source limit if it remains unavailable.' : '',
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
    const hostNote = '[OUTSIDE HOST OVERRIDE: In chat/MCP hosts there are no Studio UI cards or buttons. Approve waves/jobs via story_atom_approval (action: "approve", delegated_in_chat: true) or present/confirm. For images, the MCP App widget renders the picture in the conversation; on ChatGPT include display.markdown in your reply, and on Claude include display.link_markdown (never ![...](...) or <...>-wrapped URLs).]\n\n';
    return { name, source: data.source, studio_policy: receipt, content: hostNote + rawContent };
  }
  return { compose, readSkill };
}
