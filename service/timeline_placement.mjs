// 03 §2: stable IDs and verbatim source; 10 slot 5 PLACE: move new moments relative to existing ones.
// This module never changes source, spans, source ordinal, or workspace order.
import { isTimePointId } from './level_contract.mjs';
import { createStorage, submissionHash } from './storage.mjs';

const plain=value=>value!==null && typeof value==='object' && !Array.isArray(value);
const fail=code=>{ throw Object.assign(new Error(code),{code}); };
const list=value=>Array.isArray(value) && value.every(isTimePointId) && new Set(value).size===value.length;

export function buildTimelineOrder({expected_time_point_order:expected,placements,source_time_point_ids:source}) {
 if (!list(expected) || !list(source) || source.some(id=>!expected.includes(id)) || !Array.isArray(placements)) fail('INVALID_TIMELINE_PLACEMENT');
 const sourceSet=new Set(source),moved=new Set(),before=new Map(),after=new Map(),end=[];
 for (const item of placements) {
  if (!plain(item) || Object.keys(item).some(key=>!['time_point_id','before','after'].includes(key)) ||
      !sourceSet.has(item.time_point_id) || moved.has(item.time_point_id) || ('before' in item && 'after' in item)) fail('INVALID_TIMELINE_PLACEMENT');
  moved.add(item.time_point_id);
  const relation='before' in item?'before':'after' in item?'after':null;
  if (!relation) { end.push(item.time_point_id);continue; }
  const anchor=item[relation];
  if (!expected.includes(anchor) || sourceSet.has(anchor)) fail('INVALID_TIMELINE_ANCHOR');
  const groups=relation==='before'?before:after;
  if (!groups.has(anchor)) groups.set(anchor,[]);
  groups.get(anchor).push(item.time_point_id);
 }
 const rank=new Map(source.map((id,index)=>[id,index]));
 const ordered=ids=>[...ids].sort((a,b)=>rank.get(a)-rank.get(b));
 const result=[];
 for (const id of expected) if (!moved.has(id)) result.push(...ordered(before.get(id)||[]),id,...ordered(after.get(id)||[]));
 result.push(...ordered(end));
 return result;
}

// Forms may embed this entire object; only rows[].fields.position/anchor are writable text.
export function issueTimelinePlacement({time_points,source_id}) {
 if (!Array.isArray(time_points)) fail('INVALID_TIMELINE_SNAPSHOT');
 const points=[...time_points].sort((a,b)=>a.timeline_order-b.timeline_order||a.id.localeCompare(b.id));
 const source=points.filter(point=>point.source_id===source_id).sort((a,b)=>a.source_ordinal-b.source_ordinal||a.id.localeCompare(b.id));
 if (typeof source_id!=='string' || !source.length) fail('UNKNOWN_TIMELINE_SOURCE');
 const expected=points.map(point=>point.id),sourceIds=source.map(point=>point.id);
 buildTimelineOrder({expected_time_point_order:expected,source_time_point_ids:sourceIds,placements:[]});
 return {
  expected_time_point_order:expected,source_time_point_ids:sourceIds,
  glossary:{position:'Select before, after, or end; leave both fields blank to keep this moment in place.',anchor:'Select an existing moment from the preloaded choices for before or after.'},
  position_choices:['before','after','end'],
  anchor_choices:points.filter(point=>point.source_id!==source_id).map((point,index)=>({label:'Moment '+String(index+1).padStart(4,'0'),time_point_id:point.id,source_text:point.text})),
  rows:source.map((point,index)=>({entry_id:'timeline_placement_'+String(index+1).padStart(4,'0'),time_point_id:point.id,source_text:point.text,fields:{position:'',anchor:''}})),
 };
}

export function compileTimelinePlacement({issued,filled}) {
 if (!plain(issued) || !plain(filled) || !Array.isArray(filled.rows) || !Array.isArray(issued.rows) || filled.rows.length!==issued.rows.length) fail('TIMELINE_FORM_CHANGED');
 const immutable=structuredClone(filled);
 for (const row of immutable.rows) {
  if (!plain(row.fields) || typeof row.fields.position!=='string' || typeof row.fields.anchor!=='string') fail('TIMELINE_FORM_CHANGED');
  row.fields.position='';row.fields.anchor='';
 }
 if (submissionHash(immutable)!==submissionHash(issued)) fail('TIMELINE_FORM_CHANGED');
 const placements=[];
 for (let index=0;index<filled.rows.length;index++) {
  const {position,anchor}=filled.rows[index].fields;
  if (!position && !anchor) continue;
  if (!issued.position_choices.includes(position)) fail('INVALID_TIMELINE_PLACEMENT');
  const item={time_point_id:issued.rows[index].time_point_id};
  if (position==='end') { if (anchor) fail('INVALID_TIMELINE_ANCHOR'); }
  else {
   const choices=issued.anchor_choices.filter(choice=>choice.label===anchor);
   if (choices.length!==1) fail('INVALID_TIMELINE_ANCHOR');
   item[position]=choices[0].time_point_id;
  }
  placements.push(item);
 }
 const result={placements,expected_time_point_order:[...issued.expected_time_point_order]};
 buildTimelineOrder({...result,source_time_point_ids:issued.source_time_point_ids});
 return result;
}

// The base adapter stays unchanged. A fresh per-call interceptor keeps concurrent submissions isolated.
export function createTimelineStorage({rpc}) {
 const base=createStorage({rpc});
 return Object.freeze({...base,async commitForm(args) {
  if (args.placements===undefined || (Array.isArray(args.placements) && args.placements.length===0)) return base.commitForm(args);
  const placements=structuredClone(args.placements),expected=structuredClone(args.expected_time_point_order);
  const run=await base.readRun(args);
  let order;
  try {
   const source=run.time_points.filter(point=>point.source_id===run.source_id).sort((a,b)=>a.source_ordinal-b.source_ordinal||a.id.localeCompare(b.id));
   order=buildTimelineOrder({placements,expected_time_point_order:expected,source_time_point_ids:source.map(point=>point.id)});
  } catch (problem) {
   await base.raiseFlag({...args,flag:{id:'flag_timeline_placement_'+args.run_id+'_'+args.expected_run_version,source:'system',kind:'invalid_timeline_placement',target:args.run_id,message:problem.code||'INVALID_TIMELINE_PLACEMENT'}});
   throw problem;
  }
  const scopedRpc=(name,body)=>name==='sa_commit_form'
   ? rpc('sa_commit_form_with_timeline',{...body,p_hash:submissionHash({form_hash:body.p_hash,placements,expected_time_point_order:expected,order}),p_placements:placements,p_expected_order:expected,p_order:order})
   : rpc(name,body);
  try { return await createStorage({rpc:scopedRpc}).commitForm(args); }
  catch (problem) {
   if (!problem.details?.rejected && !problem.details?.flags) {
    await base.raiseFlag({...args,flag:{id:'flag_timeline_failure_'+args.run_id+'_'+args.expected_run_version,source:'system',kind:'timeline_failure',target:args.run_id,message:'The timeline placement could not be committed. No form changes were accepted.'}});
   }
   throw problem;
  }
 }});
}
