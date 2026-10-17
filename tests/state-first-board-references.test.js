import { test } from 'node:test';
import assert from 'node:assert/strict';
import { resolveMomentAppearances, resolveBlockAppearances } from '../src/core/execution/temporal-appearance.js';
import { boardScene, ingredients, planningView } from '../src/core/execution/plates.js';

const media = (asset_id, plate, slug) => ({ asset_id, role: 'reference', plate, ...(slug ? { slug } : {}), current: true });
function fixture(withOldState = true) {
  const nodes = [
    { cid:'span_main', type:'span', fields:{ root:true } },
    { cid:'point_0001', type:'point', fields:{during:['span_main']} },
    { cid:'point_0002', type:'point', fields:{during:['span_main']} },
    { cid:'character_julie', type:'character', body:'Julie',
      fields:{at:['point_0001','point_0002'],ages:[{slug:'young',age:25,at:['point_0001']},{slug:'elder',age:75,at:['point_0002']}]},
      media:[media('identity','base'),media('young-age','age','young'),media('elder-age','age','elder')] },
    { cid:'wardrobe_julie_red',type:'wardrobe',body:'Red dress',
      fields:{at:['point_0001'],depends_on:['character_julie'],age:'young'},media:[media('red-approved','tagged')] },
    ...(withOldState ? [{ cid:'wardrobe_julie_old',type:'wardrobe',body:'Grey coat',
      fields:{at:['point_0002'],depends_on:['character_julie'],age:'elder'},media:[media('grey-approved','tagged')] }] : []),
  ];
  return { nodes, edges:[],levels:[],skeleton:'vault-v1' };
}
test('Julie at 25 and 75 selects only the dressed state valid at each moment', () => {
  const vault=fixture();
  const first=resolveMomentAppearances(vault,'point_0001').cast[0];
  const second=resolveMomentAppearances(vault,'point_0002').cast[0];
  assert.equal(first.appearance,'wardrobe_julie_red'); assert.equal(first.age_slug,'young');
  assert.equal(second.appearance,'wardrobe_julie_old'); assert.equal(second.age_slug,'elder');
  assert.equal(first.ambiguous,false); assert.equal(second.ambiguous,false);
  const view=planningView(vault);
  const scene=boardScene(view,{cids:['point_0001','point_0002']});
  const result=ingredients(view,scene);
  assert.deepEqual(result.sheets[0].rows[0].plates.map(p=>p.asset_id),['red-approved','grey-approved']);
  assert.deepEqual(result.missing.filter(x=>x.includes('Julie')||x.includes('julie')),[]);
});
test('missing dressed state is recoverable and identity plate is never a substitute', () => {
  const vault=fixture(false);
  const view=planningView(vault);
  const ing=ingredients(view,boardScene(view,{cids:['point_0001','point_0002']}));
  assert.ok(ing.missing.some(x=>x.includes('needs a dressed wardrobe state at point_0002')));
  assert.ok(!ing.sheets[0].rows[0].plates.some(p=>p.asset_id==='identity'));
});
