import { z } from 'zod';
import { readFileSync } from 'node:fs';
const AGENT_POLICY = readFileSync(new URL('../../../AGENTS.md', import.meta.url), 'utf8');
import { levels, reference } from './data.js';
import { SKILLS, SKILL_NAMES, skillByName } from '../orchestration-skills.js';

// The desktop production sequence. Doctrine files are the pinned desktop prompts, served unabridged; the story stage leads
// with the six level prompts (prompts/levels/), which replace the wave engine's agent prompts on vault projects.
export const stages = [
  { id: 'brief', name: 'Conversation, source and live graph', prefixes: ['skills/AGENT.md', 'skills/graph_cast/'], outputs: ['source_files/pitch.md', 'graph/project_graph.json'] },
  { id: 'story', name: 'Story authoring: the six-level vault', prefixes: ['prompts/levels/', 'skills/story_atom/'], outputs: ['six sequential validated level passes (complete_level)', 'graph/project_graph.json'],
    limitation: 'Vault projects: the host evaluates new information against all six prompts, writes levels 1–6 with run_graph_batch notes, and records each valid pass with complete_level without per-level approval. The complete graph is presented for one approval at the story-to-media transition. The prompts/levels files are the contract; pinned Story Atom files are reference for older v1.5 projects.' },
  { id: 'moodboard', name: 'Style moodboard', prefixes: ['skills/media_style_moodboard/'], outputs: ['six style samples and the approved STYLE REFERENCE board'] },
  { id: 'references', name: 'Reference plates', prefixes: ['skills/generate_references/', 'skills/swap_reference_plate/'], outputs: ['approved character, location, prop and applicable state plates'] },
  { id: 'cut', name: 'Select the cut', prefixes: ['skills/AGENT.md', 'docs/DIRECTOR_RUNTIME.md'], outputs: ['ordered selected story moments and agreed duration'] },
  { id: 'frames', name: 'Director Boards', prefixes: ['skills/frame_director/'], outputs: ['six-cell boards, coverage, inspections and continuity end states'] },
  { id: 'video', name: 'Video direction and clip inspection', prefixes: ['skills/video_director/'], outputs: ['approved clips with current board and reference provenance'] },
  { id: 'assembly', name: 'Optional voiceover and final assembly', prefixes: ['skills/AGENT.md', 'docs/DIRECTOR_RUNTIME.md'], outputs: ['ordered current clips assembled with approved A1 audio and optional voiceover'] },
];

// Hard gates, from the desktop runner (pipeline/local_runner.py); docs/contracts/stage-envelope.md.
const REQUIRES = { brief: [], story: ['brief'], moodboard: ['story'], references: ['story'], cut: ['story'], frames: ['cut', 'references'], video: ['frames'], assembly: ['video'] };

// Pinned desktop source the cloud ports (context packs, canon, policy, media and directing code). It is not stage doctrine.
const PORTED_SOURCE = ['skills/story_atom/engine/storyatom/context/', 'skills/story_atom/engine/storyatom/canon.py', 'skills/story_atom/engine/storyatom/policy.py',
  'skills/story_atom/engine/storyatom/graph/'];
const isDoctrine = path => !PORTED_SOURCE.some(prefix => path === prefix || path.startsWith(prefix));
const LEVEL_FILES = levels.map(l => ({ path: l.path, text_sha256: l.text_sha256, text: l.text, bytes: Buffer.byteLength(l.text) }));
const doctrineFiles = () => [...LEVEL_FILES, ...reference.files.filter(f => isDoctrine(f.path))];

const ADAPTATION = 'Local CLI and morpheus-actions commands in these files are reference only: persist with the cloud project, document and graph tools. The connected host is the director: ' +
  'it writes the vault level by level and authors frame and video direction; plan_moodboard, plan_plate, plan_board, plan_clip, plan_page, plan_clip_edit and plan_voiceover compile ' +
  'the desktop\'s exact provider requests. Approved provider requests can be dispatched by the cloud execution tools when PROVIDER_DISPATCH_ENABLED is enabled; a provider receipt ' +
  'is not a completed production stage.';
const PLAN_PATH = 'story/cloud_workflow.json';
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

export function workflowContract(config = {}) {
  return {
    version: '0.7.0', source_commit: reference.source_commit, execution_mode: 'host_directed_cloud_operations', story_model: 'vault-v1 (six levels; v1.5 projects keep the wave graph)',
    levels: levels.map(l => ({ level: l.level, path: l.path })), media_planning: ['plan_moodboard', 'plan_plate', 'plan_board', 'plan_clip', 'plan_page', 'plan_clip_edit', 'plan_voiceover'],
    native_engine_execution: false, provider_dispatch: Boolean(config.executionEnabled), provider_dispatch_implemented: true, execution_parity: 'planning: complete; dispatch: gated; ingestion: link_node_media',
    stages: stages.map(s => ({ ...s, requires: REQUIRES[s.id] })),
    // Stage state is stored per project and enforced by the service: get_project_state, complete_stage, set_cut.
    stage_gates: 'enforced',
    invariants: [
      'The source and graph own story facts; a plan never replaces them.',
      'The connected host supplies reasoning; connecting does not grant access to its model API.',
      'Paid work requires a pre-authorized spending budget or explicit request approval; budget auto-authorization is a remaining release gate. Connecting a provider is not permission to spend.',
      'Existing reference plates are reused unless a redo is explicitly approved.',
      'Director Boards keep six cells, ordered story coverage, dialogue, applicable references and continuous timing.',
      'Stale media is kept for review, never silently promoted to the current cut.',
    ],
    transport_note: ADAPTATION,
  };
}

const SKILL_PAGE = 16000;
const skillCatalog = () => '# Morpheus Wire skills\n\n' + SKILLS.map(s => '- `' + s.name + '`: ' + s.description).join('\n') +
  '\n\nEach is the exact operating procedure for its stage; the workflow orchestrator routes between them.';

export const doctrineTools = [
  { name:'get_agent_policy',title:'Morpheus Agent Orchestration Policy',bucket:'reasoning',scope:'projects:read',readOnly:true,render:'document',
    description:'Read the canonical AGENTS.md orchestration policy, separate from individual specialist skill contracts.',
    input:z.object({offset:z.number().int().min(0).default(0),length:z.number().int().min(1).max(20000).default(12000)}).strict(),
    run:async(ctx,p)=>{const content=AGENT_POLICY.slice(p.offset,p.offset+p.length);const next=p.offset+content.length<AGENT_POLICY.length?p.offset+content.length:null;return {data:{path:'AGENTS.md',content,total_characters:AGENT_POLICY.length,next_offset:next},summary:next===null?'Agent policy loaded.':'Agent policy continues at '+next+'.'};} },
  {
    name: 'get_skill', title: 'Skill', bucket: 'reasoning', scope: 'projects:read', render: 'document', readOnly: true,
    description: 'The text of one Morpheus Wire skill, paged by characters: the exact operating procedure, tool calls, model routes and sizes for its stage ' +
      '(story graphing, moodboard, reference plates, Director Boards, video, audio and assembly, provider execution, the workflow). Without name, the list of skills. ' +
      'The same text the prompts list serves.',
    input: z.object({ name: z.enum(SKILL_NAMES).optional(), offset: z.number().int().min(0).max(1000000).default(0), length: z.number().int().min(1).max(20000).default(SKILL_PAGE) }).strict(),
    run: async (ctx, p) => {
      if (!p.name) return { data: { path: 'skills/README.md', mime_type: 'text/markdown', content: skillCatalog(), offset: 0, total_characters: skillCatalog().length, next_offset: null },
        summary: SKILLS.length + ' skills.' };
      const s = skillByName(p.name);
      const content = s.text.slice(p.offset, p.offset + p.length);
      const next_offset = p.offset + content.length < s.text.length ? p.offset + content.length : null;
      return { data: { name: s.name, path: s.path, mime_type: 'text/markdown', content, offset: p.offset, total_characters: s.text.length, next_offset },
        summary: 'Skill ' + s.name + (next_offset === null ? '.' : '; more follows at offset ' + next_offset + '.') };
    },
  },
  {
    name: 'get_workflow_contract', title: 'Workflow contract', bucket: 'reasoning', scope: 'projects:read', render: 'stages', readOnly: true,
    description: 'The desktop production sequence and actual cloud execution capabilities. Reports the remaining engine gap and whether gated provider dispatch is enabled.',
    run: async ctx => ({ data: workflowContract(ctx.config), summary: 'The production sequence has ' + stages.length + ' stages.' }),
  },
  {
    name: 'get_stage_doctrine', title: 'Stage doctrine', bucket: 'reasoning', scope: 'projects:read', render: 'doctrine', readOnly: true,
    description: 'Unabridged doctrine files for one stage, paged by file. Read every page before applying it.',
    run: async (ctx, p) => {
      const stage = stages.find(s => s.id === p.stage);
      if (!stage) throw Object.assign(Error('invalid_request'), { status: 400 });
      const files = doctrineFiles().filter(f => stage.prefixes.some(prefix => f.path === prefix || f.path.startsWith(prefix.endsWith('/') ? prefix : prefix + '/')))
        .filter(f => p.stage !== 'story' || !f.path.endsWith('2_emit.md'));
      const selected = files.slice(p.offset, p.offset + p.limit);
      const next_offset = p.offset + selected.length < files.length ? p.offset + selected.length : null;
      return {
        data: { stage: p.stage, source_commit: reference.source_commit, total_files: files.length, offset: p.offset, next_offset, files: selected, limitation: stage.limitation || ADAPTATION },
        summary: 'Files ' + (p.offset + 1) + '–' + (p.offset + selected.length) + ' of ' + files.length + ' for ' + stage.name + (next_offset === null ? '.' : '; continue at offset ' + next_offset + '.'),
      };
    },
  },
  {
    name: 'list_workflow_instructions', title: 'List instructions', bucket: 'reasoning', scope: 'projects:read', render: 'files', readOnly: true,
    description: 'List pinned desktop instruction files with their SHA-256 hashes.',
    run: async (ctx, p) => {
      const files = [...LEVEL_FILES, ...reference.files].filter(f => f.path.startsWith(p.prefix)).slice(p.offset, p.offset + p.limit).map(({ text, ...f }) => f);
      return { data: { files, adaptation: ADAPTATION }, summary: plural(files.length, 'file') + ' listed.' };
    },
  },
  {
    name: 'read_workflow_instruction', title: 'Read instruction', bucket: 'reasoning', scope: 'projects:read', render: 'document', readOnly: true,
    description: 'Read a range of one pinned instruction file exactly as the desktop app ships it.',
    run: async (ctx, p) => {
      const f = [...LEVEL_FILES, ...reference.files].find(f => f.path === p.path);
      if (!f) throw Object.assign(Error('not_found'), { status: 404 });
      const content = f.text.slice(p.offset, p.offset + p.length);
      return {
        data: { path: f.path, sha256: f.sha256, text_sha256: f.text_sha256, offset: p.offset, total_characters: f.text.length, content, adaptation: ADAPTATION },
        summary: 'Read ' + f.path + (p.offset + content.length < f.text.length ? '; more follows at offset ' + (p.offset + content.length) + '.' : '.'),
      };
    },
  },
  {
    name: 'create_workflow_plan', title: 'Save production plan', bucket: 'reasoning', scope: 'projects:write', render: 'stages', mutation: true,
    description: 'Save a revision-checked production plan in the project. It does not approve, dispatch or record any stage as run.',
    run: async (ctx, p) => {
      const plan = {
        kind: 'host_assisted_production_plan', version: 1, goal: p.goal, source_commit: reference.source_commit, source_project_revision: p.expected_project_revision,
        execution: 'not_dispatched', stages: stages.map(s => ({ id: s.id, name: s.name, state: 'planned', expected_outputs: s.outputs })),
      };
      const { _view, ...saved } = await ctx.ws.gateway('write_document', {
        project_id: p.project_id, path: PLAN_PATH, content: JSON.stringify(plan), mime_type: 'application/json',
        expected_project_revision: p.expected_project_revision, expected_document_revision: 0, idempotency_key: p.idempotency_key,
      });
      return { data: { ...saved, stages: plan.stages }, summary: 'Saved a ' + stages.length + '-stage plan.' };
    },
  },
  {
    name: 'read_workflow_plan', title: 'Read production plan', bucket: 'reasoning', scope: 'projects:read', render: 'document', readOnly: true,
    description: 'Read the saved production plan. It is an editable plan, not an approval record.',
    run: async (ctx, p) => {
      const doc = await ctx.ws.readAll(p.project_id, PLAN_PATH);
      const { _view, ...data } = doc;
      return { data, summary: 'Read the production plan, revision ' + doc.revision + '.' };
    },
  },
];
