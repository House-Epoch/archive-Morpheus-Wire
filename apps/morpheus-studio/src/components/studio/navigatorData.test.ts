import {describe,expect,it} from 'vitest';
import {layoutGraph,type GraphNode,type Position} from './navigatorData';

describe('dense real-sized story layout',()=>{
  it('places 1500 nodes without collisions and preserves their positions on readback',()=>{
    // Synthetic test-only load, comparable to the live Orchid graph plus timepoints.
    const nodes:GraphNode[]=Array.from({length:1500},(_,i)=>({id:`node_${i}`,kind:'characters'}));
    const edges=nodes.slice(1).map(n=>({parent_id:'node_0',child_id:n.id}));
    const sizes=new Map<string,{width:number;height:number}>();
    const result=layoutGraph(nodes,edges,new Map<string,Position>(),750,sizes);
    expect(result.size).toBe(1500);
    const values=[...result.values()];
    for(let i=0;i<values.length;i++)for(let j=i+1;j<values.length;j++){
      const a=values[i],b=values[j];
      if(Math.abs(a.y-b.y)<142)expect(Math.abs(a.x-b.x)).toBeGreaterThanOrEqual(136);
    }
    const again=layoutGraph(nodes,edges,result,750,sizes);
    for(const [id,p] of result){expect(again.get(id)?.x).toBe(p.x);expect(again.get(id)?.y).toBe(p.y);}
  },5000);
});
