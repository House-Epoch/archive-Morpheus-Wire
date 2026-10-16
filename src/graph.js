export const LEVELS = Object.freeze({1:['time','genre','theme'],2:['setting','era','principles','tone'],3:['world','culture','existence','advancements','events','ambience'],4:['characters','locations','props','factions','narratives'],5:['goals','conflicts','arcs','plot','perspective','wardrobe','relationships'],6:['color','media_style','sound','progression','movement','dialogue']});
export const EDGE_TYPES = new Set(['requires','influences','participates_in','occurs_at','causes','knows_at','revealed_at','expresses']);
export const typeLevel = type => Object.entries(LEVELS).find(([,types])=>types.includes(type))?.[0] ?? null;
export function validateNode(node) {
 if (!node || typeof node !== 'object' || typeof node.id!=='string' || !node.id.trim() || typeof node.project_id!=='string' || !node.project_id.trim()) return {ok:false,error:'INVALID_IDENTITY'};
 if (String(node.level)!==typeLevel(node.type)) return {ok:false,error:'INVALID_LEVEL_TYPE'};
 if (!['genre','theme'].includes(node.type) && !(typeof node.time_ref==='string' && node.time_ref.trim()) && node.time_status!=='unresolved') return {ok:false,error:'TIME_REFERENCE_REQUIRED'};
 return {ok:true};
}
export function validateEdge(edge) {
 if (!edge || !EDGE_TYPES.has(edge.type) || typeof edge.source_id!=='string' || !edge.source_id.trim() || typeof edge.target_id!=='string' || !edge.target_id.trim()) return {ok:false,error:'INVALID_EDGE'};
 if (edge.source_id===edge.target_id && edge.type==='requires') return {ok:false,error:'SELF_DEPENDENCY'};
 return {ok:true};
}
export function traverse(graph,startId,{depth=3,limit=100,types=null}={}) {
 if(!Number.isInteger(depth)||depth<0||depth>12||!Number.isInteger(limit)||limit<1||limit>1000) throw new Error('INVALID_TRAVERSAL_LIMITS');
 const nodes=new Map(graph.nodes.map(n=>[n.id,n]));
 if(!nodes.has(startId)) return {nodes:[],edges:[],complete:true,missing:[startId]};
 const adjacency=new Map([...nodes.keys()].map(id=>[id,[]]));
 for(const edge of graph.edges){
  if(types && !types.includes(edge.type)) continue;
  adjacency.get(edge.source_id)?.push(edge);
  if(edge.target_id!==edge.source_id) adjacency.get(edge.target_id)?.push(edge);
 }
 const visited=new Set([startId]),queue=[[startId,0]],edges=[],edgeSeen=new Set(),missing=new Set();
 let complete=true,position=0;
 while(position<queue.length){
  const [id,d]=queue[position++];
  if(d>=depth) continue;
  for(const edge of adjacency.get(id)||[]){
   const other=edge.source_id===id?edge.target_id:edge.source_id;
   if(!nodes.has(other)){missing.add(other);complete=false;continue;}
   if(!visited.has(other)&&visited.size>=limit){complete=false;continue;}
   const key=edge.id??[edge.source_id,edge.target_id,edge.type].join('|');
   if(!edgeSeen.has(key)){edgeSeen.add(key);edges.push(edge);}
   if(!visited.has(other)){visited.add(other);queue.push([other,d+1]);}
  }
 }
 return {nodes:[...visited].map(id=>nodes.get(id)),edges,complete,missing:[...missing]};
}
