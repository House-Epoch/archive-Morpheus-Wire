// SERVED MCP TOOLS (08 §4 Story Atom surface: start/submit/next, find/node/window/source/add_source, change, skill;
// plus the project navigator, workspaces, flag bucket, rebase form and run status). Every tool runs as the signed-in
// user (the shared token or API key) and every project-scoped call checks that the project is theirs.
// All state is in the store (Supabase sa_* in production, memory in tests): nothing here touches the filesystem store.
import { readFileSync, appendFileSync } from 'node:fs';
import { OPENAI_FILE_SCHEMA, getUploadedDocument, extractDocument, validateUploadedFile } from '../upload.mjs';
import { createProject, deleteProject, projectDeletionPhase, ownedProject, listProjects, getProject, publicProjectId, publicizeProjectReferences, markStoryConfirmed, storyConfirmed } from './projects.mjs';
import { startIngest, readRun, listRuns, isLive, interruptRun } from './runs.mjs';
import { graphReadback, graphSaveRecovery, persistenceError } from './graph_readback.mjs';
import { startPregraphRecoveryRun } from './pregraph_runs.mjs';
import { stagePregraphIngest, promoteStagingProject, stagingStatus, trustOf } from './pregraph_staging.mjs';
import { startHybridRun, startHybridAddSource } from './hybrid/build.mjs';
import { setCover, COVER_FIX } from './cover.mjs';
import { AUDIT_LENSES } from './audit.mjs';
import { writeNote, startInboxItem, startInvestigation } from '../../skills/sa-graphnote/run/graphnote.mjs';
import { startHybridEnrichment } from './hybrid/enrich.mjs';
import { GRAPH_NOTE_WRITE_INPUT, GRAPH_NOTE_INBOX_INPUT, GRAPH_NOTE_INVESTIGATE_INPUT } from '../../skills/sa-graphnote/run/schema.mjs';
import { placementAnchor, reserveSourceUpload, getReservedSource } from './sources.mjs';
import { withContinuation, withRejectedChange } from './continuation.mjs';
import { issueJob, submitJob, changeGraph, currentJob } from './pass.mjs';
import { GRAPH_OPS, runGraphOp } from './graph-ops.mjs';
import { find, readNode, readWindow, readGraph, readStoryMap, readScenes, readStateAt, readReadiness, readSource, overview } from './reads.mjs';
import { compileStoryMap } from './story-map.mjs';
import { submitFlagForm, FLAG_FORM, groupedFlags } from './flags.mjs';
import { readFrameManifests } from './frame-manifest.mjs';
import { auditGraph } from './audit.mjs';
import { createWorkspace, selectWorkspace, reorderTimePoints, setWorkspaceArrangement, setWorkspaceStyle, setWorkspaceAspect, setWorkspaceOverrides, deleteWorkspace, listWorkspaces, getWorkspace,
  workspaceFormRead, submitWorkspaceForm, withWorkspaceReadback, WORKSPACE_OUTPUTS, ASPECT_RATIOS, PICK_SHAPE } from './workspaces.mjs';
import { styleReference } from './media-inputs.mjs';
import {conversationApproval} from './approval-confirmation.mjs';
import { previewApprove, previewFrameReview, previewRebase, press } from './widgets.mjs';
import { statesAction } from './states.mjs';
import { MAX_BOARD_FRAMES } from './media.mjs';
import { completeAnnotations } from './annotations.mjs';

const read = rel => readFileSync(new URL(rel, import.meta.url), 'utf8').trim().replace(/^(?:<!--.*?-->[ \t]*\r?\n)+/, '');   // leading <!-- --> audit notes are not part of the text
export const SKILL = () => read('../../skill/SKILL.md');
export const REINFORCEMENT = read('../../skill/prompts/reinforcement.md');
// WP3 (spec 2026-11-09): the connect payload (MCP initialize instructions) is this short text, at most 1.5 KB; the full skill is served
// on demand by story_atom_skill. The per-result reminder is gone: REINFORCEMENT is no longer appended to tool results.
export const CONNECT = read('../../skill/CONNECT.md');
const ADD_SOURCE_PROMPT = read('../../skill/ADD-SOURCE.md');
// The one confirm rule (D3, D5): the confirm_story description and the skill say the same words.
export const CONFIRM_RULE = 'The person confirms the story in words; when the person has handed the run to you, you confirm it and tell them you did.';
const fail = code => { throw new Error(code); };

const obj = (properties, required = []) => ({ type: 'object', properties, required, additionalProperties: false });
const s = description => ({ type: 'string', description });
const project = s('Opaque Story Atom project id. Legacy name-derived project IDs remain valid aliases.');
const formsSchema = { type: 'object', description: 'Filled forms: {<form kind>: [entries]}. Only kinds listed in the job forms.', additionalProperties: { type: 'array', items: { type: 'object' } } };
const sourceProps = {
  file: { $ref: '#/$defs/OpenAIFile' },
  source_path: s('Reachable HTTPS download URL, or a path on the service filesystem only when that deployment allows it. A ChatGPT/host workspace path is not accessible to this cloud service.'),
  text: s('Complete plain source text. If no supported host upload interface or uploaded-file object is available, extract the full document before submitting text. Preserve wording, order and paragraphs; never summarize or truncate.'),
};
const READ = { readOnlyHint: true, destructiveHint: false }, WRITE = { readOnlyHint: false, destructiveHint: false };


// Success results for the four graph-loop tools. Tool errors use isError instead.
export const CONTINUATION_OUTPUT_SCHEMA = {
  type: 'object',
  properties: {
    loop_status: { type: 'string', enum: ['SATISFIED', 'NOT SATISFIED'] },
    continuation: { type: 'string' },
    completion_scope: { type: 'string', enum: ['graph_workflow'] },
    done: { type: 'boolean' }, graph_done: { type: 'boolean' }, blocked: { type: 'boolean' },
    next_action: {
      type: 'object', properties: {
        kind: { type: 'string', enum: ['submit_forms', 'poll', 'continue', 'recover_source', 'provide_source', 'paused', 'inspect_state', 'complete'] },
        tool: { type: ['string', 'null'] }, arguments: { type: 'object' },
        requires: { type: 'array', items: { type: 'string' } },
        after_ms: { type: 'number', minimum: 0 },
        read_before_write: {
          type: 'array', maxItems: 12, description: 'Refresh these exact rejected conflict nodes before repairing; inspect returned versions and facts rather than incrementing stale versions.',
          items: { type: 'object', properties: {
            tool: { type: 'string', enum: ['story_atom_node'] },
            arguments: { type: 'object', properties: { project_id: project, node: { type: 'string' } }, required: ['project_id', 'node'], additionalProperties: false },
          }, required: ['tool', 'arguments'], additionalProperties: false },
        },
        read_before_write_more: { type: 'integer', minimum: 1, description: 'Additional unique conflict nodes beyond the bounded read list; their returned rejection IDs still require reads before repair.' },
        after: { type: 'object', properties: { tool: { type: 'string' }, arguments: { type: 'object' } }, required: ['tool', 'arguments'] },
      }, required: ['kind', 'tool', 'arguments'], additionalProperties: true,
    },
    resume: {
      type: 'object', properties: { project_id: project, run: { type: 'string' }, stage: { type: ['string', 'null'] }, job: { type: ['string', 'null'] } },
      required: ['stage', 'job'], additionalProperties: true,
    },
  },
  required: ['loop_status', 'continuation', 'completion_scope', 'done', 'graph_done', 'blocked', 'next_action', 'resume'],
  additionalProperties: true,
};

export const TOOLS = [
  { name: 'story_atom_start', outputSchema: CONTINUATION_OUTPUT_SCHEMA, annotations: WRITE, _meta: { 'openai/fileParams': ['file'] },
    description: 'Start a user-approved new source in the explicitly chosen project_id: for a source, the staging_project_id from story_atom_pregraph_stage (stage, ingest, build, review, promote). Do not create an empty project just to start; list the saved projects with story_atom_projects first. Use the host upload interface for file when it explicitly requests a local path; the service receives the resulting uploaded-file object. Otherwise supply that object, a reachable HTTPS source_path, or complete extracted text. The service cannot read an untransformed host path. Ingest only: converts the upload to plain text and cuts it into sequential time points (~25 tokens each, with no fixed duration lock) in the background. Returns {project_id, run}; poll story_atom_run {run} until the ingest is done, then call story_atom_pregraph_start {project_id} to build the graph.',
    inputSchema: { type: 'object', $defs: { OpenAIFile: OPENAI_FILE_SCHEMA }, properties: { ...sourceProps, name: s('Project name.'), project_id: project },
      anyOf: [{ required: ['file'] }, { required: ['source_path'] }, { required: ['text'] }] } },
  { name: 'story_atom_next', outputSchema: CONTINUATION_OUTPUT_SCHEMA, annotations: READ, description: 'The current job for a project: the prompt, the verbatim source and the forms to fill. While the source is still being cut, it returns the run status; poll again. {done:true} = graph SATISFIED.',
    inputSchema: obj({ project_id: project }, ['project_id']) },
  { name: 'story_atom_submit', outputSchema: CONTINUATION_OUTPUT_SCHEMA, annotations: WRITE, description: 'Submit the filled forms for the current job: {project_id, job, forms: {<form kind>: [entries]}}. Code builds every id. Returns what was written (notes_added lists what was kept as text in notes) and the next job. Nothing is refused: the forms guide. Keep looping until done.',
    inputSchema: obj({ project_id: project, job: s('The job id from story_atom_next.'), forms: formsSchema,
      all_windows: { type: 'boolean', description: 'Extract only: these forms answer EVERY pending extract time point. One bulk write; the pass moves on to cleanup.' },
      batch_time_points: { type: 'array', items: { type: 'string' }, description: 'Extract only: the time point ids these forms answer (any set, any order). Written now as one batch; the pass moves on once every time point is in. A replayed batch writes nothing.' } }, ['project_id', 'job', 'forms']) },
  { name: 'story_atom_change', annotations: WRITE, description: 'Living stage & Direct Graph Authoring (Lane A): write or edit the graph directly through forms outside the job loop (any LEVEL kind, time_point, state, flag). You can author a graph from scratch on an empty project or grow an existing one without running story_atom_start. To change a known node give node; the change is applied to its current version, and anything that does not fit a field is kept as text in notes. Notes are appended by default; to replace a known node\'s notes text give node, replace_notes: true and notes (the full new text; "" removes the notes). Earlier versions stay readable. GRAPH EDITS (same forms the web Studio uses; ids come from story_atom_find / story_atom_node, never invented): RENAME {forms:{<kind>:[{node:"character_ren",name:"Ren Okada"}]}}. MERGE two characters into one person: op alias {node:"character_ren",target:"character_ren_okada"} stores a same_as relation (basis agent), visible in reads; UNMERGE: op unalias {node}. PERSONA (a disguise, costume or alter ego the audience sees as someone else; both nodes stay): op persona {node:<persona>,target:<performer>,physical:"same_body"|"transformed",revealed_at:<time point or null>}; op unpersona {node} removes it. RETIRE an erroneous node nothing references: {forms:{node_retire:[{node,expected_version,reason,time_points:["time_point_0001"]}]}}; a refusal lists the blockers. SEMANTIC RELATION (done_by, spoken_by, held_by, involves, positioned_at, same_as, persona_of): {forms:{semantic_relation:[{node,relation:"held_by",target,time_points:[...]}]}} (operation:"remove" takes one away). TIME POINT (create, insert, reorder, update, or delete sequential beats): {forms:{time_point:[{time_point:"time_point_0001",text,after_time_point,order,operation,location,cast,props,action,dialogue}]}}. Read the answer: rejected lists what was refused and why.',
    inputSchema: obj({
      project_id: project,
      forms: formsSchema,
      op: { type: 'string', enum: GRAPH_OPS, description: 'Optional high-level graph operation (rename, fold, nest, link, unlink, retire, move, place, alias, unalias, persona, unpersona).' },
      physical: { type: 'string', enum: ['same_body', 'transformed'], description: 'For persona: same_body (costume or disguise, same face) or transformed (a different face and body on screen).' },
      revealed_at: { type: ['string', 'null'], description: 'For persona: the time point where the audience learns who is behind the persona; null when never.' },
      node: s('Node id or name (for op).'),
      target: s('Target node id or name (for fold, nest, link, unlink, place, alias, unalias).'),
      name: s('New name (for rename).'),
      relation: s('Semantic relation name (for link/unlink).'),
      time_point: s('Time point id (for move/place/link/unlink).'),
      time_points: { type: 'array', items: { type: 'string' }, description: 'Time point ids (for link/unlink/retire).' },
      reason: s('Reason (for retire).'),
      confirm: { type: 'boolean', description: 'For fold/merge: true to apply immediately.' },
      keep: { type: ['string', 'integer'], description: 'For fold/merge: which side keeps canonical name (node/target or 1/2).' },
      pins: { type: 'object', description: 'For fold/merge: pinned field choices.' },
    }, ['project_id']) },
  { name: 'story_atom_find', annotations: READ, description: 'Tier 2 Entity Search: whole-word ranked search over id / name / folded aliases / description / notes; filter by kind, level (1-6), co-occurring with_nodes, or a time point range (from/to). Returns matching canonical nodes with summary cards and scenes, plus up to 8 verbatim source slices (pass with_source: true for up to 24).',
    inputSchema: obj({ project_id: project, query: s('Words to look for.'), kind: s('A LEVEL DAG kind or state.'), level: { type: 'integer', minimum: 1, maximum: 6 }, from: s('First time point id.'), to: s('Last time point id.'), with_nodes: { type: 'array', items: { type: 'string' }, description: 'Optional list of node ids that must co-occur on the same time points.' }, with_source: { type: 'boolean', description: 'Include up to 24 source slices instead of the default 8.' } }, ['project_id']) },
  { name: 'story_atom_node', annotations: READ, description: 'Tier 4 Entity Deep Dive: one node within about 3K tokens: fields, appearance, wardrobe, states, folded aliases, scenes, born_from parents, time points as ranges, children as counts per kind, inbound relation counts + 5 most recent, current media links and verbatim source slices (paged). Pass full: true for every time point id, child id and field; include_inbound: true for every inbound relation.',
    inputSchema: obj({ project_id: project, node: s('Node id.'), full: { type: 'boolean', description: 'Every list in full (no 3K budget).' }, include_inbound: { type: 'boolean', description: 'Include the full inbound_relations.items list instead of only counts per relation and the 5 most recent (implies full).' } }, ['project_id', 'node']) },
  { name: 'story_atom_window', annotations: READ, description: 'Tier 3 Narrative Beat Window: read a focused span of time points (from..to, up to 96 time points; recommended 4 to 12) with verbatim source text, 1-line card summaries, unified dialogue, actions, cast, props, and location. Pass snap: true to expand outward so split sentences and multi-TP dialogue stay whole.',
    inputSchema: obj({ project_id: project, from: s('First time point id.'), to: s('Last time point id.'), snap: { type: 'boolean', description: 'Expand window outward so split sentences and multi-TP dialogue blocks stay whole.' } }, ['project_id', 'from', 'to']) },
  { name: 'story_atom_graph', annotations: READ, description: 'Active graph read, sized for an LLM. mode "brief" (about 2K tokens): logline, cast with personas, place tree, scene list. mode "cards" (about 8K tokens): node cards without per-time-point rows, scenes, rosters, story_compass. Lists are paged: page.<list>.next_cursor, pass cursor {<list>: n}. Omit mode for the full raw graph dump (large; prefer brief, cards, scenes or window).',
    inputSchema: obj({ project_id: project, mode: { type: 'string', enum: ['full', 'brief', 'cards'], description: 'brief (2K), cards (8K), or full (raw dump).' }, include_cards: { type: 'boolean', description: 'For mode "cards": also include time_point_cards (no budget).' }, cursor: { type: 'object', description: 'Per-list offsets from page.<list>.next_cursor, e.g. {"node_cards": 120}.' } }, ['project_id']) },
  { name: 'story_atom_graph_readback', annotations: READ, description: 'Owner-scoped read-after-write status from the canonical backing tables. Reports saved, empty or persistence_pending with node, edge, time-point and source counts; when a save keeps failing, persistence_error says why and its next_action names the move.',
    inputSchema: obj({ project_id: project }, ['project_id']) },
  { name: 'story_atom_graph_save_recover', annotations: WRITE, description: 'Retry saving an owned project now: applies its durable unapplied graph commits to the canonical tables (or wakes a sleeping retry), then returns the read-after-write status with graph_status and next_action. Changes no graph meaning and calls no provider. Use when readback or a run says persistence_pending.',
    inputSchema: obj({ project_id: project }, ['project_id']) },
  { name: 'story_atom_source', annotations: READ, description: 'The verbatim source slices for the given time point ids.',
    inputSchema: obj({ project_id: project, time_points: { type: 'array', items: { type: 'string' } } }, ['project_id', 'time_points']) },
  { name: 'story_atom_add_source', outputSchema: CONTINUATION_OUTPUT_SCHEMA, annotations: WRITE, _meta: { 'openai/fileParams': ['file'] }, description: ADD_SOURCE_PROMPT,
    inputSchema: { type: 'object', $defs: { OpenAIFile: OPENAI_FILE_SCHEMA }, properties: { project_id: project, ...sourceProps, after_time_point: s('Optional time point id (time_point_0140) to insert the new source after. Its time points land strictly between that one and the next existing time point; existing time points are not changed. Omit to append at the end of the story.') }, required: ['project_id'] } },
  { name: 'story_atom_audit', annotations: READ, description: 'Graph grooming (skills/sa-groom): candidates only, never edits. lens identity | presence | place | wardrobe | state | continuity (omit for all). Each candidate names the nodes, quotes source slices, gives the reason and a suggested story_atom_change op; confirm with the person, then apply. lens beat (asked for by name, with from/to) lays each time point\'s verbatim text beside what the graph stored for it (place, cast, props with their kinds, worn wardrobe, action and who does it), for you to compare line by line; it judges nothing.',
    inputSchema: obj({ project_id: project, lens: { type: 'string', enum: [...AUDIT_LENSES] }, limit: { type: 'integer', minimum: 1, maximum: 200 },
      from: s('For lens beat: first time point id.'), to: s('For lens beat: last time point id.') }, ['project_id']) },
  { name: 'story_atom_skill', annotations: READ, description: 'The full Story Atom skill: the loop, the forms and the naming rules.', inputSchema: obj({}) },
  { name: 'story_atom_run', title: 'Check status / poll progress of a background run (job)', annotations: READ, description: 'Check status / poll progress of a background run (a job): ingest, graph build (pregraph), enrichment, add-source or graph-note runs. Give the run id returned by the tool that started it; call again every few seconds until done is true. Returns job / jobs progress, done, result or an error code (check run status here, not in the graph). Ingest runs cover ingestion only; pregraph runs include graph_status from Story Atom readback, and persistence_error (the reason, in words) when a built graph stays persistence_pending because its save keeps failing. A graph build reports its wave in steps (roster, time_graph, grouped, culture_bind, enrich, l5, l6, staging, compile, write) and how many calls failed; a failed call is retried by the next start, an answered call is never paid twice.',
    inputSchema: obj({ run: s('Run id.') }, ['run']) },
  { name: 'story_atom_pregraph_start', annotations: WRITE,
    description: 'Start Story Atom’s graph build for an owned project. One call runs the whole build in the background: cast and place roster, Time Graph and grouped calls, culture and bind, enrichment, story levels, staging, compile and write into the project graph. Returns a durable run id. Poll story_atom_run {run}; steps shows the current wave and graph_status is confirmed from Story Atom’s canonical readback. Calling it again after a failure retries only the failed calls and reuses every answered one. Do not flag or manually fix raw nodes while it runs.',
    inputSchema: obj({ project_id: project }, ['project_id']) },
  { name: 'story_atom_pregraph_stage', annotations: WRITE,
    description: 'TRUST GATE (principle 5): begin an UNTRUSTED staging ingest for material taken from existing sources. Creates the canonical project empty (or uses canonical_project_id) plus a linked staging project flagged staging_of it. Ingest and build into the STAGING project id (story_atom_start {project_id: staging_project_id}, then story_atom_pregraph_start {project_id: staging_project_id}): the staging graph is not part of the canonical graph in any read. Review the staging graph (story_atom_audit, lens beat compares each time point with its text) and correct it with story_atom_change on the staging id, then story_atom_pregraph_promote is the only way it becomes story truth.',
    inputSchema: obj({ name: s('Name for a new canonical project.'), canonical_project_id: project }, []) },
  { name: 'story_atom_pregraph_staging_status', annotations: READ,
    description: 'TRUST GATE readback: a project\u2019s trust state (canonical, or staging with its canonical target and promoted stamp) plus graph counts on both sides, so staging content is provably absent from canonical before promotion and present after.',
    inputSchema: obj({ project_id: project }, ['project_id']) },
  { name: 'story_atom_pregraph_promote', annotations: WRITE,
    description: 'TRUST GATE: promote a reviewed staging graph into its canonical project. Without nodes: one deterministic whole-graph copy (sources, time points, nodes, edges, node versions and flags) into an empty canonical, stamping the staging project promoted. With nodes: a partial promote of just those nodes - their born_from ancestors, connecting edges, versions, time points and sources come along - into a canonical that may already hold content; identical rows are skipped, a changed row under a held id refuses (PROMOTE_NODE_EXISTS), and the staging project stays unpromoted for the rest. Review first (story_atom_audit); in build-with-me mode the person approves this call, in just-make-it mode the agent promotes after its own review. Returns the copied counts and the canonical graph counts.',
    inputSchema: obj({ project_id: project, nodes: { type: 'array', items: { type: 'string' }, minItems: 1, maxItems: 200, description: 'Partial promote: only these staging node ids (plus their closure). Omit for the whole graph.' } }, ['project_id']) },
  { name: 'story_atom_pregraph_recover', annotations: WRITE,
    description: 'Recover a graph_missing run in the same owned project using only succeeded durable provider-task results. Optional source_text imports the exact owner-held Studio source when Story Atom has no source rows. It never calls a provider and refuses if receipts or empty-graph preconditions are missing. Poll story_atom_run {run}.',
    inputSchema: obj({ project_id: project, source_run_id: s('The existing Studio graph_missing run id being recovered.'), source_text: s('Exact source text already stored for this same owner and project; used only when canonical Story Atom source rows are missing.'), source_name: s('Original source filename, when available.') }, ['project_id', 'source_run_id']) },
  { name: 'story_atom_pregraph_retry', annotations: WRITE,
    description: 'Retry the failed model tasks of an owned project graph build in one run. With no task_key every failed or stranded task gets a new attempt generation; with task_key only that one does. Completed model tasks are reused from the durable ledger. Poll story_atom_run {run}.',
    inputSchema: obj({ project_id: project, task_key: s('Optional: one exact 64-character task key from provider_task_failures. Leave it out to retry them all.') }, ['project_id']) },
  { name: 'story_atom_addsource_build', annotations: WRITE, _meta: { 'openai/fileParams': ['file'] },
    description: 'sa-addsource: add a source after the time point the person confirmed and build the graph as one background run: the whole story is rebuilt by the one graph engine, and unchanged calls are read from receipts. Poll story_atom_run {run}; result.added_time_points lists the new time points.',
    inputSchema: { type: 'object', $defs: { OpenAIFile: OPENAI_FILE_SCHEMA }, properties: { project_id: project, ...sourceProps,
      after_time_point: s('Time point id the person confirmed; the new time points land right after it. Omit to append at the end.'),
      context: s('Optional context block for the scoped build: who and where, from the placement the person confirmed.') }, required: ['project_id'] } },
  { name: 'story_atom_enrich_start', annotations: WRITE,
    description: 'sa-enrich: rerun only the enrichment waves of the graph build for an owned project (per-entity, prop and building detail, story levels, staging, compile and write), as one background run, each value tagged provenance evidence or inferred. The first build already enriches; use this to refresh it. One live run per project: a call while it runs returns the same run (already_running); once done it returns the finished run (done) until force: true starts a new one. Poll story_atom_run {run}; the result reports the waves run and any failed calls (the next start retries them).',
    inputSchema: obj({ project_id: project, force: { type: 'boolean', description: 'Run again after a finished run.' } }, ['project_id']) },
  { name: 'story_atom_graph_note_write', annotations: WRITE, inputSchema: GRAPH_NOTE_WRITE_INPUT,
    description: 'Graph note, path (a) DIRECT WRITE, for a small, simple note you can already express: give the note (the person’s words) and, when you can, the change as Story Atom forms (story_atom_change shape). The forms are written exactly as given and the note is kept as a notes line on every node in about. You choose this path; for anything moderate, larger or complex use story_atom_graph_note_inbox.' },
  { name: 'story_atom_graph_note_inbox', annotations: WRITE, inputSchema: GRAPH_NOTE_INBOX_INPUT,
    description: 'Graph note, path (b) INBOX HANDOFF, for a moderate, larger or complex request: the item goes to the inbox, Postman splits it per level and each level specialist writes its part. Returns inbox_id / run at once; poll story_atom_run {run} for the receipt (deliveries, what each level wrote, changed). You choose this path; small simple notes can use story_atom_graph_note_write.' },
  { name: 'story_atom_graph_note_investigate', annotations: WRITE, inputSchema: GRAPH_NOTE_INVESTIGATE_INPUT,
    description: 'Graph note investigator, launched by the watcher for one flagged node: one LLM call reads the scene around the node and decides attach or open. An attach becomes a correction in the inbox (never a direct write). Returns a run; poll story_atom_run {run} for the verdict.' },
  { name: 'story_atom_projects', annotations: WRITE, description: 'PROJECTS & TIER 1 MACRO STRUCTURE: list projects, create, open (overview with scenes, cast_roster, location_roster, and start_here), story_map (about 8K tokens, paged like story_atom_graph cards: scenes, rosters, board ids, spoiler line; include_details for the full board_candidates of 1 to 6 frames with shot_packet, time_point_cards and indexes), scenes (scene list or single scene), state_at (point-in-time character look, wardrobe, active states, co-present cast, and dialogue in a scene or time_point; identity_at gives identity, performer, wardrobe and states), frame_manifest (per time point: who is visible and who plays them, wardrobe, states, screen position, props seen, present but not seen, place, camera; edit it with story_atom_change time_point {time_point, frame_manifest}), readiness (pre-generation readiness check), or reserve_source_upload (get a signed upload_url/upload_token to PUT/POST a local script file). ' +
      'confirm_story: records that the story is confirmed, only after the graph is built (GRAPH_NOT_MATURE otherwise). Make-references waits for it. ' + CONFIRM_RULE + ' ' +
      'cover: cover {media_id}, a picture already linked to this project. ' + COVER_FIX + ' Returns cover_media_id. delete_preview checks readiness; delete permanently erases story data after exact confirm_project_id; chats and media are removed separately, in the Studio.',
    inputSchema: obj({ action: { type: 'string', enum: ['list', 'create', 'open', 'story_map', 'scenes', 'state_at', 'frame_manifest', 'readiness', 'reserve_source_upload', 'confirm_story', 'cover', 'delete', 'delete_preview', 'delete_begin', 'delete_commit', 'delete_abort'] }, name: s('Name for create or file_name for reserve_source_upload.'), project_id: project,
      scene_id: s('For scenes or state_at: scene id (e.g. scene_01).'),
      node: s('For state_at: character node id or name.'),
      time_point: s('For state_at or frame_manifest: time point id.'),
      from: s('For frame_manifest: first time point of a span (at most 12).'), to: s('For frame_manifest: last time point of the span.'),
      include_cards: { type: 'boolean', description: 'For scenes or story_map: include time_point_cards.' },
      include_details: { type: 'boolean', description: 'For scenes or story_map: include full arrays (full time_points/props on scenes, or full board_candidates/time_points/indexes on story_map).' },
      cursor: { type: 'object', description: 'For story_map: per-list offsets from page.<list>.next_cursor, e.g. {"scenes": 40}.' },
      confirm_project_id: s('For permanent story deletion: exact storage project id. Use Studio project deletion to erase chats and media first.'),
      cover: { type: 'object', description: 'For cover: the picked image, a media id already linked to this project.', properties: { media_id: s('Media id (media_<32 hex>) of a picture linked to this project.') }, required: ['media_id'] } }, ['action']) },
  { name: 'story_atom_workspace', annotations: WRITE,
    description: 'Workspaces: list / read / form (the settings form + scenes and board_candidates, about 8K tokens, paged with cursor) / submit_form {entries: [{workspace?, name, output, time_points?, media_style?, aspect_ratio?, arrangement?}]} (applies workspace settings: an entry without workspace creates one, with workspace changes that one; rejections come back in rejected and as flags) / create {name, output, time_points?, media_style?, aspect_ratio?, arrangement?} / select / reorder {time_points, arrangement?} / arrangement {arrangement} / style {media_style?} / aspect {aspect_ratio} / delete. ' + PICK_SHAPE + '. The STYLE REFERENCE picture is not a workspace field: link it with morpheus_link_node_media {node: <workspace id>, media_id, role: "style_ref"} (filed on this workspace\'s media style node); read shows which one this workspace uses. Set the style reference before cast images. A workspace scopes generate, cost and stale; deleting it removes nothing from core. ASPECT RATIO: before creating a workspace or on an aspect request, ASK the person which shape the output is in conversation (wide 16:9 film, tall 9:16 social, square 1:1, 4:5, 2:3, 3:2, 21:9, 4:3, 3:4), then set it with create or aspect. Never guess it. Time points show it until they hold media. Empty = 16:9.',
    inputSchema: obj({ project_id: project, action: { type: 'string', enum: ['list', 'read', 'form', 'submit_form', 'create', 'select', 'reorder', 'arrangement', 'override', 'style', 'aspect', 'delete'] }, workspace_id: s('Workspace id.'),
      name: s('Workspace name.'), output: { type: 'string', enum: WORKSPACE_OUTPUTS }, time_points: { type: 'array', items: { type: 'string' } }, media_style: s('media_style node id.'),
      query: s('Optional verbatim quote or moment description to match a board window when scoping a workspace with reorder or arrangement.'),
      arrangement: { type: 'object', description: 'Optional cut arrangement scoping picks and board splits on this workspace: ' + PICK_SHAPE + '.' },
      overrides: { type: 'object', description: 'For override/create: per-workspace overrides ({nodes: {[id]: {...}}, time_points: {[id]: {...}}}) layered over the core graph for this workspace only.' },
      entries: { type: 'array', items: { type: 'object' }, description: 'For submit_form: workspace form entries (fields of the form action).' },
      cursor: { type: 'object', description: 'For form: per-list offsets from page.<list>.next_cursor, e.g. {"board_candidates": 60}.' },
      aspect_ratio: { type: 'string', enum: ASPECT_RATIOS, description: 'The shape the person chose in conversation. Returned on read/create/aspect as aspect_ratio (null = 16:9).' } }, ['project_id', 'action']) },
  { name: 'story_atom_states', annotations: WRITE,
    description: 'CONFIRM STATES: the gate before any state picture is generated. list: each cast\'s suggested, confirmed and dropped states. ' +
      'suggest (after the pre-graph is complete): the possible states, each with a summary, confidence and whether it is stated or inferred. Read them out in plain words ("I\'m noticing these changes, I recommend these states"). ' +
      'accept takes suggestion indexes (1-based, as listed) or keys and makes each a confirmed state; decline makes each a dropped state (history, never generated). ' +
      'confirm / drop take state ids (drop keeps the state as history, never generated). add creates a state from the person\'s own words; swap replaces one state\'s differences. ' +
      'explore takes one state id or one suggestion (index or key) and returns a draft look description built from the evidence and the identity fields, to talk through and refine. ' +
      'It makes no image and no model call; it stores nothing except an optional explore_note. ' +
      'Never generate or confirm a state the person did not choose. Never read ids or keys aloud: say the cast member\'s name and the change.',
    inputSchema: obj({ project_id: project,
      action: { type: 'string', enum: ['list', 'suggest', 'accept', 'decline', 'confirm', 'drop', 'add', 'swap', 'explore'] },
      explore_note: s('For explore: the person\'s note on the look, kept in the node\'s explore_notes (optional, nothing else is stored).'),
      suggestions: { type: 'array', items: { type: ['integer', 'string'] }, description: 'For accept and decline: suggestion indexes (1-based) or keys, from suggest.' },
      decide: { type: 'boolean', description: 'For suggest, accept and decline: run DECIDE (one model call per cast with triggers, cached). Default true.' },
      states: { type: 'array', items: { type: 'string' }, description: 'State ids to confirm or drop.' },
      state: s('State id, for swap.'),
      of_node: s('Cast member, location, prop or wardrobe id, for add.'),
      differences: s('What differs from the base, in plain words (wet hair, broken arm). For add and swap.'),
      time_points: { type: 'array', items: { type: 'string' }, description: 'Time point ids where the state shows. Required for add.' } }, ['project_id', 'action']) },
  { name: 'story_atom_flags', annotations: WRITE, description: 'The flag bucket: open flags grouped by kind (count per kind, one page of items each; kind + cursor pages one kind). Empty optional fields and pending born_from are readiness counts, not flags. With entries, the FLAG FORM: raise {kind, node?, message} or answer {flag, status: resolved|dismissed}.',
    inputSchema: obj({ project_id: project, entries: { type: 'array', items: { type: 'object' } }, kind: s('Only this flag kind (pages it with cursor).'), cursor: { type: 'integer', minimum: 0, description: 'Offset inside the kind, from next_cursor.' }, page_size: { type: 'integer', minimum: 1, maximum: 100, description: 'Items per kind (default 20).' } }, ['project_id']) },
  { name: 'story_atom_rebase', annotations: WRITE, description: 'REBASE FORM preview for a workspace: the changed nodes and what they touch. With rebase [{node, choice: rebase|edit_only|keep_old}] it only RECORDS the suggested answers for the form. Nothing is rebuilt by this call; a rebuild is a wave started with story_atom_approval approve.',
    inputSchema: obj({ project_id: project, workspace_id: s('Workspace id.'), rebase: { type: 'array', items: obj({ node: s('Changed node id.'), choice: { type: 'string', enum: ['rebase', 'edit_only', 'keep_old'] } }, ['node', 'choice']) } }, ['project_id', 'workspace_id']) },
  {name:'story_atom_approval',annotations:WRITE,
    description:'START A WAVE (owner decision 2026-11-09: no price approval is needed). Call action "approve" with the frozen wave_id (references, cover, storyboards, output/clip, rebuild, or a generate_all handle) or a prepared job_id: one call starts it and returns its items, the cost estimate when one is known (information only) and the result. delegated_in_chat optional. Optional: present a wave to the person (action "present"), record their answer (action "confirm"), check status (action "status"); nothing waits on these. A wave that is not waiting is reported, not refused. After uncertain delivery use status with the same presentation_id; when status returns retry_allowed:true after a definitive unused-grant rejection, retry_delivery forwards that unchanged decision again. A prepared single job (the Studio Make this change cast edit on route cast_edit, or one image on route studio_image) starts with action "approve" and job_id instead of wave_id; the answer gives job_id, route, status and credits.',
    inputSchema:obj({action:{type:'string',enum:['present','confirm','status','retry_delivery','approve']},project_id:project,workspace_id:s('Owned workspace id.'),wave_id:s('Existing frozen wave_<32 hex>.'),
      job_id:s('For approve only, instead of wave_id: a prepared single job_<32 hex> on route cast_edit or studio_image.'),
      manifest_hash:s('For approve with job_id: the prepared job manifest_hash (64 hex). Optional: read from the job when left out.'),
      expected_version:{type:'integer',minimum:1,description:'For approve with job_id: the prepared job version. Optional: read from the job when left out.'},
      presentation_id:s('Exact model-visible presentation_id returned by present; required for confirm/status/retry_delivery. Recovery reuses the saved decision and does not request or replace person evidence.'),
      channel:{type:'string',enum:['chat','voice']},person_quote:s('Exact current person response, never invented or paraphrased.'),
      in_reply_to_presented_estimate:{type:'boolean',description:'True only when this exact person response answers the estimate/question just presented in this conversation.'},
      delegated_in_chat:{type:'boolean',description:'Optional; approve works with or without it. Not stored.'},
      provider:{type:'string',enum:['higgsfield','runway','morpheus_wallet'],description:'For approve or confirm of a wave, only when the person names one; it overrides the account selection for every item.'},
      person_message_id:s('Optional genuine host message/transcript reference, if available.')},['action','project_id','workspace_id'])},
  { name: 'story_atom_approve', annotations: READ, description: 'APPROVE preview: a text summary of the wave (or job) Morpheus Wire froze with request_wave_approval. Starts nothing. Start it with story_atom_approval approve (no price approval is needed).',
    inputSchema: obj({ project_id: project, workspace_id: s('Workspace id.'), wave_id: s('wave_<32 hex> from request_wave_approval.'), job_id: s('job_<32 hex>, for a single job.'),
      manifest_hash: s('manifest_hash from request_wave_approval.'), expected_version: { type: 'integer', minimum: 1, description: 'The wave version from request_wave_approval.' },
      estimate_credits: { type: 'number', description: 'The route-table estimate to show.' } }, ['project_id', 'workspace_id', 'manifest_hash', 'expected_version']) },
  { name: 'story_atom_frame_review', annotations: WRITE, description: 'FRAME REVIEW preview: the frames of one board (1 to ' + MAX_BOARD_FRAMES + ' time points) and their decisions. With decisions it only RECORDS keep/edit/regenerate intent; a regenerate is its own job, started with story_atom_approval approve. REVIEW ASSIST: review each frame against the time-point verbatim text, sheets and states, style reference, continuity and final_prompt; tell the person per item what matches and what contradicts, propose keep or redo with a note; advisory, the person decides, never auto-keep.',
    inputSchema: obj({ project_id: project, workspace_id: s('Workspace id.'), time_points: { type: 'array', items: { type: 'string' }, maxItems: MAX_BOARD_FRAMES },
      decisions: { type: 'array', minItems: 1, maxItems: MAX_BOARD_FRAMES, items: obj({ time_point: s('Time point id.'), value: { type: 'string', enum: ['regenerate', 'edit', 'keep'] }, job_id: s('The prepared frame_regenerate job.') }, ['time_point', 'value']) } }, ['project_id', 'workspace_id']) },
  // PERSON-ONLY widget action (shared press contract): hidden from the model (MCP Apps visibility app, ChatGPT private),
  // callable by the widget only, and it needs the widget ticket the model never sees.
  { name: 'story_atom_press', annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    _meta: { ui: { visibility: ['app'] }, 'openai/visibility': 'private', 'openai/widgetAccessible': true },
    description: 'Widget only: the person pressed APPROVE, a frame regenerate / CONFIRM DECISIONS, or REBASE.',
    inputSchema: obj({ ticket: s('The widget ticket from the preview _meta.'), payload: { type: 'object', description: 'What the person pressed.' } }, ['ticket']) },
].map(completeAnnotations);
export const PERSON_ONLY = new Set(['story_atom_press']);

// The window loop (next/submit) belongs to the graph-build engine and the Studio. Outside hosts build the graph with
// story_atom_pregraph_start and never window the script themselves, so their tools/list omits these and their calls are refused.
export const STUDIO_HOST = 'morpheuswire-studio';
export const HOST_HIDDEN = new Set(['story_atom_next', 'story_atom_submit']);
export const hostTools = host => host === STUDIO_HOST ? TOOLS : TOOLS.filter(t => !HOST_HIDDEN.has(t.name));
// A host that is known and is not the Studio may not call a hidden tool; an unknown host (a lost session) passes.
export const hostRefuses = (host, name) => !!host && host !== STUDIO_HOST && HOST_HIDDEN.has(name);

// one source argument → the ingest input (file object, URL, local path when allowed, or text)
async function sourceInput(a, { textOnly, readFile }) {
  const given = [a.file, a.text, a.source_path].filter(v => v !== undefined);
  if (given.length > 1) fail('CHOOSE_ONE_SOURCE');
  if (a.file !== undefined) return { file: validateUploadedFile(a.file) };
  if (a.source_path !== undefined) {
    const src = String(a.source_path || '').trim();
    if (!src) fail('MISSING_SOURCE');
    const reserved = await getReservedSource(src);
    if (reserved) {
      if (reserved.text) return { text: reserved.text, file_name: reserved.file_name };
      if (reserved.bytes) return { bytes: reserved.bytes, file_name: reserved.file_name, mime_type: reserved.mime_type };
    }
    if (/^https?:\/\//i.test(src)) {
      let file_name = null;
      try { file_name = decodeURIComponent(new URL(src).pathname.split('/').filter(Boolean).at(-1) || '') || null; } catch { fail('INVALID_FILE_URL'); }
      return { file: { download_url: src, file_id: 'source_path', ...(file_name ? { file_name } : {}) } };
    }
    if (textOnly) fail('SOURCE_PATH_DISABLED');
    let bytes; try { bytes = readFile(src); } catch { fail('NO_SUCH_SOURCE'); }
    return { bytes, file_name: src.split(/[\\/]/).at(-1) || null };
  }
  if (typeof a.text !== 'string' || !a.text.trim()) fail('MISSING_SOURCE');
  return { text: a.text };
}

/**
 * Run one tool as `user`. ctx: {store, morpheus, pressSecret, deps: {getDocument, textOnly, readFile}}.
 */
async function callToolCore(ctx, user, name, a = {}) {
  const { store } = ctx;
  const deps = { getDocument: getUploadedDocument, textOnly: process.env.SA_TEXT_ONLY === 'true', readFile: readFileSync, ...(ctx.deps || {}) };
  if (!user) fail('UNAUTHORIZED');
  if (typeof a.project_id === 'string') {
    const allowDeleting = name === 'story_atom_projects' && ['delete','delete_preview','delete_begin','delete_commit','delete_abort'].includes(a.action);
    const project = await ownedProject(store, user, a.project_id, {allowDeleting});
    const confirmMatches = typeof a.confirm_project_id === 'string' && [a.project_id, project.id, project.identity_id, project.legacy_id].filter(Boolean).includes(a.confirm_project_id);
    a = { ...a, project_id: project.id, ...(confirmMatches ? { confirm_project_id: project.id } : {}) };
  }
  const owned = () => ownedProject(store, user, a.project_id);
  // The hybrid build is the one graph engine (Phase 3, Morpheus Wire Simplification Plan): every build start
  // goes through startHybridRun; the legacy rollback dispatch was retired with hybrid/mode.mjs.
  const startBuild = opts => startHybridRun(store, user, a.project_id, { config: deps.pregraphConfig, deps: deps.hybridDeps, ...opts });
  const ingest = async (project_id, after_time_point = null) => {
    const input = await sourceInput(a, deps);
    if (input.bytes) await extractDocument({ file_name: input.file_name }, input.bytes);   // fail fast on an unreadable local file
    if (after_time_point !== null) await placementAnchor(store, project_id, after_time_point);   // refuse before the run starts
    return startIngest(store, { project_id, created_by: user, after_time_point, ...input }, { getDocument: deps.getDocument });
  };
  switch (name) {
    case 'story_atom_skill': return SKILL() + '\n\n' + REINFORCEMENT;
    case 'story_atom_audit': await owned(); return auditGraph(store, a.project_id, { lens: a.lens ?? null, limit: a.limit ?? 50, from: a.from ?? null, to: a.to ?? null });
    case 'story_atom_pregraph_start': {
      await owned();
      return { project_id: a.project_id, ...(await startBuild()) };
    }
    case 'story_atom_pregraph_stage': {
      return stagePregraphIngest(store, user, { name: a.name ?? null, canonical_project_id: a.canonical_project_id ?? null });
    }
    case 'story_atom_pregraph_staging_status': return stagingStatus(store, user, a.project_id);
    case 'story_atom_pregraph_promote': return promoteStagingProject(store, user, a.project_id, { nodes: a.nodes ?? null });
    case 'story_atom_pregraph_recover': {
      await owned();
      return startPregraphRecoveryRun(store, user, a.project_id, { config: deps.pregraphConfig, source_run_id: a.source_run_id, source_text: a.source_text, source_name: a.source_name });
    }
    case 'story_atom_pregraph_retry': {
      await owned();
      if (a.task_key == null || a.task_key === '') return { project_id: a.project_id, ...(await startBuild({ retryAll: true })) };
      if (!/^[0-9a-f]{64}$/.test(a.task_key)) fail('TASK_NOT_RETRYABLE');
      const task = await store.get('sa_provider_tasks', { project_id: a.project_id, task_key: a.task_key });
      if (!task || !['failed', 'in_flight'].includes(task.state)) fail('TASK_NOT_RETRYABLE');
      return { project_id: a.project_id, ...(await startBuild({ retryTaskKey: a.task_key })) };
    }
    case 'story_atom_addsource_build': {
      await owned();
      await sourceInput(a, { ...deps, readFile: () => Buffer.from(' ') });   // validate the source choice before starting
      return { project_id: a.project_id, ...(await startHybridAddSource(store, user, a, { config: deps.pregraphConfig, deps: ctx.deps, hybridDeps: deps.hybridDeps })) };
    }
    case 'story_atom_enrich_start': await owned(); return { project_id: a.project_id, ...(await startHybridEnrichment(store, { project_id: a.project_id, force: a.force === true }, { config: deps.pregraphConfig })) };
    case 'story_atom_graph_note_write': await owned(); return writeNote(store, user, a);
    case 'story_atom_graph_note_inbox': await owned(); return startInboxItem(store, user, a, { config: deps.pregraphConfig });
    case 'story_atom_graph_note_investigate': await owned(); return { project_id: a.project_id, ...(await startInvestigation(store, user, a, { config: deps.pregraphConfig })) };
    case 'story_atom_start': {
      await sourceInput(a, { ...deps, readFile: () => Buffer.from(' ') });   // validate the source choice before creating anything
      const p = a.project_id ? await owned() : await createProject(store, { owner_id: user, name: a.name || a.file?.file_name?.replace(/\.[^.]+$/, '') || 'Untitled' });
      const run = await ingest(p.id);
      return withContinuation({ project_id: p.id, ...run, next: 'Ingest only. Poll story_atom_run {run} until the ingest is done, then call story_atom_pregraph_start {project_id} and poll its run.' }, { then: 'story_atom_pregraph_start' });
    }
    case 'story_atom_add_source': {
      await owned();
      const run = await ingest(a.project_id, a.after_time_point ?? null);
      return withContinuation({ project_id: a.project_id, ...run, next: 'Ingest only. Poll story_atom_run {run} until the ingest is done, then call story_atom_pregraph_start {project_id} (or use story_atom_addsource_build, which adds the source and builds the graph in one run).' }, { then: 'story_atom_pregraph_start' });
    }
    case 'story_atom_next': {
      await owned();
      let runs = await listRuns(store, a.project_id);
      // A 'running' row this process is not running (a restart cut it off) never holds the loop: it is marked interrupted,
      // so a build asking next gets the project's real state instead of "running" forever.
      let swept = false;
      for (const r of runs) if (r.status === 'running' && !isLive(r.run) && await interruptRun(store, r)) swept = true;
      if (swept) runs = await listRuns(store, a.project_id);
      const running = runs.find(r => r.status === 'running' && r.run !== ctx.pregraphRunId && !r.kind.startsWith('graph_note_') && r.kind !== 'enrichment');   // graph notes and enrichment run beside the loop
      if (running) return withContinuation({ project_id: a.project_id, status: 'running', run: running.run, job: running.job, jobs: running.jobs, poll_after_ms: 1500 });
      const latestIngest = runs.find(r => r.kind === 'ingest_source');
      if (latestIngest?.status === 'failed') return withContinuation({ project_id: a.project_id, done: false, stage: 'ingest_failed', job: null, run: latestIngest.run, error: latestIngest.error, recovery: latestIngest.recovery });
      return issueJob(store, a.project_id);
    }
    case 'story_atom_submit': {
      await owned();
      const t0 = Date.now();
      const result = await submitJob(store, { project_id: a.project_id, job: a.job, forms: a.forms, written_by: user, all_windows: a.all_windows === true, ...(Array.isArray(a.batch_time_points) ? { batch_time_points: a.batch_time_points } : {}) });
      if (process.env.SA_RECORD_SUBMITS) {   // proof recorder: one JSON line per submit; never throws
        try {
          appendFileSync(process.env.SA_RECORD_SUBMITS, JSON.stringify({ at: new Date().toISOString(), project_id: a.project_id, job: a.job, ms: Date.now() - t0, accepted: result?.accepted, forms: a.forms }) + '\n');
        } catch { /* recorder must never break a submit */ }
      }
      return result;
    }
    case 'story_atom_change': {
      await owned();
      if (a.op) return { project_id: a.project_id, ...(await runGraphOp(store, { ...a, written_by: user })) };
      return withRejectedChange({ project_id: a.project_id, ...(await changeGraph(store, { project_id: a.project_id, forms: a.forms ?? {}, written_by: user })) });
    }
    case 'story_atom_find': await owned(); return find(store, a.project_id, a);
    case 'story_atom_node': await owned(); return readNode(store, a.project_id, a.node, { include_inbound: a.include_inbound === true, full: a.full === true || a.include_inbound === true });
    case 'story_atom_window': await owned(); return readWindow(store, a.project_id, a.from, a.to, { snap: a.snap === true });
    case 'story_atom_graph': await owned(); return readGraph(store, a.project_id, { mode: a.mode, include_cards: a.include_cards === true, cursor: a.cursor && typeof a.cursor === 'object' ? a.cursor : {} });
    case 'story_atom_graph_readback': {
      const readback = await graphReadback(store, user, a.project_id);
      return { ...readback, ...persistenceError(readback) };
    }
    case 'story_atom_graph_save_recover': return graphSaveRecovery(store, user, a.project_id);
    case 'story_atom_source': await owned(); return readSource(store, a.project_id, a.time_points);
    case 'story_atom_run': {
      const r = await readRun(store, a.run);
      if (!r.project_id) fail('NO_SUCH_RUN');
      await ownedProject(store, user, r.project_id).catch(() => fail('NO_SUCH_RUN'));
      if (r.completion_scope === 'graph_workflow' && r.done) {
        const workflowStatus = r.result?.workflow_graph_status ?? r.graph_status;
        const readback = await graphReadback(store, user, r.project_id, { waitMs: 250 });
        const graphStatus = workflowStatus !== 'satisfied' ? workflowStatus
          : readback.status === 'saved' ? 'satisfied'
            : readback.status === 'empty' ? 'empty' : 'persistence_pending';
        if (r.result?.graph_status !== graphStatus || JSON.stringify(r.result?.graph_readback) !== JSON.stringify(readback)) {
          const { persistence_error: _healed, ...result } = r.result ?? {};
          await store.update('sa_runs', { id: r.run }, { result: { ...result, workflow_graph_status: workflowStatus, graph_status: graphStatus, graph_readback: readback, ...persistenceError(readback) } });
        }
        return readRun(store, a.run);
      }
      return r;
    }
    case 'story_atom_projects': {
      if(['delete_begin','delete_commit','delete_abort'].includes(a.action))return projectDeletionPhase(store,user,a.project_id,a.confirm_project_id,a.action);
      if (a.action === 'delete' || a.action === 'delete_preview') return deleteProject(store, user, a.project_id, a.confirm_project_id, a.action === 'delete_preview');
      if (a.action === 'reserve_source_upload') return await reserveSourceUpload({ store, user, file_name: a.name || 'script.md' });
      if (a.action === 'list') return { projects: (await listProjects(store, user)).map(p => ({
        project_id: publicProjectId(p), identity_id: p.identity_id ?? p.id,
        storage_project_id: p.id, legacy_project_id: p.legacy_id ?? p.id,
        name: p.name, cover_media_id: p.cover_media_id ?? null, ...trustOf(p),
      })) };
      if (a.action === 'create') { const p = await createProject(store, { owner_id: user, name: a.name || 'Untitled' }); return overview(store, p.id); }
      if (a.action === 'open') { await owned(); return { ...(await overview(store, a.project_id)), job: (await currentJob(store, a.project_id)).job,
        story_confirmed: storyConfirmed(await getProject(store, a.project_id)) }; }
      if (a.action === 'story_map') { await owned(); return readStoryMap(store, a.project_id, { include_details: a.include_details === true, include_cards: a.include_cards === true, cursor: a.cursor && typeof a.cursor === 'object' ? a.cursor : {} }); }
      if (a.action === 'scenes') { await owned(); return readScenes(store, a.project_id, { scene_id: a.scene_id, include_cards: a.include_cards === true, include_details: a.include_details === true }); }
      if (a.action === 'state_at') { await owned(); return readStateAt(store, a.project_id, { node: a.node, scene_id: a.scene_id, time_point: a.time_point }); }
      if (a.action === 'readiness') { await owned(); return readReadiness(store, a.project_id); }
      if (a.action === 'frame_manifest') { await owned(); return readFrameManifests(store, a.project_id, { time_point: a.time_point ?? null, from: a.from ?? null, to: a.to ?? null }); }
      if (a.action === 'confirm_story') {
        const p = await markStoryConfirmed(store, user, a.project_id);
        return { project_id: a.project_id, story_confirmed: storyConfirmed(p), story_confirmed_at: p.story_confirmed_at ?? null };
      }
      if (a.action === 'cover') { await owned(); return setCover(store, a.project_id, a.cover); }
      fail('UNKNOWN_ACTION');
    }
    case 'story_atom_workspace': {
      await owned();
      const project_id = a.project_id, workspace_id = a.workspace_id;
      switch (a.action) {
        case 'list': return { workspaces: await listWorkspaces(store, project_id) };
        case 'read': return { ...(await withWorkspaceReadback(store, project_id, await getWorkspace(store, project_id, workspace_id))), style_reference: await styleReference(store, project_id, workspace_id) };
        case 'form': return workspaceFormRead({ timePoints: (await store.list('sa_time_points', { project_id }, { order: 'order.asc' })).map(t => t.id),
          mediaStyles: (await store.list('sa_nodes', { project_id, kind: 'media_style' })).map(n => n.id),
          storyMap: await compileStoryMap(store, project_id), cursor: a.cursor && typeof a.cursor === 'object' ? a.cursor : {} });
        case 'submit_form': return submitWorkspaceForm(store, { project_id, entries: a.entries });
        case 'create': return withWorkspaceReadback(store, project_id, await createWorkspace(store, { project_id, name: a.name, output: a.output, time_points: a.time_points, media_style: a.media_style, aspect_ratio: a.aspect_ratio, arrangement: a.arrangement }));
        case 'select': return selectWorkspace(store, { project_id, workspace_id });
        case 'reorder': return withWorkspaceReadback(store, project_id, await reorderTimePoints(store, { project_id, workspace_id, time_points: a.time_points, arrangement: a.arrangement, query: a.query }));
        case 'arrangement': return withWorkspaceReadback(store, project_id, await setWorkspaceArrangement(store, { project_id, workspace_id, arrangement: a.arrangement, time_points: a.time_points, query: a.query }));
        case 'override': return withWorkspaceReadback(store, project_id, await setWorkspaceOverrides(store, { project_id, workspace_id, overrides: a.overrides }));
        case 'style': return setWorkspaceStyle(store, { project_id, workspace_id, media_style: a.media_style });
        case 'aspect': return setWorkspaceAspect(store, { project_id, workspace_id, aspect_ratio: a.aspect_ratio });
        case 'delete': return deleteWorkspace(store, { project_id, workspace_id });
        default: fail('UNKNOWN_ACTION');
      }
    }
    case 'story_atom_states': {
      await owned();
      return statesAction(store, { project_id: a.project_id, user, action: a.action, states: a.states, state: a.state, of_node: a.of_node,
        differences: a.differences, time_points: a.time_points, suggestions: a.suggestions, decide: a.decide, callModel: deps.callModel,
        explore_note: a.explore_note });
    }
    case 'story_atom_flags': {
      await owned();
      const answered = a.entries ? await submitFlagForm(store, { project_id: a.project_id, entries: a.entries }) : null;
      // WP4: grouped by kind and paged; empty optional fields and pending born_from are readiness counts, not flags
      return { project_id: a.project_id, ...(answered ? { form: answered } : {}), ...(await groupedFlags(store, a.project_id, { kind: a.kind ?? null, cursor: a.cursor ?? 0, page_size: a.page_size ?? 20 })),
        flag_form: FLAG_FORM };
    }
    case 'story_atom_rebase': return previewRebase(ctx, user, a);
    case 'story_atom_approval': return conversationApproval(ctx,user,a);
    case 'story_atom_approve': return previewApprove(ctx, user, a);
    case 'story_atom_frame_review': return previewFrameReview(ctx, user, a);
    case 'story_atom_press': return press(ctx, user, a);
    default: fail('UNKNOWN_TOOL');
  }
}

export async function callTool(ctx, user, name, args = {}) {
  if (ctx.store.lifecycle && name === 'story_atom_projects' && ['delete','delete_preview','delete_begin','delete_commit','delete_abort'].includes(args.action))
    return ctx.store.lifecycle(args.project_id, base => callTool({...ctx,store:base}, user, name, args));
  return publicizeProjectReferences(ctx.store, user, await callToolCore(ctx, user, name, args));
}
