import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import {
  storyboard_geometry,
  director_board_geometry,
  group_storyboard_time_points,
  select_board_cast,
  dissect_storyboard,
} from '../src/samo/media_compositors.js';

const locations = Object.freeze([
  Object.freeze({ id: 'location_harbour_bar', parent: null }),
  Object.freeze({ id: 'location_bar_counter', parent: 'location_harbour_bar' }),
  Object.freeze({ id: 'location_counter_shelf', parent: 'location_bar_counter' }),
  Object.freeze({ id: 'location_upstairs_flat', parent: null }),
]);

function time_point(number, location = 'location_harbour_bar', cast = []) {
  return Object.freeze({
    id: `time_point_${String(number).padStart(4, '0')}`,
    order: number,
    location,
    cast: Object.freeze(cast),
  });
}

test('storyboard dimensions and director rectangles match master pixel contract', () => {
  assert.deepEqual(storyboard_geometry, {
    width: 3024, height: 1296, columns: 3, rows: 2,
    cell_width: 1008, cell_height: 648, trim_top: 40, trim_bottom: 41,
    frame_width: 1008, frame_height: 567, output_width: 1088, output_height: 612,
  });
  assert.deepEqual(director_board_geometry, {
    width: 5040, height: 2160, text_band_height: 420,
    frame_rectangles: [
      { left: 56, top: 56, width: 1088, height: 612 },
      { left: 1200, top: 56, width: 1088, height: 612 },
      { left: 2344, top: 56, width: 1088, height: 612 },
      { left: 56, top: 1108, width: 1088, height: 612 },
      { left: 1200, top: 1108, width: 1088, height: 612 },
      { left: 2344, top: 1108, width: 1088, height: 612 },
    ],
  });
  assert.ok(Object.isFrozen(director_board_geometry.frame_rectangles[0]));
});

test('groups six consecutive workspace moments without sorting source order', () => {
  const input = Object.freeze([8, 2, 10, 1, 14, 3, 11, 9, 5, 12, 4, 7, 6, 13]
    .map(number => time_point(number)));
  const result = group_storyboard_time_points(input, locations);
  assert.deepEqual(result.map(group => group.time_points.map(point => point.order)), [
    [8, 2, 10, 1, 14, 3],
    [11, 9, 5, 12, 4, 7],
    [6, 13],
  ]);
  assert.equal(result.flatMap(group => group.time_points).length, input.length);
  assert.strictEqual(result[0].time_points[0], input[0]);
});

test('parent and nested sublocations stay together; top-level changes split immediately', () => {
  const input = Object.freeze([
    time_point(1),
    time_point(2, 'location_bar_counter'),
    time_point(3, 'location_counter_shelf'),
    time_point(4, 'location_upstairs_flat'),
    time_point(5, 'location_upstairs_flat'),
    time_point(6, 'location_bar_counter'),
    time_point(7),
  ]);
  assert.deepEqual(group_storyboard_time_points(input, locations).map(group => ({
    location: group.location,
    time_points: group.time_points.map(point => point.id),
  })), [
    {
      location: 'location_harbour_bar',
      time_points: ['time_point_0001', 'time_point_0002', 'time_point_0003'],
    },
    {
      location: 'location_upstairs_flat',
      time_points: ['time_point_0004', 'time_point_0005'],
    },
    {
      location: 'location_harbour_bar',
      time_points: ['time_point_0006'],
    },
    {
      location: 'location_harbour_bar',
      time_points: ['time_point_0007'],
    },
  ]);
});

test('location splits preserve original six-point batches without refilling fragments', () => {
  const input = Object.freeze([
    time_point(1),
    time_point(2),
    ...[3, 4, 5, 6, 7, 8].map(number => time_point(number, 'location_upstairs_flat')),
  ]);
  const groups = group_storyboard_time_points(input, locations);
  assert.deepEqual(groups.map(group => group.time_points.map(point => point.order)), [
    [1, 2], [3, 4, 5, 6], [7, 8],
  ]);
});

test('empty workspace produces no board', () => {
  assert.deepEqual(group_storyboard_time_points([], locations), []);
});

test('missing location or invalid parent cannot silently group unrelated moments', () => {
  assert.throws(() => group_storyboard_time_points([
    time_point(1, 'location_missing_harbour'),
  ], locations), /Location not found/);
  assert.throws(() => group_storyboard_time_points([time_point(1)], [
    { id: 'location_harbour_bar' },
  ]), /Location parent is missing/);
  assert.throws(() => group_storyboard_time_points([time_point(1)], [
    { id: 'location_harbour_bar', parent: 'location_bar_counter' },
    { id: 'location_bar_counter', parent: 'location_harbour_bar' },
  ]), /Location parent cycle/);
});

test('cast sheet filters to board presence before the billing-ordered nine-cast cap', () => {
  const names = [
    'absent_headliner', 'ava_bennett', 'blake_carter', 'clara_davis', 'daniel_evans',
    'ella_foster', 'felix_grant', 'grace_harper', 'henry_irwin', 'iris_johnson',
    'james_keller', 'kate_lawson', 'leo_mason',
  ];
  const cast_in_billing_order = Object.freeze(names.map(name =>
    Object.freeze({ id: `character_${name}` })));
  const present = cast_in_billing_order.slice(1).map(cast => cast.id);
  const points = [
    time_point(1, 'location_harbour_bar', present.slice(7).reverse()),
    time_point(2, 'location_harbour_bar', present.slice(0, 8).reverse()),
  ];
  assert.deepEqual(select_board_cast(points, cast_in_billing_order),
    cast_in_billing_order.slice(1, 10));
  assert.equal(select_board_cast(points, cast_in_billing_order).length, 9);
  assert.deepEqual(select_board_cast([], cast_in_billing_order), []);
});

test('cast sheet preserves supplied user billing reorder and does not fill unused slots', () => {
  const cast = [
    { id: 'character_iris_johnson' },
    { id: 'character_ava_bennett' },
    { id: 'character_absent_headliner' },
  ];
  const points = [time_point(1, 'location_harbour_bar', [
    'character_ava_bennett', 'character_iris_johnson', 'character_ava_bennett',
  ])];
  assert.deepEqual(select_board_cast(points, cast), cast.slice(0, 2));
});

function make_payload(slot) {
  const payload = Buffer.alloc(1008 * 567 * 3);
  for (let top = 0; top < 567; top += 1) {
    for (let left = 0; left < 1008; left += 1) {
      const offset = (top * 1008 + left) * 3;
      payload[offset] = slot * 35 + Math.floor(left / 144);
      payload[offset + 1] = top % 256;
      payload[offset + 2] = Math.floor(top / 256) * 80;
    }
  }
  return payload;
}

test('real image dissection preserves every intended crop in row-major order', async () => {
  // Six independently constructed source payloads are embedded inside a grid.
  // High-contrast padding occupies the exact 40 top / 41 bottom rows.
  // Pixel-for-pixel comparison detects even a one-row crop or ordering drift.
  const board = Buffer.alloc(3024 * 1296 * 3);
  for (let offset = 0; offset < board.length; offset += 3) {
    board[offset] = 239;
    board[offset + 1] = 17;
    board[offset + 2] = 243;
  }
  const payloads = [];
  for (let slot = 0; slot < 6; slot += 1) {
    const payload = make_payload(slot);
    payloads.push(payload);
    const left = (slot % 3) * 1008;
    const top = Math.floor(slot / 3) * 648 + 40;
    for (let row = 0; row < 567; row += 1) {
      payload.copy(board, ((top + row) * 3024 + left) * 3,
        row * 1008 * 3, (row + 1) * 1008 * 3);
    }
  }
  const original = await sharp(board, {
    raw: { width: 3024, height: 1296, channels: 3 },
  }).png().toBuffer();
  const untouched = Buffer.from(original);
  const frames = await dissect_storyboard(original);
  assert.equal(frames.length, 6);
  assert.deepEqual(original, untouched);
  for (let slot = 0; slot < 6; slot += 1) {
    const metadata = await sharp(frames[slot]).metadata();
    assert.equal(metadata.width, 1088);
    assert.equal(metadata.height, 612);
    assert.equal(metadata.format, 'png');
    const expected = await sharp(payloads[slot], {
      raw: { width: 1008, height: 567, channels: 3 },
    }).resize(1088, 612).raw().toBuffer();
    const actual = await sharp(frames[slot]).raw().toBuffer();
    assert.deepEqual(actual, expected, `frame ${slot + 1} crop mismatch`);
  }
});

test('wrong-size provider results are rejected rather than silently resized', async () => {
  const image = await sharp({
    create: { width: 3023, height: 1296, channels: 3, background: '#ffffff' },
  }).png().toBuffer();
  await assert.rejects(dissect_storyboard(image),
    /must be exactly 3024 by 1296/);
});
