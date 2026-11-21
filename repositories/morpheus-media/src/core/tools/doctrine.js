import { z } from 'zod';
import { readFileSync } from 'node:fs';
const AGENT_POLICY = readFileSync(new URL('../../../AGENTS.md', import.meta.url), 'utf8');
import { levels, reference } from './data.js';
import { BOARD_MAX_FRAMES, BOARD_MIN_FRAMES, ROUTES, SECONDS_PER_TIME_POINT } from '../execution/routes.js';
import { OPERATOR_FLOW } from '../operator-flow.js';
import { SKILLS, SKILL_NAMES, skillByName } from '../orchestration-skills.js';

// The media production order, media stages only (owner order: style reference, cover, cast images, storyboards, director board, clips, assembly): the story graph, projects, workspaces and flags live in Story Atom
// (docs/samo 01 §2). Doctrine files are the pinned desktop prompts, served unabridged as reference.
export const stages = [
  // The media style is its own skill (morpheus_media_style, get_skill); there are no desktop doctrine files for it.
  { id: 'media_style', name: 'Media style', prefixes: [], outputs: ['the one confirmed STYLE REFERENCE picture, linked as style_ref'],
    limitation: 'The media style procedure is the morpheus_media_style skill: read it with get_skill. The style reference is ONE Z-Image picture made with generate_style_reference (free), confirmed by the person and linked as style_ref. There are no desktop doctrine files for this stage.' },
  // The cover is a stage of the operator flow, made through Story Atom (story_atom_projects action cover). This connector has no cover wave or route.
  { id: 'cover', name: 'Cover', prefixes: [], outputs: ['the project cover the person picked, set through Story Atom'],
    limitation: 'The cover is a stage: after the style reference and before cast images. It is made through Story Atom: make the cover pictures, the person picks one, then Story Atom story_atom_projects action cover sets it. There is no cover wave in this connector. There are no desktop doctrine files for this stage.' },
  // Each stage points at the skill that holds its procedure (get_skill). The pinned desktop doctrine files are not served as stage doctrine:
  // they describe the retired desktop flow (the one-image grid storyboard), so no stage points at them.
  { id: 'references', name: 'Cast images (generate references)', prefixes: [], skill: 'morpheus_generate_references', outputs: ['kept character, location, prop and applicable state references'],
    limitation: 'The procedure is the morpheus_generate_references skill (with morpheus_base_references and morpheus_state_references): read it with get_skill.' },
  { id: 'cut', name: 'Select the cut', prefixes: [], skill: 'morpheus_workflow_orchestrator', outputs: ['ordered selected story moments, boards of 1 to 6 time points, and agreed duration'],
    limitation: 'The cut is the workspace arrangement in Story Atom (plan_trailer proposes one for a trailer): boards of 1 to 6 consecutive time points of one location, each with its own clip duration. Read morpheus_workflow_orchestrator with get_skill.' },
  { id: 'frames', name: 'Storyboards', prefixes: [], skill: 'morpheus_director_boards', outputs: ['boards of 1 to 6 frames, each frame generated one at a time in continuity with the last kept frame, reviewed and kept'],
    limitation: 'Each frame is its own board_frame item, prepared with prepare_wave_item and generated one at a time; frame N+1 carries the kept frame N. Read morpheus_director_boards with get_skill.' },
  // The director board is composed by code from the kept frames, is visible like any other media, and formats the clip's video prompt.
  { id: 'director_board', name: 'Director board', prefixes: [], outputs: ['the composed director board, visible, and the per-board video prompt formatted from it'],
    limitation: 'The director board is composed from the kept frames of an approved storyboard (compose_director_board) and is visible like any other media. It formats the clip prompt: one model call per board, shown as read_wave item.video_prompt. There are no desktop doctrine files for this stage.' },
  { id: 'video', name: 'Clips (video direction and clip inspection)', prefixes: [], skill: 'morpheus_video', outputs: ['kept clips, one per board, with current board and reference provenance'],
    limitation: 'One Seedance clip per board from its director board and reference sheets; the service writes the video prompt from the director board and the time points. Read morpheus_video with get_skill.' },
  { id: 'assembly', name: 'Optional voiceover and final assembly', prefixes: [], skill: 'morpheus_audio_and_assembly', outputs: ['ordered current clips assembled with the A1 audio and optional voiceover'],
    limitation: 'start_assembly renders the cut; read_assembly reads it until it is ready. Read morpheus_audio_and_assembly with get_skill.' },
];

// Only actual technical production dependencies belong in requires. The cover is a stage made through Story Atom (no cover wave here), so no wave waits on it.
const REQUIRES = { media_style: [], cover: ['media_style'], references: ['media_style'], cut: [], frames: ['cut', 'references'], director_board: ['frames'], video: ['director_board'], assembly: ['video'] };

// Pinned desktop source the cloud ports (context packs, canon, policy, media and directing code). It is not stage doctrine.
const PORTED_SOURCE = ['skills/story_atom/engine/storyatom/context/', 'skills/story_atom/engine/storyatom/canon.py', 'skills/story_atom/engine/storyatom/policy.py',
  'skills/story_atom/engine/storyatom/graph/'];
const isDoctrine = path => !PORTED_SOURCE.some(prefix => path === prefix || path.startsWith(prefix));
const LEVEL_FILES = levels.map(l => ({ path: l.path, text_sha256: l.text_sha256, text: l.text, bytes: Buffer.byteLength(l.text) }));
const doctrineFiles = () => [...LEVEL_FILES, ...reference.files.filter(f => isDoctrine(f.path))];

const ADAPTATION = 'Local CLI and morpheus-actions commands in these files are reference only. The story graph, workspaces and flags live in Story Atom; ' +
  'Morpheus Wire counts the required media of a workspace, runs the jobs of started waves and links the results back. A provider receipt is not a completed stage. A frozen wave starts with Story Atom story_atom_approval action approve, on the agent\'s own call or the person\'s yes in words; present then confirm is optional and nothing waits on a price. Outside hosts (Claude, ChatGPT) follow the operator flow of the workflow contract (get_workflow_contract): Story Atom graph via story_atom_pregraph_start and story_atom_run, Graph Notes for corrections, pictures to nodes by import_exploration_image or reserve_media_upload, finalize_media_upload and link_node_media.';
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

export function workflowContract(config = {}) {
  return {
    version: '0.9.0', source_commit: reference.source_commit, execution_mode: 'workspace_waves', story_owner: 'story_atom',
    media_planning: ['request_wave_approval', 'read_wave'],
    // Owner decision 2026-11-11 (D3): nothing waits on a price or a button press; approve starts a frozen wave, present/confirm is optional.
    approval_options:{widget:'optional',conversation_tool:'story_atom_approval',start_action:'approve',starts_on:'the agent\'s own call or the person\'s yes in words',actions:['approve','present','confirm','status','retry_delivery'],confirm_optional:true,scope:'frozen_saved_wave'}, routes: Object.keys(ROUTES).filter(r => !(config.routesNotReady?.has(r))), routes_not_ready: [...(config.routesNotReady ?? [])],
    native_engine_execution: false, provider_dispatch: Boolean(config.executionEnabled), queue_runner_enabled: Boolean(config.queueRunner), provider_dispatch_implemented: true,
    operator_flow: OPERATOR_FLOW, time_point_model: 'sequential_and_laned_zero_duration', clip_duration: 'per_pick_or_board_in_workspace_arrangement',
    agent_approval: { tool: 'story_atom_approval', action: 'approve', delegated_in_chat: 'optional', returns: 'the items and any known cost (information only)' },
    board_frames: { min: BOARD_MIN_FRAMES, max: BOARD_MAX_FRAMES, generated: 'one frame at a time, frame N+1 carrying the kept frame N' },
    provider_default: 'the provider selected in the person\'s account, else the Morpheus Wallet (hosted routes); a named provider (connected, or morpheus_wallet) overrides it',
    picture_dispatch: 'Nano Banana and Z-Image run on the person\'s Higgsfield when it is the provider; Replicate is for the Morpheus Wallet only (and a shape Higgsfield lacks, with a warning); dispatched_on says where',
    stages: stages.map(s => ({ ...s, requires: REQUIRES[s.id] })),
    invariants: [
      'Truth lives only in the Story Atom core; Morpheus Wire keeps media, links and jobs keyed to Story Atom ids.',
      'Nothing waits on a price or an approval press: a frozen wave starts with Story Atom story_atom_approval approve, on the agent\'s own call or the person\'s yes in words; present then confirm is optional. A known cost is information only.',
      'The newest request for an output wins; older results stay in version history, never deleted.',
      'Every failure raises a flag in the Story Atom flag bucket.',
      'The tagged copy of an image feeds generation; the clean copy is what the person sees and downloads. Sheets and director boards are visible media, not hidden.',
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
      '(media style, references, storyboards, video, audio and assembly, provider execution, the workflow). Without name, the list of skills. ' +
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
    description: 'The media production order of a workspace (style reference, cover, cast images, storyboards, director board, clips, assembly), which routes are ready, and how a frozen wave starts (Story Atom story_atom_approval approve; nothing waits on a price).',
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
];
