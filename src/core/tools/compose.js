import { z } from 'zod';
import { isDeepStrictEqual } from 'node:util';
import { assembleWorkspace, composeBoardSheets, directorBoard, resolveWorkspaceAssemblyPlan, splitBoards } from '../compose/service.js';
import { renderAssembly } from '../compose/assembly.js';
import { styleTransferRequests } from '../compose/style-transfer.js';
import { styleSheetTool } from '../compose/style-sheet.js';
import { generateStyleReferenceTool } from '../compose/style-generate.js';
import { exploreImageTool } from '../compose/explore-generate.js';
import { prepareProviderJob } from '../execution/jobs.js';
import { currentSlots } from '../execution/links.js';
import { exportComicBundle } from '../execution/comic.js';
import { planTimelineEdit, renderTimelineEdit } from '../execution/editor.js';
import { storyboardPlan } from './execution.js';
import { BOARD_MAX_FRAMES, BOARD_MIN_FRAMES, DEFAULT_BOARD_FRAMES } from '../execution/routes.js';
import { mediaId, nodeId, projectId, timePoint, waveId, workspaceId } from '../ids.js';

// The compositors and code jobs Morpheus owns (01 §2, 12 MEDIA WIRING, MOVED TO CODE): board planning, the shot layout and
// reference sheets, the director board, style transfer and assembly. No prompts are written here by the agent and nothing
// here is paid, except style transfer, which prepares route-table jobs under the references wave's APPROVE.
const scope = { project_id: projectId, workspace_id: workspaceId };
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const name = z.string().trim().min(1).max(100);
const timePoints = z.array(timePoint).max(600);
const castImages = z.object({ front: mediaId.optional(), back: mediaId.optional(), icon: mediaId.optional(), back_of_head: mediaId.optional(),
  eyes: mediaId.optional(), mark: mediaId.optional(), rest: z.array(mediaId).max(4).optional() }).strict();
// A time point's graph details as read from Story Atom (TIME POINT form): entity ids, plus its verbatim source (`source`) for the cell guide.
const graphTimePoint = z.object({ time_point: timePoint, location: nodeId.optional(), parent_location: nodeId.optional(), time_of_day: z.string().max(60).optional(),
  source: z.string().max(4000).optional(),
  grounding_media: mediaId.optional().describe('Optional grounding picture for the cell of this time point of the layout sheet (image 1): drawn inside the cell under its text. Grounding media, e.g. from SpatialLang, if applicable.'),
  cast: z.array(nodeId).max(30).default([]), props: z.array(nodeId).max(30).default([]), action: z.string().max(2000).optional() }).strict();
const boardText = z.object({ time_point: timePoint, verbatim: z.string().max(4000).default(''),
  dialogue: z.array(z.object({ speaker: z.string().max(100).optional(), line: z.string().max(2000) }).strict()).max(20).default([]) }).strict();
const sidebarCast = z.object({ node: nodeId, state_node: nodeId.optional(), front: mediaId.optional(), back: mediaId.optional(), icon: mediaId.optional(), eyes: mediaId.optional(),
  strip: mediaId.optional(), mark: mediaId.optional(), sheet: mediaId.optional() }).strict();
const read = { bucket: 'media_drive', scope: ['projects:read', 'media:read'], readOnly: true, render: 'json' };
const write = { bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, render: 'json' };

export const composeTools = [
  styleSheetTool,
  generateStyleReferenceTool,
  exploreImageTool,
  {
    ...read, name: 'plan_boards', title: 'Plan storyboards',
    description: 'Groups workspace time points into boards in workspace order. A board holds 1 to 6 frames (one per time point); frames_per_board sets the size (default 4). ' +
      'ONE LOCATION PER BOARD: a location change splits the board, so a board may hold fewer; a sublocation (parent_location given) stays on its parent location\'s board. Writes nothing.',
    input: z.object({ ...scope, time_points: z.array(z.object({ time_point: timePoint, location: nodeId.optional(), parent_location: nodeId.optional() }).strict()).min(1).max(600),
      frames_per_board: z.number().int().min(BOARD_MIN_FRAMES).max(BOARD_MAX_FRAMES).default(DEFAULT_BOARD_FRAMES) }).strict(),
    run: async (_ctx, p) => {
      const boards = splitBoards(p.time_points, p.frames_per_board);
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, boards }, summary: plural(boards.length, 'storyboard') + ' for ' + plural(p.time_points.length, 'time point') + '.' };
    },
  },
  {
    ...write, name: 'compose_board_sheets', title: 'Build storyboard inputs',
    description: 'Program-built inputs of one storyboard (layout shots), one regenerated frame (single, one time point, 16:9) or one comic page (panels, 2:3): the layout sheet ' +
      '(the cell guide: each cell its number, that time point\'s graph details and its verbatim source, auto-fit) and the location, cast (cap 9, billing order) and prop sheets holding only what appears in these time points, ' +
      'each entity resolved to its state at the time point, priority-drop when crowded. Returns provider_inputs ready for prepare_provider_job.inputs, ' +
      'plus generation_inputs media ids in the one-shot order (1: layout sheet / grid input png as the cell guide → 2: location sheet → 3: cast sheet → 4: prop sheet → 5: style reference sheet) ' +
      'and the sheets for the video (after the director board). The sheets are listed and previewable like any other media.',
    input: z.object({ ...scope, node: nodeId, layout: z.enum(['shots', 'single', 'panels']).default('shots'), time_points: z.array(graphTimePoint).min(1).max(6),
      cast: z.array(z.object({ node: nodeId, name: name.optional(), billing: z.number().int().min(1).max(999).optional(), images: castImages,
        states: z.array(z.object({ node: nodeId, time_points: timePoints, images: castImages }).strict()).max(20).default([]) }).strict()).max(60).default([]),
      // topdown = the top-down the location links: step 3, or step 1 when the person chose to keep it (no automatic choice).
      location: z.object({ node: nodeId, name: name.optional(), topdown: mediaId.optional(), icon: mediaId.optional(),
        states: z.array(z.object({ node: nodeId, time_points: timePoints, images: z.object({ topdown: mediaId.optional(), icon: mediaId.optional() }).strict() }).strict()).max(20).default([]),
        sublocations: z.array(z.object({ node: nodeId, icon: mediaId, connections: z.number().int().min(0).default(0) }).strict()).max(30).default([]) }).strict().optional(),
      props: z.array(z.object({ node: nodeId, name: name.optional(), connections: z.number().int().min(0).default(0), cell: mediaId,
        states: z.array(z.object({ node: nodeId, time_points: timePoints, cell: mediaId }).strict()).max(20).default([]) }).strict()).max(60).default([]),
      // Optional style reference sheet media id (5th board input image) and its media_style node id.
      style_ref: mediaId.optional(),
      media_style: nodeId.optional(),
      // The project STYLE LINE, as the sentence the board prompt carries.
      style_line: z.string().trim().min(1).max(2000).optional() }).strict().refine(v => v.layout !== 'single' || v.time_points.length === 1, 'single takes one time point')
      // A board holds 1 to 6 frames (owner decision 2026-11-11); comic page panels (up to 6) are unchanged.
      .refine(v => v.layout !== 'shots' || v.time_points.length <= BOARD_MAX_FRAMES, 'a board takes at most ' + BOARD_MAX_FRAMES + ' time points'),
    run: async (ctx, p) => {
      const data = await composeBoardSheets(ctx, p);
      return { data, summary: 'Built the ' + p.layout + ' layout sheet and ' + plural(Object.keys(data.sheets).length - 1, 'reference sheet') + ' for ' + p.node + '.' };
    },
  },
  {
    ...write, name: 'compose_director_board', title: 'Compose storyboard',
    description: 'Recompose a board\'s 5040×2160 director board from its current frames (after a frame was edited or regenerated, or after board text/cast changed): its 1 to 6 frames with dialogue, ' +
      'verbatim source and time point under each, the cast sidebar by tier and the location top-down. When frames are omitted, reads the board\'s current frames, cast crops and location top-down from the graph. Linked to the board node (role board, slot director_board); listed, previewable and deliverable like any other media.',
    input: z.object({ ...scope, node: nodeId, frames: z.array(boardText.extend({ media_id: mediaId, action: z.string().max(4000).optional(), shot: z.string().max(2000).optional() })).min(BOARD_MIN_FRAMES).max(BOARD_MAX_FRAMES).optional(), cast: z.array(sidebarCast).max(18).default([]),
      location_topdown: mediaId.optional() }).strict(),
    run: async (ctx, p) => {
      let payload = p;
      if (!p.frames?.length && typeof ctx.storyAtom?.boardInputs === 'function') {
        const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id: p.project_id, workspace_id: p.workspace_id, time_point: p.node });
        const { dissect } = await storyboardPlan(bi, (node, also) => currentSlots(ctx, p.project_id, node, p.workspace_id, also));
        const frames = [];
        for (const tp of dissect.board.time_points) {
          const { slot } = await currentSlots(ctx, p.project_id, tp.time_point, p.workspace_id);
          const media_id = slot('storyboard_frame');
          if (media_id) frames.push({ ...tp, media_id });
        }
        payload = {
          ...p,
          node: bi.node ?? p.node,
          frames,
          cast: p.cast?.length ? p.cast : dissect.board.cast,
          location_topdown: p.location_topdown ?? dissect.board.location_topdown,
        };
      }
      const data = await directorBoard(ctx, payload);
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, node: payload.node, ...data }, summary: 'Recomposed the storyboard of ' + payload.node + '.' };
    },
  },
  {
    ...write, name: 'prepare_style_transfer', title: 'Prepare style transfer', openWorld: true,
    description: 'Style transfer for a workspace whose media style differs from the core default: one image edit per core reference (the reference as image 1, the workspace ' +
      'style reference as image 2) on the style_transfer route, stored as that workspace\'s style variant of the node; a turnaround sheet is cut again at its known lines. ' +
      'Pass wave_id (a started references wave) and each job is admitted under it, ready for execute_provider_job; without wave_id the jobs are only prepared. Submits nothing itself.',
    input: z.object({ ...scope, style_ref: mediaId, references: z.array(z.object({ node: nodeId, media_id: mediaId, role: z.enum(['reference', 'icon', 'state']).default('reference'),
      label: name.optional(), turnaround: z.boolean().default(false) }).strict()).min(1).max(100), wave_id: waveId.optional(), idempotency_key: z.string().min(8).max(80) }).strict(),
    run: async (ctx, p) => {
      const jobs = [];
      for (const req of styleTransferRequests(p)) jobs.push((await prepareProviderJob(ctx, req)).data);
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, jobs: jobs.map(j => ({ job_id: j.job_id, state: j.state, node: j.association?.node, item_key: j.item_key })) },
        summary: 'Prepared ' + plural(jobs.length, 'style transfer') + (p.wave_id ? ' under the started wave.' : '; pass wave_id of a started references wave to run them.') };
    },
  },
  {
    ...write, name: 'assemble_workspace', title: 'Assemble the cut',
    description: 'ASSEMBLY, a code job (stitch and render only): the clips in cut order, A1 (the master song) under them, voiceover lines over them at their start seconds; ' +
      'a clip muted with set_clip_audio plays silent. Stored as the workspace\'s assembled cut (shown and downloadable) and linked to the workspace (role assembly). Not paid.',
    input: z.object({ ...scope, clips: z.array(mediaId).min(1).max(200), voiceovers: z.array(z.object({ media_id: mediaId, at_seconds: z.number().min(0).max(7200) }).strict()).max(100).default([]),
      frame: z.enum(['16:9', '9:16', '1:1']).default('16:9'), idempotency_key: z.string().min(8).max(100) }).strict(),
    run: async (ctx, p) => {
      const size = { '16:9': { width: 854, height: 480 }, '9:16': { width: 480, height: 854 }, '1:1': { width: 480, height: 480 } }[p.frame];
      const baseRequest = { clips: p.clips, size, voiceovers: p.voiceovers ?? [] };
      const existing = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: p.workspace_id, role: 'assembly', history: true })).links
        .find(link => link.association_meta?.idempotency_key === p.idempotency_key);
      let arrangement_plan;
      if (existing) {
        const savedBase = existing.association_meta?.assembly_base_request;
        if (savedBase && !isDeepStrictEqual(savedBase, baseRequest)) throw Object.assign(Error('idempotency_conflict'), { status: 409 });
        if (!savedBase) {
          const details = (await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: existing.media_id })).metadata.details;
          const data = { project_id: p.project_id, media_id: existing.media_id, ...details, held: false, repeated: true };
          return { data, summary: 'The existing assembly receipt is available.' };
        }
        try { arrangement_plan = await resolveWorkspaceAssemblyPlan(ctx, p); }
        catch (error) {
          if (error.status === 503 || error.message === 'story_atom_unavailable') {
            const details = (await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: existing.media_id })).metadata.details;
            const data = { project_id: p.project_id, media_id: existing.media_id, ...details, held: false, repeated: true };
            return { data, summary: 'The existing assembly receipt is available.' };
          }
          throw error;
        }
        const details = (await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: existing.media_id })).metadata.details;
        const savedPlan = details.arrangement_plan ?? null;
        if (!isDeepStrictEqual(savedPlan, arrangement_plan ?? null)) throw Object.assign(Error('idempotency_conflict'), { status: 409 });
        const data = { project_id: p.project_id, media_id: existing.media_id, ...details, held: false, repeated: true };
        return { data, summary: 'The existing assembly receipt is available.' };
      } else arrangement_plan = await resolveWorkspaceAssemblyPlan(ctx, p);
      const data = await assembleWorkspace(ctx, { ...p, size, arrangement_plan }, input => renderAssembly(ctx.runFfmpeg, input));
      return { data: { project_id: p.project_id, ...data }, summary: 'Assembled ' + plural(data.clips.length, 'clip') + (data.a1 ? ' with A1' : '') +
        (data.voiceovers.length ? ' and ' + plural(data.voiceovers.length, 'voiceover line') : '') + '.' };
    },
  },
  {
    ...write, name: 'export_comic_bundle', title: 'Export comic book bundle',
    description: 'Export a comic workspace as a multi-page PDF or numbered PNG ZIP archive in reading order, stored as a workspace deliverable and linked under role assembly (slot comic_pdf or comic_zip). Not paid.',
    input: z.object({ ...scope, format: z.enum(['pdf', 'zip']).default('pdf'),
      pages: z.array(z.object({ node: nodeId, title: name.optional(), media_id: mediaId }).strict()).min(1).max(200),
      order: z.array(nodeId).max(200).default([]),
      idempotency_key: z.string().min(8).max(100) }).strict(),
    run: async (ctx, p) => {
      const data = await exportComicBundle(ctx, p);
      return { data, summary: 'Exported ' + plural(data.page_count, 'comic page') + ' as ' + data.format.toUpperCase() + '.' };
    },
  },
  {
    ...read, name: 'plan_timeline_edit', title: 'Plan timeline edit',
    description: 'Build or validate a non-linear timeline edit plan (video clips with in/out trims, speed, crossfade/dip-to-black transitions, multi-lane audio with fade/gain, and drawtext title/subtitle/lower-third/caption overlays) and return the validated timeline and FFmpeg filtergraph. Writes nothing.',
    input: z.object({ ...scope, title: name.optional(), aspect: z.enum(['16:9', '9:16', '1:1', '4:5']).default('16:9'),
      sources: z.array(z.object({ id: z.string().max(100).optional(), source_id: z.string().max(100).optional(), media_id: mediaId.optional(), kind: z.enum(['video', 'audio']).default('video'),
        label: name.optional(), node: nodeId.optional(), duration: z.number().min(0.1).max(7200).default(5), muted: z.boolean().optional(),
        transition: z.enum(['cut', 'crossfade', 'dip_to_black']).optional(), transition_duration: z.number().min(0).max(2).optional(),
        crop: z.enum(['fill', 'fit']).optional() }).strict()).max(200).default([]),
      timeline: z.record(z.string(), z.unknown()).optional(),
      text: z.array(z.object({ id: z.string().max(100).optional(), text: z.string().min(1).max(240),
        style: z.enum(['title', 'subtitle', 'lower_third', 'caption']).default('caption'),
        position: z.enum(['top', 'center', 'bottom', 'lower_left']).default('bottom'),
        start: z.number().min(0).max(7200), duration: z.number().min(0.2).max(30).default(2.5),
        color: z.string().max(20).optional() }).strict()).max(100).default([]) }).strict(),
    run: async (ctx, p) => {
      const data = await planTimelineEdit(ctx, p);
      return { data, summary: 'Planned timeline (' + data.duration + 's, ' + plural(data.timeline.video.length, 'video clip') + ').' };
    },
  },
  {
    ...write, name: 'render_timeline_edit', title: 'Render timeline edit',
    description: 'Render a non-linear timeline edit (video trims, transitions, audio lanes, and text overlays) via FFmpeg, store the resulting MP4 in the media pool, and link it to the workspace (role assembly, slot timeline_render). Not paid.',
    input: z.object({ ...scope, timeline: z.record(z.string(), z.unknown()), idempotency_key: z.string().min(8).max(100) }).strict(),
    run: async (ctx, p) => {
      const data = await renderTimelineEdit(ctx, p);
      return { data, summary: 'Rendered timeline cut (' + data.duration + 's, ' + plural(data.clips, 'clip') + ').' };
    },
  },
];
