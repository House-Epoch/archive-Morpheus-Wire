// FINAL reference-run summary (counts and lookups only): front + back time and cost per script, the five-check lookups on the final graph.
//   node src-back/final.mjs  -> runs-back/FINAL/metrics.json
import fs from 'node:fs';
import path from 'node:path';
import { ROOT } from './lib.mjs';

const rd = (...p) => JSON.parse(fs.readFileSync(path.join(ROOT, ...p), 'utf8'));
const frontOf = (...runs) => {   // the front waves that produced the base (exodus-r3 = exodus-r2's W0 + W1 with a W2 re-run)
  const w = {}; for (const r of runs) for (const [k, v] of Object.entries(rd('runs', 'pipeline', r, 'metrics.json').waves)) w[k] = v;
  return { runs, cost_usd: +Object.values(w).reduce((a, x) => a + (x.cost_usd ?? 0), 0).toFixed(4), wall_s: Math.round(['w0', 'w1', 'w2'].reduce((a, k) => a + (w[k]?.wall_ms ?? 0), 0) / 1000) };
};
const out = { scripts: {} };
for (const [name, run, front] of [['julie', 'julie-final', frontOf('julie-r11')], ['exodus', 'exodus-final', frontOf('exodus-r2', 'exodus-r3')]]) {
  const m = rd('runs-back', 'pipeline', run, 'metrics.json');
  const W = m.waves, wall = k => Math.round((W[k]?.wall_ms ?? 0) / 1000);
  // W3's three sub-waves run side by side: the wave's wall time is the longest of them
  const back = { cost_usd: m.total.cost_usd, calls: m.total.calls, failed: m.total.failed, cached_share: m.total.cached_share,
    wall_s: { w3: Math.max(wall('w3_entity'), wall('w3_prop'), wall('w3_building')), w4: wall('w4_l5'), w4b: wall('w4b_l6'), w5: wall('w5_staging') } };
  back.wall_s.total = Object.values(back.wall_s).reduce((a, x) => a + x, 0);
  const g = rd('runs-back', 'pipeline', run, 'graph-back.json');
  const ch = g.nodes.filter(n => n.kind === 'characters'), lo = g.nodes.filter(n => n.kind === 'locations');
  const look = re => ch.filter(n => re.test(n.fields.name) || re.test(n.id)).map(n => `${n.id} | ${n.fields.name} | persona_of ${n.fields.persona_of ?? '-'} | ${n.tp_count} tps ${n.time_points.slice(0, 60)}`);
  const place = re => lo.filter(n => re.test(n.fields.name)).map(n => `${n.id} | ${n.fields.name} | parent ${n.fields.parent ?? '-'} | ${n.tp_count} tps ${n.time_points.slice(0, 50)}`);
  out.scripts[name] = { reference_run: run, base: m.base, front, back, total: { cost_usd: +(front.cost_usd + back.cost_usd).toFixed(4), wall_s: front.wall_s + back.wall_s.total },
    ...(name === 'julie' ? { five_check_lookups: { customers: look(/customer/i), husbands: look(/husband|couple/i), julie_reed_june: look(/julie|reed|june/i), bar: place(/last light/i), record_shop: place(/record|second chance/i) } } : {}) };
}
fs.mkdirSync(path.join(ROOT, 'runs-back', 'FINAL'), { recursive: true });
fs.writeFileSync(path.join(ROOT, 'runs-back', 'FINAL', 'metrics.json'), JSON.stringify(out, null, 1));
console.log(JSON.stringify(out, null, 1));
