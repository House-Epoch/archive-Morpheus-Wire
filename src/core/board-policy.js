// INTERNAL BOARD POLICY (round 2, Nik): the composed director board and the working sheets behind it are proprietary. They are
// never shown, previewed, linked, downloadable or returned to a person or an MCP caller. The person sees the six FRAMES of a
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

// A stored media item is internal when it is flagged internal or is one of the working kinds above.
export const isInternalMedia = media => media?.metadata?.internal === true || BOARD_KINDS.has(media?.metadata?.kind);

// A node link is a board link when it carries the board role or the director board slot.
export const isBoardLink = link => link?.role === BOARD_ROLE || link?.slot === BOARD_SLOT;

// Asked for directly: the coded refusal (PUBLIC_ERRORS in app.js passes the code to the caller). It carries the same status as
// a missing item (404), so a caller cannot tell an internal board from an absent id by status.
export const boardInternal = () => Object.assign(Error('board_internal'), { status: 404, category: 'invalid_input', code: 'board_internal' });
