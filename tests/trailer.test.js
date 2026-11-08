import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { pickTrailerArrangement, importWorkspaceMedia, expandCompleteBeat } from '../src/core/execution/trailer.js';
import { inspectBoardManifest } from '../src/core/execution/waves.js';

const WS_FILM = 'workspace_film';
const WS_TRAILER = 'workspace_trailer';
const solid = (width, height, color) => sharp({ create: { width, height, channels: 3, background: color } }).png().toBuffer();
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/payload']; };

async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.token ? sa.url : '', SERVICE_TOKEN: sa.token } });
  t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const ctx = { repo: s.repo, owner: users[0], storyAtom: { raiseFlag: async () => ({ delivered: true }), linkMedia: async () => ({ delivered: true, held: false }) } };
  let n = 0;
  const put = async (bytes, mime_type = 'image/png', filename = 'image.png') => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename, mime_type, size: bytes.length, idempotency_key: 'put-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, mime_type);
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + n + '-' + Date.now() });
    return m.media_id;
  };
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
  return { sa, s, ctx, put, call };
}

test('plan_trailer: selects complete beats without mid-sentence or split-dialogue cuts, strips on-screen dialogue words from narration_script, and discovers reuse_candidates', async t => {
  const { s, ctx, put, call } = await wired(t);
  const frame1 = await put(await solid(1008, 567, '#123'), 'image/png', 'frame1.png');
  const clip1 = await put(Buffer.from('fake-mp4-bytes'), 'video/mp4', 'clip1.mp4');

  // Link ready media in WS_FILM on time_point_0001
  await media(s.db, 'node_link', {
    project_id: PROJECT,
    node: 'time_point_0001',
    media_id: frame1,
    role: 'frame',
    slot: 'storyboard_frame',
    workspace_id: WS_FILM,
    time_point: 'time_point_0001',
    idempotency_key: 'film-frame-0001',
  });
  await media(s.db, 'node_link', {
    project_id: PROJECT,
    node: 'time_point_0001',
    media_id: clip1,
    role: 'clip',
    slot: 'clip',
    workspace_id: WS_FILM,
    time_point: 'time_point_0001',
    idempotency_key: 'film-clip-0001',
  });

  // Build time points where tp1 -> tp2 has a split sentence & dialogue in the same location
  const tps = [
    {
      time_point: 'time_point_0001',
      location: 'location_diner',
      verbatim: 'Julie sets the brass key on the counter and says, "Never open the vault',
      dialogue: [{ speaker: 'Julie', line: 'Never open the vault' }],
      cast: ['character_julie'],
    },
    {
      time_point: 'time_point_0002',
      location: 'location_diner',
      verbatim: 'unless the harbor bell rings twice."',
      dialogue: [{ speaker: 'Julie', line: 'unless the harbor bell rings twice.' }],
      cast: ['character_julie'],
    },
    {
      time_point: 'time_point_0003',
      location: 'location_street',
      verbatim: 'Rain lashes the cobblestones outside the diner.',
      dialogue: [],
      cast: ['character_julie', 'character_evan'],
    },
    {
      time_point: 'time_point_0004',
      location: 'location_harbor',
      verbatim: 'A searchlight sweeps across the dark water.',
      dialogue: [{ speaker: 'Evan', line: 'They found the boat.' }],
      cast: ['character_evan'],
    },
    {
      time_point: 'time_point_0005',
      location: 'location_harbor',
      verbatim: 'Julie steps onto the pier as the foghorn sounds.',
      dialogue: [],
      cast: ['character_julie'],
    },
  ];

  const planned = ok(await call('plan_trailer', {
    project_id: PROJECT,
    workspace_id: WS_TRAILER,
    target_seconds: 32,
    include_narration: true,
    time_points: tps,
  }));

  assert.ok(planned.picks.length >= 2);
  // Pick 1 starts at time_point_0001 which ends mid-sentence, so it MUST include time_point_0002 to complete the beat!
  assert.deepEqual(planned.picks[0].time_points, ['time_point_0001', 'time_point_0002']);
  assert.equal(planned.picks[0].role, 'hook');
  assert.equal(planned.next_action.tool, 'story_atom_workspace');
  assert.equal(planned.next_action.arguments.action, 'arrangement');

  // Narration script must exist and must not repeat forbidden dialogue words ("vault", "harbor", "bell", "rings", "twice", "boat")
  assert.ok(planned.narration_script.length > 0);
  for (const span of planned.narration_script) {
    const low = span.line.toLowerCase();
    for (const forbidden of ['vault', 'harbor', 'rings', 'twice', 'boat']) {
      assert.ok(!low.includes(forbidden), `narration "${span.line}" must not repeat on-screen dialogue word "${forbidden}"`);
    }
  }

  // Reuse candidates from WS_FILM should be discovered for time_point_0001
  assert.ok(planned.reuse_candidates.some(c => c.media_id === frame1 && c.source_workspace_id === WS_FILM && c.role === 'frame'));
  assert.ok(planned.reuse_candidates.some(c => c.media_id === clip1 && c.source_workspace_id === WS_FILM && c.role === 'clip'));

  // Import media into WS_TRAILER as an independent link copy
  const imported = ok(await call('import_workspace_media', {
    project_id: PROJECT,
    workspace_id: WS_TRAILER,
    source_workspace_id: WS_FILM,
    media_id: clip1,
    node: 'time_point_0001',
    role: 'clip',
    time_point: 'time_point_0001',
    idempotency_key: 'import-clip-0001',
  }));
  assert.equal(imported.workspace_id, WS_TRAILER);
  assert.equal(imported.source_workspace_id, WS_FILM);
  assert.equal(imported.media_id, clip1);

  // A refusal names itself: "retry or reconnect" would send an agent back to a call that can never work.
  const sameWorkspace = await call('import_workspace_media', {
    project_id: PROJECT,
    workspace_id: WS_FILM,
    source_workspace_id: WS_FILM,
    media_id: clip1,
    node: 'time_point_0001',
    role: 'clip',
    idempotency_key: 'import-same-workspace',
  });
  assert.match(JSON.stringify(sameWorkspace), /same_workspace_import_invalid/);

  // Verify both workspaces have independent link rows on time_point_0001
  const allLinks = (await media(s.db, 'node_links', { project_id: PROJECT, node: 'time_point_0001' })).links;
  const trailerClipLink = allLinks.find(l => l.workspace_id === WS_TRAILER && l.role === 'clip');
  const filmClipLink = allLinks.find(l => l.workspace_id === WS_FILM && l.role === 'clip');
  assert.ok(trailerClipLink && filmClipLink);
  assert.notEqual(trailerClipLink.link_id, filmClipLink.link_id, 'independent link rows per workspace');
  assert.equal(trailerClipLink.association_meta?.imported_from_workspace, WS_FILM);

  // Unlinking the clip in WS_FILM does NOT affect WS_TRAILER
  await media(s.db, 'node_unlink', { project_id: PROJECT, link_id: filmClipLink.link_id, idempotency_key: 'unlink-film-clip' });
  const afterUnlink = (await media(s.db, 'node_links', { project_id: PROJECT, node: 'time_point_0001' })).links;
  assert.ok(afterUnlink.some(l => l.link_id === trailerClipLink.link_id && l.is_current), 'trailer workspace link remains intact when film workspace recuts');
});

test('9-step trailer board-of-4 model and BOARD_UNDERFILLED / broken-beat / unexplained-jump wave guards', async t => {
  const { call } = await wired(t);
  const eightTps = Array.from({ length: 8 }, (_, i) => ({
    time_point: `time_point_007${i}`,
    location: i < 4 ? 'location_diner' : 'location_bar',
    verbatim: `Beat ${i} action in the scene.`,
    action: `Character performs beat ${i}.`,
    dialogue: i === 2 ? [{ speaker: 'Evan', line: 'Milo. The tap.' }] : [],
    cast: ['character_julie', 'character_evan'],
  }));

  const planned = ok(await call('plan_trailer', {
    project_id: PROJECT,
    workspace_id: WS_TRAILER,
    target_seconds: 60,
    include_narration: false,
    time_points: eightTps,
  }));
  assert.ok(planned.picks.length >= 1);
  assert.equal(planned.picks[0].time_points.length, 4, 'a pick in a >=4-TP scene expands to a full 4-cell board');
  assert.equal(planned.picks[0].cells_filled, '4/4');
  assert.ok(!planned.picks[0].reason.includes('32s'), 'pick reason never forces 32s per board');
  assert.ok(Number(planned.picks[0].duration_seconds) > 0 && planned.picks[0].duration_seconds < 32, 'board duration_seconds is sized to target_seconds, not locked to 32s');
  assert.ok(planned.brief && typeof planned.brief.spoiler_line === 'string');
  assert.ok(Array.isArray(planned.approval_table) && planned.approval_table.length === planned.picks.length);

  // Underfilled trailer board in a >= 4 TP scene is refused with BOARD_UNDERFILLED unless allow_underfilled: true
  assert.throws(
    () => inspectBoardManifest({
      node: 'time_point_0074',
      workspace_output: 'trailer',
      scene_time_points_count: 4,
      time_points: [
        { time_point: 'time_point_0074', action: 'Milo bumps the tap.' },
        { time_point: 'time_point_0076', action: 'Evan shuts the tap.' },
      ],
    }),
    err => err.message === 'BOARD_UNDERFILLED' && err.details?.cells_filled === 2
  );

  // With allow_underfilled: true, it passes and reports arrangement_preview + board_warnings for skipped & non-adjacent cells
  const manifest = inspectBoardManifest({
    node: 'time_point_0074',
    workspace_output: 'trailer',
    scene_time_points_count: 4,
    allow_underfilled: true,
    skipped: [{ time_point: 'time_point_0075', action: 'Evan grabs a stack of napkins.' }],
    non_adjacent_cells: [{ from: 'time_point_0074', to: 'time_point_0076', gap: 1 }],
    cut_from: { time_point: 'time_point_0002' },
    time_points: [
      { time_point: 'time_point_0074', action: 'Milo bumps the tap.' },
      { time_point: 'time_point_0076', action: 'Evan shuts the tap.' },
    ],
  });
  assert.equal(manifest.arrangement_preview?.cells_filled, '2/4');
  assert.ok(manifest.board_warnings?.broken_beat_warning?.some(w => w.includes('time_point_0075')));
  assert.ok(manifest.board_warnings?.unexplained_jump_warning?.some(w => w.includes('time_point_0074 -> time_point_0076')));
  const { sa, call: call2 } = await wired(t);
  const mkWindow = (start, loc, beatText, speaker, line) => Array.from({ length: 4 }, (_, i) => {
    const id = `time_point_${String(start + i).padStart(4, '0')}`;
    return { id, order: start + i, place: loc, clean_text: `${beatText} (cell ${i + 1}).`, resolved_action: `${beatText} (cell ${i + 1}).`, dialogue: i === 1 && line ? [{ speaker, line }] : [], cast: ['character_evan', 'character_june'] };
  });
  sa.state.storyMaps.set(PROJECT, {
    project_id: PROJECT,
    total_time_points: 1069,
    spoiler_line: { cutoff_index: 801, before_time_point: 'time_point_0802' },
    time_points: [
      ...mkWindow(100, 'location_station', 'Evan arrives at the station.', 'Evan', 'First call of the shift.'),
      ...mkWindow(398, 'location_evan_apt', 'Evan and June in the apartment.', 'Evan', 'Sour cherry. And black pepper?'),
      ...mkWindow(470, 'location_bar', 'June taps the tin twice on the bar.', 'June', 'Sour cherry. Black pepper.'),
      ...mkWindow(560, 'location_side_street', 'Traffic stop on the side street.', 'June', 'Keep your hands on the wheel.'),
      ...mkWindow(1064, 'location_evidence_room', 'Stinger in the evidence locker.', 'Evan', 'The tin was never logged.'),
    ],
  });
  const run1 = ok(await call2('plan_trailer', { project_id: PROJECT, workspace_id: WS_TRAILER, target_seconds: 60, include_narration: false }));
  assert.equal(run1.brief.spoiler_line, 'time_point_0802');
  assert.equal(run1.picks.length, 4);
  assert.equal(run1.estimated_seconds, 60);
  for (const p of run1.picks) {
    assert.equal(p.time_points.length, 4);
    assert.equal(p.duration_seconds, 15);
    assert.ok(p.location);
    assert.ok(p.beat && !p.beat.endsWith(' beat'));
    const nums = p.time_points.map(id => Number(id.replace('time_point_', '')));
    assert.deepEqual(nums, [nums[0], nums[0] + 1, nums[0] + 2, nums[0] + 3]);
    assert.ok(nums.every(n => n < 802));
  }
  const curated16 = [398, 399, 400, 401, 470, 471, 472, 473, 560, 561, 562, 563, 1064, 1065, 1066, 1067].map(n => ({ time_point: `time_point_${String(n).padStart(4, '0')}` }));
  const run2 = ok(await call2('plan_trailer', { project_id: PROJECT, workspace_id: WS_TRAILER, target_seconds: 60, include_narration: false, time_points: curated16 }));
  assert.equal(run2.brief.spoiler_line, 'time_point_0802');
  assert.equal(run2.picks.length, 4);
  assert.deepEqual(run2.picks.map(p => p.time_points), [
    ['time_point_0398', 'time_point_0399', 'time_point_0400', 'time_point_0401'],
    ['time_point_0470', 'time_point_0471', 'time_point_0472', 'time_point_0473'],
    ['time_point_0560', 'time_point_0561', 'time_point_0562', 'time_point_0563'],
    ['time_point_1064', 'time_point_1065', 'time_point_1066', 'time_point_1067'],
  ]);
  assert.deepEqual(run2.picks.map(p => p.duration_seconds), [15, 15, 15, 15]);
  assert.equal(run2.estimated_seconds, 60);
});
