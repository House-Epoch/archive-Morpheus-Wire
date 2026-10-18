// First real Testbed session: drives the engine directly (same code path the MCP tools call).
import { Testbed } from '../src/testbed/engine.js';
const tb = new Testbed(), pause = ms => new Promise(r => setTimeout(r, ms));
const out = []; const say = (...a) => { const l = a.join(' '); out.push(l); console.log(l); };
let id;
try {
  const o = await tb.open({ name: 'Testbed first session', purpose: 'Can the Testbed open a fresh project in a visible window, steer the Graph Navigator through a standard sweep, and capture state, screenshots and notes end to end?' });
  id = o.session_id; const T = o.state.navigator.totals;
  say('OPEN', id, 'project', o.project, 'totals', JSON.stringify(T));
  await tb.note(id, { kind: 'decision', text: `Harness smoke test on a fresh project built from the benchmark screenplay. No pipeline benchmark is run: this session tests the testbed itself, so no run record will be written.` });
  await tb.note(id, { kind: T.nodes ? 'observation' : 'anomaly', text: `Project built: ${T.nodes} nodes, ${T.edges} edges across ${T.timepoints} time points. Opening window ${o.state.navigator.window.lo}–${o.state.navigator.window.hi}, ${o.state.navigator.inScope} nodes in scope.` });
  await pause(2500); await tb.screenshot(id, { target: 'full', label: 'baseline' });

  await tb.note(id, { kind: 'decision', text: 'Step 1: narrow the time window to the first 3 points to check that scoping removes nodes outside the window.' });
  let r = (await tb.steer(id, 'set_window', { center: 0, span: 3 })).result.navigator;
  say('WINDOW', JSON.stringify(r.window), 'inScope', r.inScope, JSON.stringify(r.byType));
  await tb.note(id, { kind: 'observation', text: `Window ${r.window.lo}–${r.window.hi} of ${r.window.of}: ${r.inScope} nodes in scope (${Object.entries(r.byType).map(([k, v]) => `${k} ${v}`).join(', ')}). Heaviest: ${r.heaviest.slice(0, 3).map(h => `${h.label} (${h.weight})`).join(', ')}.` });
  await pause(2000); await tb.screenshot(id, { target: 'graph', label: 'window-0-3' });

  const nodes = (await tb.steer(id, 'list_nodes', {})).result;
  say('LIST_NODES', nodes.length, 'sample ids', nodes.slice(0, 5).map(n => n.id).join(' | '));
  const h = r.heaviest[0];
  await tb.note(id, { kind: 'decision', text: `Step 2: select the heaviest node in scope, ${h.label} (${h.id}, weight ${h.weight}), to check selection and neighbour counting.` });
  r = (await tb.steer(id, 'select', { node_id: h.id })).result;
  say('SELECT ok', r.ok, JSON.stringify(r.navigator.selected));
  await tb.note(id, { kind: r.ok ? 'observation' : 'anomaly', text: r.ok ? `Selected ${r.navigator.selected.label}: ${r.navigator.selected.neighbours} neighbours in the current window, against a weight of ${h.weight}.${r.navigator.selected.neighbours !== h.weight ? ' These differ; weight and neighbour count may be measuring different things.' : ' Weight equals neighbour count, as expected.'}` : `Selecting ${h.id} returned ok:false although it was listed as in scope.` });
  await pause(2000); await tb.screenshot(id, { target: 'graph', label: 'selected-heaviest' });

  await tb.note(id, { kind: 'decision', text: 'Step 3: switch to radial mode (time points hidden) to check centre gravity by connection weight.' });
  r = (await tb.steer(id, 'radial', { on: true })).result.navigator;
  await tb.note(id, { kind: r.mode === 'radial' ? 'observation' : 'anomaly', text: `Mode is now ${r.mode}; ${r.inScope} nodes in scope; settled=${r.settled}.` });
  await pause(2500); await tb.screenshot(id, { target: 'graph', label: 'radial' });
  await tb.steer(id, 'radial', { on: false }); await tb.steer(id, 'select', { node_id: null });

  for (const [c, tag] of [[Math.floor((T.timepoints - 1) / 2), 'middle'], [T.timepoints - 1, 'end']]) {
    r = (await tb.steer(id, 'set_window', { center: c, span: 3 })).result.navigator;
    await tb.note(id, { kind: 'observation', text: `${tag} of the script, window ${r.window.lo}–${r.window.hi}: ${r.inScope} nodes in scope; heaviest ${r.heaviest[0]?.label ?? 'none'} (${r.heaviest[0]?.weight ?? 0}).` });
    await pause(1800); await tb.screenshot(id, { target: 'graph', label: `window-${tag}` });
  }

  await tb.note(id, { kind: 'decision', text: 'Step 5: open the Analytics panel to check it reads the latest run record.' });
  await tb.steer(id, 'live_analytics', { on: true }); await pause(1500);
  const tel = await tb.telemetry(id);
  say('TELEMETRY', JSON.stringify(tel.runs), 'errors', tel.session.errors);
  await tb.note(id, { kind: 'observation', text: `Analytics open. ${tel.runs.count} valid run records on file, ${tel.runs.rejected?.length ?? 0} rejected; latest ${tel.runs.latest?.label ?? 'none'} → ${tel.runs.latest?.verdict?.v ?? 'n/a'}.` });
  await tb.screenshot(id, { target: 'panel', label: 'analytics' });
  const ev = tb.events(id).events, errs = ev.filter(e => e.type.startsWith('browser_'));
  for (const e of errs.slice(0, 5)) await tb.note(id, { kind: 'anomaly', text: `Browser ${e.type.replace('browser_', '')} during the session: ${e.text}` });
  say('BROWSER ISSUES', errs.length, errs.slice(0, 5).map(e => e.text).join(' || '));
  await tb.note(id, { kind: 'doubt', text: 'This session proves the harness can drive and observe the app, not that the graph is correct. Graph correctness still needs the answer key (Q004).' });
  await pause(3000);
  const c = await tb.close(id, { summary: `Harness smoke test: fresh project (${T.nodes} nodes, ${T.edges} edges, ${T.timepoints} time points) opened in a visible window and driven through window scoping, selection, radial mode, a start/middle/end sweep and Analytics, with ${errs.length} browser errors/warnings. No run record written by design.` });
  say('CLOSE', JSON.stringify(c));
} catch (e) { say('FAILED', e.stack || e); if (id) await tb.close(id, { summary: 'Aborted: ' + String(e.message || e) }).catch(() => {}); await tb.shutdown(); }
process.exit(0);
