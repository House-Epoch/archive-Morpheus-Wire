import {test} from 'node:test';
import assert from 'node:assert/strict';
import {resolveMomentAppearances,resolveBlockAppearances} from '../src/core/execution/temporal-appearance.js';
const vault={nodes:[
{cid:'span_main',type:'span',fields:{root:true}},
{cid:'point_0001',type:'point',fields:{during:['span_main']}},
{cid:'point_0002',type:'point',fields:{during:['span_main']}},
{cid:'character_julie',type:'character',fields:{at:['point_0001','point_0002']}},
{cid:'wardrobe_julie_day',type:'wardrobe',fields:{depends_on:['character_julie'],at:['point_0001']}},
{cid:'wardrobe_julie_night',type:'wardrobe',fields:{depends_on:['character_julie'],at:['point_0002']}}
],edges:[]};
test('state at selected time supersedes neutral base',()=>{
 const one=resolveMomentAppearances(vault,'point_0001');
 assert.equal(one.cast[0].appearance,'wardrobe_julie_day');
 assert.equal(one.cast[0].ambiguous,false);
 const two=resolveMomentAppearances(vault,'point_0002');
 assert.equal(two.cast[0].appearance,'wardrobe_julie_night');
});
test('block gathers changes per point rather than first wardrobe',()=>{
 const block=resolveBlockAppearances(vault,['point_0001','point_0002']);
 assert.deepEqual(block.cast[0].appearances,['wardrobe_julie_day','wardrobe_julie_night']);
});
test('missing wardrobe is not invented and overlapping competing states are flagged',()=>{
 const missing={...vault,nodes:vault.nodes.filter(n=>n.cid!=='wardrobe_julie_day')};
 assert.equal(resolveMomentAppearances(missing,'point_0001').cast[0].appearance,null);
 const conflict={...vault,nodes:[...vault.nodes,{cid:'wardrobe_julie_alt',type:'wardrobe',fields:{depends_on:['character_julie'],at:['point_0001']}}]};
 assert.equal(resolveMomentAppearances(conflict,'point_0001').cast[0].ambiguous,true);
 assert.equal(resolveMomentAppearances(conflict,'point_0001').cast[0].appearance,null);
});
