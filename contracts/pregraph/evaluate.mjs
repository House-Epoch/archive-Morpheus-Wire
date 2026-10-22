// Pure evaluation of the frozen pregraph semantics; never opens a project store.
import {readFileSync} from 'node:fs';
import * as S from './schema_mode.mjs';
const fail = message => { throw new Error(message); };
const q=JSON.parse(readFileSync(0,'utf8'));
try {
  if(q.op==='prompt') {
    process.stdout.write(JSON.stringify({text:q.stage==='A'?S.INSTR:S.INSTR_B}));
  } else {
    const g={};
    for(const point of q.points) {
      const a=point.answer;
      if(!a || !Array.isArray(a.nodes) || !Array.isArray(a.edges)) fail('nodes and edges arrays required');
      const ids=new Set(a.nodes.map(n=>n.id));
      if(ids.size!==a.nodes.length) fail('duplicate node ID');
      for(const n of a.nodes) {
        if(!S.CORE.includes(n.type)||S.normId(n.type,n.id,n.label)!==n.id||!n.label?.trim()) fail('invalid temporal node');
        if(!Array.isArray(n.at)||n.at.length!==1||n.at[0]!==point.id) fail('wrong point evidence');
      }
      if(a.nodes.filter(n=>n.type==='location').length!==1) fail('exactly one location required');
      for(const e of a.edges) {
        if(!ids.has(e.from)||!ids.has(e.to)) fail('unknown edge endpoint');
        if(!['spoken_by','done_by','held_by','involves','positioned_at'].includes(e.relation)) fail('invalid temporal relation');
        const from=a.nodes.find(n=>n.id===e.from).type,to=a.nodes.find(n=>n.id===e.to).type;
        const rules={spoken_by:[['dialogue'],['character']],done_by:[['action'],['character','prop','location']],held_by:[['prop'],['character']],involves:[['action'],['prop','character','location']],positioned_at:[['character'],['location']]};
        if(!rules[e.relation][0].includes(from)||!rules[e.relation][1].includes(to))fail('invalid relation endpoint types');
      }
      const accepted=S.absorb(g,{job:'A_point'},[point.id],a);
      if(accepted.rejected||accepted.bad) fail(accepted.rejected||'invalid nodes');
      // absorb de-duplicates edges across points; restore all temporal evidence.
      for(const edge of a.edges) {
        const stored=g.layers.A.edges.find(e=>e.from===edge.from&&e.to===edge.to&&e.relation===edge.relation);
        stored.evidence=[...new Set([...(stored.evidence||[]),point.id])];
        if(edge.position) (stored.positions||=[]).push({at:point.id,position:edge.position});
      }
    }
    if(q.op==='validate') process.stdout.write(JSON.stringify({accepted:true}));
    else if(q.op==='alignment') {
      process.stdout.write(JSON.stringify({graph:S.bJob(g,{tps:q.points},{from:0,to:q.points.length-1}),instructions:S.INSTR_B}));
    } else {
      if(!q.answer||!['merges','inside','splits','speakers'].every(k=>Array.isArray(q.answer[k]))) fail('all cleanup arrays required');
      const accepted=S.absorbB(g,{job:'B_window'},q.points.map(p=>p.id),q.answer);
      if(accepted.rejected||accepted.refused) fail(accepted.rejected||'unsupported cleanup references/evidence');
      // The frozen view fails to canonicalize props although absorbB accepts prop
      // merges. Project through canon for every entity here; retain the frozen file.
      const c=S.canon(g), merged=new Map();
      for(const n of [...Object.values(g.layers.A.nodes),...Object.values(g.layers.B.nodes)]) {
        const id=c(n.id), base=g.layers.A.nodes[id]||n;
        const old=merged.get(id);
        const fields={...base,...old?.fields,at:[...new Set([...(old?.fields.at||[]),...n.at])],aliases:[...new Set([...(old?.fields.aliases||[]),n.id])],observations:[...(old?.fields.observations||[]),n]};
        fields.details={...old?.fields.details};
        for(const [tp,details] of Object.entries(n.details||{})) fields.details[tp]=[...new Set([...(fields.details[tp]||[]),...details])];
        fields.state={...old?.fields.state,...n.state};
        fields.members=[...new Set([...(old?.fields.members||[]),...(n.members||[])])];
        fields.merge_evidence=g.layers.B.merges.filter(m=>c(m.into)===id);
        merged.set(id,{id,type:n.type,label:base.label,fields});
      }
      const edges=new Map();
      const temporalEdges=g.layers.A.edges.flatMap(e=>(e.evidence||[e.at]).map(tp=>({...e,position:e.positions?.find(p=>p.at===tp)?.position,evidence:[tp]})));
      for(const e of [...temporalEdges,...g.layers.B.edges]) {
        const from=c(e.from),to=c(e.to);
        if(!merged.has(from)||!merged.has(to)) fail('dangling canonical relation');
        if(from!==to) {
          const key=`${from}|${to}|${e.relation}|${e.position||''}`;
          const prev=edges.get(key);
          edges.set(key,{from,to,relation:e.relation,evidence:[...new Set([...(prev?.evidence||[]),...(e.evidence||[e.at])])],...(e.position?{position:e.position}:{})});
        }
      }
      const parents=new Map();
      for(const e of edges.values()) if(e.relation==='inside') {
        if(parents.has(e.from)&&parents.get(e.from)!==e.to) fail('multiple location parents');
        parents.set(e.from,e.to);
      }
      for(const id of parents.keys()) {let cur=id;const seen=new Set();while(parents.has(cur)){if(seen.has(cur))fail('location containment cycle');seen.add(cur);cur=parents.get(cur);}}
      const nodes=[...merged.values()];
      for(const p of q.points) nodes.push({id:p.id,type:'time_point',fields:{text:p.text,order:q.points.indexOf(p)+1}});
      for(const n of merged.values()) for(const at of n.fields.at) edges.set(`${n.id}|${at}|present_at`,{from:n.id,to:at,relation:'present_at'});
      process.stdout.write(JSON.stringify({nodes,edges:[...edges.values()],cleanup:accepted}));
    }
  }
} catch(e) {process.stderr.write(e.message);process.exitCode=1;}
