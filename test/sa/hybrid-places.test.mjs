// F3: the place the hybrid build stored on a time point is the place the story map files the moment under.
// Reproduces the live mis-filing: a screenplay heading that starts partway through a 25-token slice used to pull that whole slice
// (bar words before the heading) into the next place's scene, so the coaster scenes at the bar were filed under Julie's House.
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildStoryMap } from '../../service/sa/story-map.mjs';

const loc = (id, name, parent = null) => ({ id, kind: 'locations', name, fields: parent ? { parent } : {}, time_points: [] });
const nodes = [
  loc('location_bar', 'The Last Light Bar'), loc('location_bar_floor', 'The Last Light Bar – Bar floor', 'location_bar'),
  loc('location_house', "Julie Hart's House"), loc('location_bedroom', "Julie Hart's House – Upstairs bedroom", 'location_house'),
];
const tp = (n, text, location) => ({ id: `time_point_${String(n).padStart(4, '0')}`, order: n, text, location, cast: [], props: [], dialogue: [], source_span: {} });
const timePoints = [
  tp(1, 'Milo places four coasters face down in front of Evan with ridiculous ceremony.', 'location_bar_floor'),
  tp(2, 'Milo turns over the first coaster and gives his theory about the underwear it represents.', 'location_bar_floor'),
  // the heading starts inside this slice; its first words are still the bar
  tp(3, 'Milo taps the last coaster and Evan laughs. INT. JULIE\'S HOUSE - BEDROOM - NIGHT Julie sits on the bed.', 'location_bar_floor'),
  tp(4, 'Julie hands Evan a towel and he sits beside her.', 'location_bedroom'),
  tp(5, 'Julie opens the window.', 'location_bedroom'),
];

test('a place stored on a time point wins over a heading that starts inside the same slice', () => {
  const map = buildStoryMap({ nodes, timePoints, edges: [], sources: [] });
  const sceneOf = id => map.scenes.find(s => s.time_points.includes(id));
  for (const n of [1, 2, 3]) assert.equal(sceneOf(`time_point_000${n}`).location, 'location_bar', `time point ${n} is filed under the bar`);
  for (const n of [4, 5]) assert.equal(sceneOf(`time_point_000${n}`).location, 'location_house');
  assert.equal(sceneOf('time_point_0003').location_name, 'The Last Light Bar');
});

test('a heading still places a moment that has no stored place', () => {
  const bare = timePoints.map(t => (t.id === 'time_point_0004' || t.id === 'time_point_0005' ? { ...t, location: null } : t));
  const map = buildStoryMap({ nodes, timePoints: bare, edges: [], sources: [] });
  const sc = map.scenes.find(s => s.time_points.includes('time_point_0004'));
  assert.ok(sc.location, 'the moment is placed');
});
