import {z} from 'zod';
import * as THREE from 'three';
import {SPATIAL_VERSION,SceneDraftSchema,type SceneDraft,type SceneNode} from './contracts.js';

/**
 * Astra's staging language: semantic operations over known things. The runtime resolves them to
 * transforms against the location blockout; Astra never emits raw coordinates for the camera.
 * All shapes are structured-output friendly (no tuples, no optional fields).
 */
const finite=z.number().finite();
const key=z.string().min(1).max(64);
export const StagingPlacementSchema=z.object({
 subject_key:key,
 anchor_kind:z.enum(['area','landmark','subject','world']),anchor_key:z.string().max(64),
 offset_right_m:finite.min(-50).max(50),offset_forward_m:finite.min(-50).max(50),
 facing:z.enum(['toward_anchor','away_from_anchor','toward_subject','toward_camera','fixed']),facing_key:z.string().max(64),facing_degrees:finite.min(-180).max(180),
 posture:z.enum(['standing','sitting','kneeling','crouching','lying','walking']),
 note:z.string().max(400),
}).strict();
export const StagingPropSchema=z.object({
 prop_key:key,handling:z.enum(['on_ground','held_by','on_landmark']),holder_key:z.string().max(64),anchor_key:z.string().max(64),
 offset_right_m:finite.min(-50).max(50),offset_forward_m:finite.min(-50).max(50),note:z.string().max(400),
}).strict();
export const StagingCameraSchema=z.object({
 shot:z.enum(['wide','medium','close']),subject_keys:z.array(key).min(1).max(8),
 angle:z.enum(['eye','high','low']),side_degrees:finite.min(-180).max(180),rationale:z.string().max(600),
}).strict();
export const StagingOpsEmitSchema=z.object({
 summary:z.string().min(1).max(1500),
 placements:z.array(StagingPlacementSchema).max(24),
 props:z.array(StagingPropSchema).max(24),
 camera:StagingCameraSchema,
 open_questions:z.array(z.string().min(1).max(400)).max(12),
}).strict();
export type StagingOpsEmit=z.infer<typeof StagingOpsEmitSchema>;
/**
 * Astra's observation pass: it looks at a clean render of its own staging and either accepts it or
 * issues one complete, corrected set of ops. Findings describe what the frame shows, not intentions.
 */
export const StagingReviewEmitSchema=z.object({
 verdict:z.enum(['accept','adjust']),
 findings:z.array(z.string().min(1).max(400)).max(12),
 adjustments:StagingOpsEmitSchema.nullable(),
}).strict();
export type StagingReviewEmit=z.infer<typeof StagingReviewEmitSchema>;
/** The spatial content of an ops set, without prose: what would actually change the frame. */
export function stagingOpsSignature(ops:StagingOpsEmit){
 return JSON.stringify({placements:[...ops.placements].sort((a,b)=>a.subject_key.localeCompare(b.subject_key)).map(({note:_n,...p})=>p),props:[...ops.props].sort((a,b)=>a.prop_key.localeCompare(b.prop_key)).map(({note:_n,...p})=>p),camera:{...ops.camera,rationale:undefined,subject_keys:[...ops.camera.subject_keys].sort()}});
}
export function validateStagingReview(review:StagingReviewEmit,anchors:readonly StagingAnchor[],subjects:readonly StagingSubject[],proposed?:StagingOpsEmit):string[]{
 if(review.verdict==='accept')return review.adjustments?['accept_carries_adjustments']:[];
 if(!review.adjustments)return ['adjust_requires_adjustments'];
 const errors=validateStagingOps(review.adjustments,anchors,subjects);
 // "Adjust" with the same placements and camera would change nothing; the first staging stands and the finding is recorded.
 if(proposed&&stagingOpsSignature(proposed)===stagingOpsSignature(review.adjustments))errors.push('adjustment_identical_to_proposal');
 return errors;
}

export type StagingAnchor={key:string;kind:'area'|'landmark';label:string;position:[number,number,number];yaw_degrees:number;size_m:number};
export type StagingSubject={key:string;entity_id:string;entity_revision_id:string;display_name:string;kind:'cast'|'prop';height_m:number;
 model:null|{representation_id:string;representation_revision_id:string;artifact_id:string;artifact_revision_id:string}};

export function validateStagingOps(ops:StagingOpsEmit,anchors:readonly StagingAnchor[],subjects:readonly StagingSubject[]):string[]{
 const errors:string[]=[],anchorKeys=new Set(anchors.map(a=>a.key)),subjectKeys=new Set(subjects.map(s=>s.key)),cast=new Set(subjects.filter(s=>s.kind==='cast').map(s=>s.key)),props=new Set(subjects.filter(s=>s.kind==='prop').map(s=>s.key));
 const placed=ops.placements.map(p=>p.subject_key);if(new Set(placed).size!==placed.length)errors.push('subject_placed_twice');
 for(const p of ops.placements){
  if(!cast.has(p.subject_key))errors.push('placement_subject_unknown');
  if(p.anchor_kind==='world'){if(p.anchor_key!=='')errors.push('world_anchor_takes_no_key');}
  else if(p.anchor_kind==='subject'){if(!cast.has(p.anchor_key)||p.anchor_key===p.subject_key)errors.push('placement_anchor_subject_unknown');}
  else if(!anchorKeys.has(p.anchor_key))errors.push('placement_anchor_unknown');
  if(['toward_anchor','away_from_anchor'].includes(p.facing)&&p.anchor_kind==='world')errors.push('facing_requires_anchor');
  if(p.facing==='toward_subject'&&(!cast.has(p.facing_key)||p.facing_key===p.subject_key))errors.push('facing_subject_unknown');
 }
 for(const prop of ops.props){
  if(!props.has(prop.prop_key))errors.push('prop_unknown');
  if(prop.handling==='held_by'&&!ops.placements.some(p=>p.subject_key===prop.holder_key))errors.push('prop_holder_not_placed');
  if(prop.handling==='on_landmark'&&!anchorKeys.has(prop.anchor_key))errors.push('prop_anchor_unknown');
  // On the ground beside a named area or landmark, or at world offsets when no anchor is named.
  if(prop.handling==='on_ground'&&prop.anchor_key!==''&&!anchorKeys.has(prop.anchor_key))errors.push('prop_anchor_unknown');
 }
 for(const s of ops.camera.subject_keys)if(!subjectKeys.has(s))errors.push('camera_subject_unknown');
 if(!ops.camera.subject_keys.some(s=>ops.placements.some(p=>p.subject_key===s)||ops.props.some(p=>p.prop_key===s)))errors.push('camera_needs_placed_subject');
 return [...new Set(errors)];
}

const yawQuaternion=(degrees:number):[number,number,number,number]=>{const q=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),degrees*Math.PI/180);return [q.x,q.y,q.z,q.w];};
const headingTo=(from:[number,number,number],to:[number,number,number])=>Math.atan2(to[0]-from[0],to[2]-from[2])*180/Math.PI;
function stableId(seed:string):string{
 let h1=0x811c9dc5,h2=0x01000193;for(const ch of seed){h1=Math.imul(h1^ch.charCodeAt(0),16777619)>>>0;h2=Math.imul(h2^ch.charCodeAt(0),2246822519)>>>0;}
 const hex=(h1.toString(16).padStart(8,'0')+h2.toString(16).padStart(8,'0')+((h1^0x5bd1e995)>>>0).toString(16).padStart(8,'0')+((h2^0x27d4eb2f)>>>0).toString(16).padStart(8,'0')).slice(0,32);
 return `${hex.slice(0,8)}-${hex.slice(8,12)}-4${hex.slice(13,16)}-8${hex.slice(17,20)}-${hex.slice(20,32)}`;
}
/** Anchors derived from a location blockout: rooms and landmarks by name, with position and facing. */
export function anchorsFromBlockout(blockout:SceneDraft):StagingAnchor[]{
 const anchors:StagingAnchor[]=[];const seen=new Set<string>();
 for(const node of blockout.nodes){
  const base=node.name.toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,'')||'anchor';let k=base,i=2;while(seen.has(k))k=`${base}_${i++}`;seen.add(k);
  const g=node.geometry;const size=g.kind==='room'?Math.min(g.width,g.depth):g.kind==='box'?Math.max(g.width,g.depth):g.kind==='sphere'?g.radius*2:g.kind==='cylinder'?g.radius*2:1;
  const euler=new THREE.Euler().setFromQuaternion(new THREE.Quaternion(...node.transform.quaternion),'YXZ');
  anchors.push({key:k,kind:g.kind==='room'?'area':'landmark',label:node.name,position:[node.transform.position[0],g.kind==='room'?node.transform.position[1]:node.transform.position[1]-(g.kind==='box'?g.height/2:g.kind==='cylinder'?g.height/2:g.kind==='sphere'?g.radius:0),node.transform.position[2]],yaw_degrees:euler.y*180/Math.PI,size_m:size});
  // Openings are where people enter and leave: each becomes an anchor on the wall, facing into the room.
  if(g.kind==='room')for(const opening of g.openings){
   const along=opening.offset+opening.width/2,half=(opening.wall==='north'||opening.wall==='south')?g.width/2:g.depth/2,depthHalf=(opening.wall==='north'||opening.wall==='south')?g.depth/2:g.width/2;
   const local=opening.wall==='north'?[along-half,0,-depthHalf]:opening.wall==='south'?[along-half,0,depthHalf]:opening.wall==='west'?[-depthHalf,0,along-half]:[depthHalf,0,along-half];
   const inward=opening.wall==='north'?0:opening.wall==='south'?180:opening.wall==='west'?90:-90;
   const world=new THREE.Vector3(local[0]!,local[1]!,local[2]!).applyQuaternion(new THREE.Quaternion(...node.transform.quaternion)).add(new THREE.Vector3(...node.transform.position));
   let ok=`${k}_${opening.wall}_opening`,j=2;while(seen.has(ok))ok=`${k}_${opening.wall}_opening_${j++}`;seen.add(ok);
   anchors.push({key:ok,kind:'landmark',label:`${node.name} · ${opening.wall} opening`,position:[world.x,world.y,world.z],yaw_degrees:euler.y*180/Math.PI+inward,size_m:opening.width});
  }
 }
 return anchors;
}
const postureHeight:Record<StagingOpsEmit['placements'][number]['posture'],number>={standing:1,walking:1,sitting:0.55,kneeling:0.6,crouching:0.65,lying:0.25};

/** Deterministic compile: ops in, scene state out. Location structure is copied; cast use validated models when available, otherwise labeled blockouts. */
export type CompiledStaging={scene:SceneDraft;resolved:{subject_key:string;position:[number,number,number];yaw_degrees:number;representation:'model'|'blockout'}[];readiness:{subject_key:string;display_name:string;status:'model'|'blockout_only'}[];camera_resolution:{requested_side_degrees:number;applied_side_degrees:number;line_of_sight_clear:boolean}};
export function compileStagingOps(ops:StagingOpsEmit,blockout:SceneDraft|null,anchors:readonly StagingAnchor[],subjects:readonly StagingSubject[],salt:string):CompiledStaging{
 const errors=validateStagingOps(ops,anchors,subjects);if(errors.length)throw new Error(errors[0]);
 const nodes:SceneNode[]=blockout?blockout.nodes.map(n=>({...n,visible:true})):[];
 const anchorByKey=new Map(anchors.map(a=>[a.key,a]));const subjectByKey=new Map(subjects.map(s=>[s.key,s]));
 const positions=new Map<string,[number,number,number]>(),yaws=new Map<string,number>();
 // Location geometry tall enough to hide a person is an obstacle: people are kept out of it and the camera keeps its line of sight clear.
 const obstacles=nodes.filter(n=>n.parent_id===null&&n.visible&&(n.geometry.kind==='box'||n.geometry.kind==='cylinder'||n.geometry.kind==='sphere')).map(n=>{const g=n.geometry as {kind:'box';width:number;height:number;depth:number}|{kind:'cylinder';radius:number;height:number}|{kind:'sphere';radius:number};const radius=g.kind==='sphere'||g.kind==='cylinder'?g.radius:Math.hypot(g.width,g.depth)/2;const top=n.transform.position[1]+(g.kind==='sphere'?g.radius:g.height/2);return {x:n.transform.position[0],z:n.transform.position[2],radius,top};}).filter(o=>o.radius>=0.15&&o.top>=0.9);
 const keepOut=(position:[number,number,number],margin:number):[number,number,number]=>{
  let [x,y,z]=position;
  for(const o of obstacles){const d=Math.hypot(x-o.x,z-o.z);if(d>=o.radius+margin)continue;const ux=d>1e-6?(x-o.x)/d:1,uz=d>1e-6?(z-o.z)/d:0;x=o.x+ux*(o.radius+margin);z=o.z+uz*(o.radius+margin);}
  return [x,y,z];
 };
 const resolve=(kind:'area'|'landmark'|'subject'|'world',k:string):{position:[number,number,number];yaw:number;size:number}=>{
  if(kind==='world')return {position:[0,0,0],yaw:0,size:0};
  if(kind==='subject'){const p=positions.get(k);if(!p)throw new Error('anchor_subject_unplaced');return {position:p,yaw:yaws.get(k)??0,size:0.6};}
  const a=anchorByKey.get(k)!;return {position:a.position,yaw:a.yaw_degrees,size:a.size_m};
 };
 // Placements are resolved in order so a placement may anchor on an earlier one.
 const ordered=[...ops.placements].sort((a,b)=>(a.anchor_kind==='subject'?1:0)-(b.anchor_kind==='subject'?1:0));
 const resolved:{subject_key:string;position:[number,number,number];yaw_degrees:number;representation:'model'|'blockout'}[]=[];
 for(const p of ordered){
  const anchor=resolve(p.anchor_kind,p.anchor_key);const rad=anchor.yaw*Math.PI/180;
  const clearance=p.anchor_kind==='landmark'?anchor.size/2+0.4:0;
  const forward=p.offset_forward_m+(p.anchor_kind==='landmark'&&Math.hypot(p.offset_forward_m,p.offset_right_m)<clearance?clearance:0);
  const dx=Math.sin(rad)*forward+Math.cos(rad)*p.offset_right_m,dz=Math.cos(rad)*forward-Math.sin(rad)*p.offset_right_m;
  // People stand beside tall geometry, never inside it; a placement that lands in a trunk or pillar is pushed out radially.
  const position=keepOut([anchor.position[0]+dx,anchor.position[1],anchor.position[2]+dz],0.35);
  positions.set(p.subject_key,position);
  let yaw=p.facing_degrees;
  if(p.facing==='toward_anchor'&&p.anchor_kind!=='world')yaw=headingTo(position,anchor.position);
  if(p.facing==='away_from_anchor'&&p.anchor_kind!=='world')yaw=headingTo(anchor.position,position);
  if(p.facing==='toward_subject'){const target=positions.get(p.facing_key);if(target)yaw=headingTo(position,target);}
  yaws.set(p.subject_key,yaw);
  const subject=subjectByKey.get(p.subject_key)!;
  resolved.push({subject_key:p.subject_key,position,yaw_degrees:yaw,representation:subject.model?'model':'blockout'});
 }
 // Prop positions are known before the camera so they can be framed; held props follow their holder's current facing.
 const propPositions=new Map<string,[number,number,number]>();
 for(const prop of ops.props){
  if(prop.handling==='held_by'){const holder=positions.get(prop.holder_key);if(holder)propPositions.set(prop.prop_key,holder);}
  else if(prop.handling==='on_landmark'||(prop.handling==='on_ground'&&prop.anchor_key!=='')){
   const a=anchorByKey.get(prop.anchor_key)!;const rad=a.yaw_degrees*Math.PI/180;
   // Beside a landmark on the ground means beside it, not inside its footprint.
   const clearance=prop.handling==='on_ground'&&a.kind==='landmark'&&Math.hypot(prop.offset_forward_m,prop.offset_right_m)<a.size_m/2+0.2?a.size_m/2+0.2:0;
   const forward=prop.offset_forward_m+clearance;
   propPositions.set(prop.prop_key,[a.position[0]+Math.sin(rad)*forward+Math.cos(rad)*prop.offset_right_m,a.position[1],a.position[2]+Math.cos(rad)*forward-Math.sin(rad)*prop.offset_right_m]);
  }
  else propPositions.set(prop.prop_key,[prop.offset_right_m,0,prop.offset_forward_m]);
 }
 // Camera faces the subjects; "toward_camera" resolves after the camera is placed.
 const targets=ops.camera.subject_keys.map(k=>positions.get(k)??propPositions.get(k)).filter(Boolean) as [number,number,number][];
 const centroid:[number,number,number]=targets.length?[targets.reduce((n,p)=>n+p[0],0)/targets.length,0,targets.reduce((n,p)=>n+p[2],0)/targets.length]:[0,0,0];
 const spread=targets.length>1?Math.max(...targets.map(p=>Math.hypot(p[0]-centroid[0],p[2]-centroid[2]))):0;
 // Film grammar at the production camera's field of view: wide shows the place, medium reads waist-up, close reads the face.
 const distance={wide:6.5,medium:2.4,close:1.3}[ops.camera.shot]+spread*1.2;
 const height={eye:1.55,high:3.2,low:0.7}[ops.camera.angle];
 const framed=resolved.filter(r=>ops.camera.subject_keys.includes(r.subject_key));
 const meanYaw=framed.length?framed.reduce((n,r)=>n+r.yaw_degrees,0)/framed.length:0;
 // A target standing inside a tall shape cannot be freed by moving the camera; that shape is not counted against the line to it.
 const blocked=(from:{x:number;z:number},to:[number,number,number])=>obstacles.some(o=>{if(Math.hypot(to[0]-o.x,to[2]-o.z)<o.radius)return false;const dx=to[0]-from.x,dz=to[2]-from.z,len2=dx*dx+dz*dz;const t=len2>0?Math.max(0,Math.min(1,((o.x-from.x)*dx+(o.z-from.z)*dz)/len2)):0;return Math.hypot(from.x+dx*t-o.x,from.z+dz*t-o.z)<o.radius+0.25;});
 // The camera stays inside the room that holds the subjects; a shot that would leave the room is pulled in along its own axis.
 const rooms=nodes.filter(n=>n.geometry.kind==='room').map(n=>{const g=n.geometry as {width:number;depth:number};return {x:n.transform.position[0],z:n.transform.position[2],half_w:g.width/2,half_d:g.depth/2,inverse:new THREE.Quaternion(...n.transform.quaternion).invert()};});
 const inRoom=(room:typeof rooms[number],x:number,z:number,margin:number)=>{const local=new THREE.Vector3(x-room.x,0,z-room.z).applyQuaternion(room.inverse);return Math.abs(local.x)<=room.half_w-margin&&Math.abs(local.z)<=room.half_d-margin;};
 const container=rooms.find(r=>inRoom(r,centroid[0],centroid[2],0));
 // Subjects standing against a wall leave the camera less room; the margin gives way rather than the shot.
 const wallMargin=container&&inRoom(container,centroid[0],centroid[2],0.4)?0.4:0.05;
 const placeCamera=(sideDegrees:number)=>{const yaw=(meanYaw+sideDegrees)*Math.PI/180;let d=distance;for(;;){const x=centroid[0]+Math.sin(yaw)*d,z=centroid[2]+Math.cos(yaw)*d;if(!container||inRoom(container,x,z,wallMargin)||d<=1.2)return {x,z,distance:d};d-=0.25;}};
 // Lower is better: hidden targets weigh most, then a camera inside geometry, then a camera outside the room.
 const penalty=(sideDegrees:number)=>{const c=placeCamera(sideDegrees);return targets.filter(t=>blocked(c,t)).length*10+(obstacles.some(o=>Math.hypot(c.x-o.x,c.z-o.z)<o.radius+0.3)?5:0)+(container&&!inRoom(container,c.x,c.z,wallMargin)?3:0);};
 const candidates=[0,30,-30,60,-60,90,-90,120,-120,150,-150,180].map(delta=>ops.camera.side_degrees+delta);
 const chosenSide=candidates.reduce((best,side)=>penalty(side)<penalty(best)?side:best,candidates[0]!);
 const cameraClear=penalty(chosenSide)===0;
 const placed=placeCamera(chosenSide);
 const cameraPosition=new THREE.Vector3(placed.x,height,placed.z);
 const lookAt=new THREE.Vector3(centroid[0],ops.camera.shot==='close'?1.55:ops.camera.shot==='medium'?1.3:1.1,centroid[2]);
 const q=new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().lookAt(cameraPosition,lookAt,new THREE.Vector3(0,1,0))).normalize();
 for(const p of ordered)if(p.facing==='toward_camera'){const pos=positions.get(p.subject_key)!;const yaw=headingTo(pos,[cameraPosition.x,0,cameraPosition.z]);yaws.set(p.subject_key,yaw);const r=resolved.find(x=>x.subject_key===p.subject_key)!;r.yaw_degrees=yaw;}
 for(const r of resolved){
  const subject=subjectByKey.get(r.subject_key)!,placement=ordered.find(p=>p.subject_key===r.subject_key)!;
  const id=stableId(`${salt}:cast:${subject.entity_id}`);
  if(subject.model)nodes.push({id,name:subject.display_name,entity_id:subject.entity_id,entity_revision_id:subject.entity_revision_id,parent_id:null,geometry:{kind:'model',...subject.model},transform:{position:r.position,quaternion:yawQuaternion(r.yaw_degrees),scale:[1,1,1]},color:'#ffffff',visible:true,semantic_role:'cast_representation'});
  else{
   const h=subject.height_m*postureHeight[placement.posture],radius=0.22;
   nodes.push({id,name:`${subject.display_name} (blockout)`,entity_id:subject.entity_id,entity_revision_id:subject.entity_revision_id,parent_id:null,geometry:{kind:'cylinder',radius,height:h},transform:{position:[r.position[0],r.position[1]+h/2,r.position[2]],quaternion:yawQuaternion(r.yaw_degrees),scale:[1,1,1]},color:'#c9a267',visible:true,semantic_role:'cast_blockout'});
   nodes.push({id:stableId(`${salt}:cast_head:${subject.entity_id}`),name:`${subject.display_name} (facing)`,entity_id:null,entity_revision_id:null,parent_id:id,geometry:{kind:'sphere',radius:0.12},transform:{position:[0,h/2-0.1,radius+0.02],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#e0c896',visible:true,semantic_role:'cast_blockout'});
  }
 }
 for(const prop of ops.props){
  const subject=subjectByKey.get(prop.prop_key)!;const id=stableId(`${salt}:prop:${subject.entity_id}`);
  let position:[number,number,number];let yaw=0;
  if(prop.handling==='held_by'){const holder=positions.get(prop.holder_key)!;yaw=yaws.get(prop.holder_key)??0;const rad=yaw*Math.PI/180;position=[holder[0]+Math.cos(rad)*0.25+Math.sin(rad)*0.3,holder[1]+(subjectByKey.get(prop.holder_key)?.height_m??1.7)*0.55,holder[2]-Math.sin(rad)*0.25+Math.cos(rad)*0.3];}
  else if(prop.handling==='on_landmark'){const a=anchorByKey.get(prop.anchor_key)!;const geometry=blockout?.nodes.find(n=>n.name===a.label)?.geometry as {height?:number}|undefined;const top=typeof geometry?.height==='number'?geometry.height:0;const ground=propPositions.get(prop.prop_key)!;position=[ground[0],ground[1]+top,ground[2]];}
  else{position=propPositions.get(prop.prop_key)!;if(prop.anchor_key!=='')yaw=anchorByKey.get(prop.anchor_key)!.yaw_degrees;}
  const size=Math.max(0.1,Math.min(subject.height_m,3));
  if(subject.model)nodes.push({id,name:subject.display_name,entity_id:subject.entity_id,entity_revision_id:subject.entity_revision_id,parent_id:null,geometry:{kind:'model',...subject.model},transform:{position,quaternion:yawQuaternion(yaw),scale:[1,1,1]},color:'#ffffff',visible:true,semantic_role:'prop'});
  else nodes.push({id,name:`${subject.display_name} (placeholder)`,entity_id:subject.entity_id,entity_revision_id:subject.entity_revision_id,parent_id:null,geometry:{kind:'box',width:size*0.6,height:size,depth:size*0.6},transform:{position:[position[0],position[1]+size/2,position[2]],quaternion:yawQuaternion(yaw),scale:[1,1,1]},color:'#9c8f6c',visible:true,semantic_role:'prop'});
 }
 const scene=SceneDraftSchema.parse({schema_version:'1.0',evaluator_version:SPATIAL_VERSION,nodes,background:blockout?.background??'#151923',
  camera:{name:'Production camera',position:[cameraPosition.x,cameraPosition.y,cameraPosition.z],quaternion:[q.x,q.y,q.z,q.w],fov:ops.camera.shot==='close'?35:ops.camera.shot==='medium'?42:55,near:0.1,far:2000,aspect:16/9}});
 return {scene,resolved,readiness:subjects.map(s=>({subject_key:s.key,display_name:s.display_name,status:s.model?'model':'blockout_only'})),camera_resolution:{requested_side_degrees:ops.camera.side_degrees,applied_side_degrees:chosenSide,line_of_sight_clear:cameraClear}};
}
