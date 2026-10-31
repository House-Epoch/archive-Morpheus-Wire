// INTERNAL BOARD POLICY (round 2, Nik): the composed director board and the working sheets behind it are proprietary. They are
// never shown, previewed, linked, downloadable or returned to a person or an MCP caller. The person sees the four FRAMES of a
// storyboard; the board is only an input the video pipeline reads in code.
//
// Every user-facing path asks these helpers: list_media and list_node_media omit the internal media and board links, the
// delivery and preview tools refuse them (board_internal when asked for directly), and the portal snapshot drops board links.
// Compose tools return ids and status only.

// Working files kinds: the composed board and the sheets that feed it (layout, cast, location, prop). Frames are not here:
// they are the person's storyboard, and they stay visible.
export const BOARD_KINDS = Object.freeze(new Set([
  'morpheus.director_board/v1', 'morpheus.layout_sheet/v1', 'morpheus.cast_sheet/v1', 'morpheus.location_sheet/v1', 'morpheus.prop_sheet/v1',
]));
export const BOARD_ROLE = 'board';
export const BOARD_SLOT = 'director_board';
// Grounding media slots (location: grounding_top_down|left|right, time point: grounding_frame, board node: grounding_media) are the one board link a caller may make.
export const GROUNDING_SLOT = /^grounding_[a-z_]{1,40}$/;

// A stored media item is internal when it is flagged internal or is one of the working kinds above.
export const isInternalMedia = media => media?.metadata?.internal === true || BOARD_KINDS.has(media?.metadata?.kind);

// A node link is a board link when it carries the board role or the director board slot.
export const isBoardLink = link => link?.role === BOARD_ROLE || link?.slot === BOARD_SLOT;

// A whole cast sheet (EJ 2026-10-26) is a working file too: the person sees its pieces (the portrait crop is the node's thumbnail,
// the rest are its details), never the sheet as one image. It stays a Morpheus Wire link, the parent an age variant edits.
export const SHEET_ROUTES = Object.freeze(new Set(['cast_turnaround', 'identity_variant', 'cast_state']));
// The whole sheet is linked in its route's own slot (cast_turnaround, or cast_state for a state sheet); its crops are <slot>_<piece>.
export const isWholeSheetLink = link => ['sheet', 'state'].includes(link?.role) && SHEET_ROUTES.has(link?.slot);
// Every link a person or Story Atom never sees: board links and whole sheets.
export const isHiddenLink = link => isBoardLink(link) || isWholeSheetLink(link);

// Asked for directly: the coded refusal (PUBLIC_ERRORS in app.js passes the code to the caller). It carries the same status as
// a missing item (404), so a caller cannot tell an internal board from an absent id by status.
export const boardInternal = () => Object.assign(Error('board_internal'), { status: 404, category: 'invalid_input', code: 'board_internal' });
