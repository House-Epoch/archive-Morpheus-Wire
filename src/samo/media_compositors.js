import sharp from 'sharp';

/**
 * SAMO media geometry from the Story Atom master docs/samo:
 * 03-pipeline.md section 8; 04-media-wiring.md Storyboard, Director board,
 * and Stitched reference sheets; 11-board-detail-verbatim.md Board decisions.
 *
 * This module is deliberately limited to the fully specified geometry.
 * Cast turnaround crop origins, reference sheet placement, sidebar layout,
 * partial-board rendering and clean/tagged persistence are not implemented here.
 */

export const storyboard_geometry = Object.freeze({
  width: 3024,
  height: 1296,
  columns: 3,
  rows: 2,
  cell_width: 1008,
  cell_height: 648,
  trim_top: 40,
  trim_bottom: 41,
  frame_width: 1008,
  frame_height: 567,
  output_width: 1088,
  output_height: 612,
});

export const director_board_geometry = Object.freeze({
  width: 5040,
  height: 2160,
  text_band_height: 420,
  frame_rectangles: Object.freeze(
    [56, 1108].flatMap(top =>
      [56, 1200, 2344].map(left =>
        Object.freeze({ left, top, width: 1088, height: 612 }),
      ),
    ),
  ),
});

function top_level_location(location_id, locations_by_id) {
  const visited = new Set();
  let current_id = location_id;
  while (true) {
    if (visited.has(current_id)) {
      throw new Error(`Location parent cycle at ${current_id}`);
    }
    visited.add(current_id);
    const location = locations_by_id.get(current_id);
    if (!location) {
      throw new Error(`Location not found: ${current_id}`);
    }
    if (location.parent === null) return location.id;
    if (typeof location.parent !== 'string' || !location.parent) {
      throw new Error(`Location parent is missing: ${current_id}`);
    }
    current_id = location.parent;
  }
}

/**
 * time_points are resolved nodes in WORKSPACE order, not source order.
 * Original six-point workspace batches are split at location changes;
 * fragments never refill from the next original batch.
 * locations are canonical graph nodes with id and parent (null at the root).
 * Returned groups reuse those nodes and introduce no graph or storage ids.
 */
export function group_storyboard_time_points(time_points, locations) {
  const locations_by_id = new Map(locations.map(location => [location.id, location]));
  const groups = [];
  for (const [workspace_position, time_point] of time_points.entries()) {
    const location = top_level_location(time_point.location, locations_by_id);
    let group = groups.at(-1);
    if (!group || group.location !== location || workspace_position % 6 === 0) {
      group = { location, time_points: [] };
      groups.push(group);
    }
    group.time_points.push(time_point);
  }
  return groups;
}

/**
 * The caller supplies the canonical billing order, including any user reorder.
 * SAMO does not define billing-score weights or ties; this function assigns none.
 * Cast absent from this board never occupy any of its nine reference slots.
 */
export function select_board_cast(time_points, cast_in_billing_order) {
  const present = new Set(time_points.flatMap(time_point => time_point.cast));
  return cast_in_billing_order.filter(cast => present.has(cast.id)).slice(0, 9);
}

/**
 * Dissect a COMPLETE six-cell provider result in reading order.
 * Returns six independent PNG buffers, ready for subsequent media persistence.
 * It never rescales a malformed provider grid or invents partial-board cells.
 */
export async function dissect_storyboard(image) {
  const { width, height } = await sharp(image).metadata();
  if (width !== storyboard_geometry.width || height !== storyboard_geometry.height) {
    throw new RangeError('Storyboard image must be exactly 3024 by 1296 pixels');
  }
  const frames = [];
  for (let row = 0; row < storyboard_geometry.rows; row += 1) {
    for (let column = 0; column < storyboard_geometry.columns; column += 1) {
      const left = column * storyboard_geometry.cell_width;
      const top = row * storyboard_geometry.cell_height + storyboard_geometry.trim_top;
      frames.push(await sharp(image)
        .extract({
          left,
          top,
          width: storyboard_geometry.frame_width,
          height: storyboard_geometry.frame_height,
        })
        .resize(storyboard_geometry.output_width, storyboard_geometry.output_height)
        .png()
        .toBuffer());
    }
  }
  return frames;
}
