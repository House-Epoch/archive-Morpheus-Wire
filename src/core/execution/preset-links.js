// Where the outputs of the location and prop preset routes are linked (round 2, Nik). The existing role scheme is kept:
// roles are the Story Atom media roles (reference, icon, ...), slots name the output. No new role is added.
//
//   location step 1 · top-down draft   role reference  slot location_draft      on the location node
//   location step 2 · icon             role icon       slot location_icon       on the location node
//   location step 3 · top-down         role reference  slot location_topdown    on the location node
//   sub-location step 2 · icon         role icon       slot location_icon       on the sub-location node, parent_node = its parent
//   prop base                          role reference  slot prop_base           on the prop node
//   prop state grid                    dissected: cell 1 icon, cells 2+ state, slot prop_grid_cell (dissect.js, unchanged)
//
// The explicit top-down choice: when the person keeps step 1 as the top-down, the draft is linked again as
// location_topdown. Nothing computes this choice; it is a link the person asked for.
// Cast (loop 8: a cast sheet prepared from a wave had no association, so it was stored but never cut or linked):
//   cast turnaround · identity variant   role sheet  slot cast_turnaround  on the person; its crops cast_turnaround_<piece> (dissect)
//   cast state sheet                     role state  slot cast_state       on the state; its crops cast_state_<piece>, icon state_icon
//   location state                       role state  slot location_state   on the state (an edit of the base top-down)
export const PRESET_LINKS = Object.freeze({
  cast_turnaround: { role: 'sheet', slot: 'cast_turnaround' },
  identity_variant: { role: 'sheet', slot: 'cast_turnaround' },
  cast_state: { role: 'state', slot: 'cast_state' },
  wardrobe: { role: 'state', slot: 'wardrobe' },
  location_state: { role: 'state', slot: 'location_state' },
  location_draft: { role: 'reference', slot: 'location_draft' },
  location_icon: { role: 'icon', slot: 'location_icon' },
  location_final: { role: 'reference', slot: 'location_topdown' },
  sublocation: { role: 'icon', slot: 'location_icon' },
  prop_base: { role: 'reference', slot: 'prop_base' },
});

// The association a preset route is linked with when the caller gives none: its node, the mapped role and slot, and for a
// sub-location the parent (association_meta.parent_node). Returns null for every other route.
export function presetAssociation(route, { node, parent_node } = {}) {
  const link = PRESET_LINKS[route];
  if (!link || !node) return null;
  return { node, role: link.role, slot: link.slot, ...(parent_node ? { association_meta: { parent_node } } : {}) };
}

// The explicit top-down choice: the step 1 draft linked as the location's top-down. A plain link payload for link_node_media.
export function keepDraftAsTopdown({ node, draft_media_id }) {
  if (!node || !draft_media_id) throw Object.assign(new Error('invalid_request'), { status: 400 });
  return { node, media_id: draft_media_id, role: 'reference', slot: PRESET_LINKS.location_final.slot, association_meta: { chosen: 'draft' } };
}
