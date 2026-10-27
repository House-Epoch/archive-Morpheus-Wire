import { GUIDES, guideBytes, guideMediaId } from './guides.js';

// The cast turnaround guide: image 1 of every cast_turnaround generation, the permanent shared guide of guides.js (the Story House
// cast frame 168:2247, its cells and labels, lines 3 px; EJ 2026-10-26). Never redrawn at run time; pinned by size and sha256.
export const CAST_TEMPLATE = Object.freeze({ path: 'assets/guides/' + GUIDES.cast_turnaround.file, mime_type: 'image/png',
  width: GUIDES.cast_turnaround.width, height: GUIDES.cast_turnaround.height, bytes: GUIDES.cast_turnaround.bytes, sha256: GUIDES.cast_turnaround.sha256 });

// The guide's bytes, verified (guide_changed when the file is not the pinned one).
export const castTemplateBytes = () => guideBytes('cast_turnaround');

// The guide as a hidden media item of the project, made once per project from the same shared bytes (guides.js guideMediaId).
export const castTemplateMediaId = (ctx, project_id) => guideMediaId(ctx, project_id, 'cast_turnaround');
