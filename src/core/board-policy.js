// BOARDS ARE VISIBLE (owner directive, generic for all projects): every media item, the composed director board and its working
// sheets included, is listed, previewed, delivered and linkable like any other. Nothing here refuses or hides a media item.
// These helpers only NAME board media and board links for the pipeline (review input checks, tagging, the Story Atom handoff).

// Working file kinds: the composed board and the sheets that feed it (layout, cast, location, prop).
export const BOARD_KINDS = Object.freeze(new Set([
  'morpheus.director_board/v1', 'morpheus.layout_sheet/v1', 'morpheus.cast_sheet/v1', 'morpheus.location_sheet/v1', 'morpheus.prop_sheet/v1',
]));
export const BOARD_ROLE = 'board';
export const BOARD_SLOT = 'director_board';

// A stored media item is board media when it is one of the working kinds above.
export const isBoardMedia = media => BOARD_KINDS.has(media?.metadata?.kind);

// A node link is a board link when it carries the board role or the director board slot.
export const isBoardLink = link => link?.role === BOARD_ROLE || link?.slot === BOARD_SLOT;

// A whole cast sheet (EJ 2026-10-26) is the parent an age variant edits: its crops are the node's pieces. It stays a Morpheus Wire link.
export const SHEET_ROUTES = Object.freeze(new Set(['cast_turnaround', 'identity_variant', 'cast_state', 'wardrobe']));
// The whole sheet is linked in its route's own slot (cast_turnaround, or cast_state for a state sheet); its crops are <slot>_<piece>.
export const isWholeSheetLink = link => ['sheet', 'state'].includes(link?.role) && SHEET_ROUTES.has(link?.slot);
// Links that are not a node's identity picture and are not handed to Story Atom as the node's media: board links and whole sheets.
export const isHiddenLink = link => isBoardLink(link) || isWholeSheetLink(link);
