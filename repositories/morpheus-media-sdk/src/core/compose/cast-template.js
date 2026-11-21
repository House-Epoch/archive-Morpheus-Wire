import { GUIDES, guideBytes, guideMediaId } from './guides.js';

// The cast MANNEQUIN template: image 1 of every cast_turnaround generation, the permanent shared guide cast_mannequin of guides.js
// (the cast frame's lines, 3 px, with a grey mannequin stand-in in every cell and no text). Never redrawn at run time; pinned by size and sha256.
export const CAST_TEMPLATE = Object.freeze({ path: 'assets/guides/' + GUIDES.cast_mannequin.file, mime_type: 'image/png',
  width: GUIDES.cast_mannequin.width, height: GUIDES.cast_mannequin.height, bytes: GUIDES.cast_mannequin.bytes, sha256: GUIDES.cast_mannequin.sha256 });

// The guide's bytes, verified (guide_changed when the file is not the pinned one).
export const castTemplateBytes = () => guideBytes('cast_mannequin');

// The guide as a hidden media item of the project, made once per project from the same shared bytes (guides.js guideMediaId).
export const castTemplateMediaId = (ctx, project_id) => guideMediaId(ctx, project_id, 'cast_mannequin');
