import {describe,expect,it} from 'vitest';
import * as THREE from 'three';
import {anchorsFromBlockout,compileStagingOps,validateStagingOps,validateStagingReview,StagingOpsEmitSchema,StagingReviewEmitSchema,type StagingOpsEmit,type StagingSubject} from './staging-ops.js';
import {compileLocationRecipe} from './location-recipe.js';
import {evaluateScene,disposeScene} from './evaluator.js';
// Isolated unit fixtures. Not application data.
const entity={id:'11111111-1111-4111-8111-111111111111',revision_id:'22222222-2222-4222-8222-222222222222'};
const blockout=compileLocationRecipe({summary:'Greenhouse',rooms:[{key:'greenhouse',label:'Greenhouse',width_m:8,depth_m:6,height_m:3,center_x_m:0,center_z_m:0,floor_y_m:0,rotation_y_degrees:0,floor:true,ceiling:false,color:'#8995a4',openings:[{key:'door',label:'North door',wall:'north',offset_m:3.5,bottom_m:0,width_m:1,height_m:2.1,kind:'door'}]}],landmarks:[{key:'tree',label:'Orange tree',shape:'cylinder',width_m:1.6,height_m:2.6,depth_m:1.6,center_x_m:0,center_z_m:0,base_y_m:0,rotation_y_degrees:0,color:'#6b7a4f',role:'landmark',placeholder_for_entity_key:''}],hero_camera:{position_m:{x:0,y:1.7,z:-6},look_at_m:{x:0,y:1.2,z:0},fov_degrees:45,rationale:''},ground_color:'#151923',open_questions:[]},entity,'loc');
const subjects:StagingSubject[]=[
 {key:'nara',entity_id:'33333333-3333-4333-8333-333333333333',entity_revision_id:'44444444-4444-4444-8444-444444444444',display_name:'Nara',kind:'cast',height_m:1.65,model:{representation_id:'55555555-5555-4555-8555-555555555555',representation_revision_id:'66666666-6666-4666-8666-666666666666',artifact_id:'77777777-7777-4777-8777-777777777777',artifact_revision_id:'88888888-8888-4888-8888-888888888888'}},
 {key:'iona',entity_id:'99999999-9999-4999-8999-999999999999',entity_revision_id:'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',display_name:'Iona',kind:'cast',height_m:1.6,model:null},
 {key:'tin_box',entity_id:'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',entity_revision_id:'cccccccc-cccc-4ccc-8ccc-cccccccccccc',display_name:'Tin box',kind:'prop',height_m:0.15,model:null},
];
const ops:StagingOpsEmit={summary:'Iona hands Nara the key under the tree.',
 placements:[{subject_key:'iona',anchor_kind:'landmark',anchor_key:'orange_tree',offset_right_m:0,offset_forward_m:1,facing:'toward_anchor',facing_key:'',facing_degrees:0,posture:'standing',note:''},{subject_key:'nara',anchor_kind:'subject',anchor_key:'iona',offset_right_m:0,offset_forward_m:1.2,facing:'toward_subject',facing_key:'iona',facing_degrees:0,posture:'kneeling',note:''}],
 props:[{prop_key:'tin_box',handling:'on_ground',holder_key:'',anchor_key:'',offset_right_m:0.6,offset_forward_m:0.4,note:''}],
 camera:{shot:'medium',subject_keys:['nara','iona'],angle:'eye',side_degrees:35,rationale:'Two-shot from the side.'},open_questions:[]};
describe('staging operations',()=>{
 it('uses structured-output compatible shapes',()=>{
  const walk=(schema:any,path:string[]=[]):string[]=>{const def=schema?._def;if(!def)return [];const t=def.typeName;if(t==='ZodTuple'||t==='ZodOptional'||t==='ZodDefault')return [`${path.join('.')}: ${t}`];if(t==='ZodObject')return Object.entries(schema.shape).flatMap(([k,v])=>walk(v,[...path,k]));if(t==='ZodArray')return walk(def.type,[...path,'[]']);if(t==='ZodEffects')return walk(def.schema,path);return [];};
  expect(walk(StagingOpsEmitSchema)).toEqual([]);
  expect(walk(StagingReviewEmitSchema)).toEqual([]);
 });
 it('bounds the observation pass to accept or one complete valid adjustment',()=>{
  const anchors=anchorsFromBlockout(blockout);
  expect(validateStagingReview({verdict:'accept',findings:['Both visible'],adjustments:null},anchors,subjects)).toEqual([]);
  expect(validateStagingReview({verdict:'accept',findings:[],adjustments:ops},anchors,subjects)).toEqual(['accept_carries_adjustments']);
  expect(validateStagingReview({verdict:'adjust',findings:['Nara hidden by tree'],adjustments:null},anchors,subjects)).toEqual(['adjust_requires_adjustments']);
  expect(validateStagingReview({verdict:'adjust',findings:[],adjustments:ops},anchors,subjects)).toEqual([]);
  expect(validateStagingReview({verdict:'adjust',findings:[],adjustments:{...ops,camera:{...ops.camera,subject_keys:['ghost']}}},anchors,subjects)).toContain('camera_subject_unknown');
 });
 it('derives anchors from the blockout and validates references',()=>{
  const anchors=anchorsFromBlockout(blockout);
  expect(anchors.map(a=>`${a.kind}:${a.key}`)).toEqual(['area:greenhouse','landmark:greenhouse_north_opening','landmark:orange_tree']);
  const door=anchors.find(a=>a.key==='greenhouse_north_opening')!;expect(door.position[2]).toBeCloseTo(-3);expect(door.position[0]).toBeCloseTo(0);expect(door.yaw_degrees).toBeCloseTo(0);
  expect(validateStagingOps(ops,anchors,subjects)).toEqual([]);
  expect(validateStagingOps({...ops,placements:[{...ops.placements[0]!,anchor_key:'fountain'}]},anchors,subjects)).toContain('placement_anchor_unknown');
  expect(validateStagingOps({...ops,placements:[ops.placements[0]!,ops.placements[0]!]},anchors,subjects)).toContain('subject_placed_twice');
  expect(validateStagingOps({...ops,props:[{...ops.props[0]!,handling:'held_by',holder_key:'ghost'}]},anchors,subjects)).toContain('prop_holder_not_placed');
  expect(validateStagingOps({...ops,camera:{...ops.camera,subject_keys:['tin_box']}},anchors,subjects)).toEqual([]);
  expect(validateStagingOps({...ops,placements:[],props:[],camera:{...ops.camera,subject_keys:['nara']}},anchors,subjects)).toContain('camera_needs_placed_subject');
 });
 it('compiles deterministically: models where validated, labeled blockouts otherwise, camera framing the subjects',()=>{
  const anchors=anchorsFromBlockout(blockout);
  const first=compileStagingOps(ops,blockout,anchors,subjects,'salt'),second=compileStagingOps(ops,blockout,anchors,subjects,'salt');
  expect(JSON.stringify(first.scene)).toBe(JSON.stringify(second.scene));
  expect(first.readiness).toEqual([{subject_key:'nara',display_name:'Nara',status:'model'},{subject_key:'iona',display_name:'Iona',status:'blockout_only'},{subject_key:'tin_box',display_name:'Tin box',status:'blockout_only'}]);
  const nara=first.scene.nodes.find(n=>n.name==='Nara')!;expect(nara.geometry.kind).toBe('model');expect(nara.semantic_role).toBe('cast_representation');
  const iona=first.scene.nodes.find(n=>n.name==='Iona (blockout)')!;expect(iona.geometry.kind).toBe('cylinder');
  const ionaPos=first.resolved.find(r=>r.subject_key==='iona')!,naraPos=first.resolved.find(r=>r.subject_key==='nara')!;
  // Iona stands one meter plus clearance in front of the tree; Nara is asked 1.2 m further along Iona's facing, which would put her in the trunk, so she stops beside it and looks back at Iona.
  expect(Math.hypot(ionaPos.position[0],ionaPos.position[2])).toBeGreaterThan(1);
  expect(Math.hypot(naraPos.position[0],naraPos.position[2])).toBeCloseTo(0.8+0.35,5);
  expect(Math.hypot(naraPos.position[0]-ionaPos.position[0],naraPos.position[2]-ionaPos.position[2])).toBeLessThanOrEqual(1.2);
  expect(((naraPos.yaw_degrees-ionaPos.yaw_degrees)%360+360)%360).toBeCloseTo(180,3);
  expect(first.scene.nodes.filter(n=>n.semantic_role==='structure').length).toBe(1);
  expect(first.scene.nodes.find(n=>n.name==='Tin box (placeholder)')!.semantic_role).toBe('prop');
  expect(first.scene.camera.name).toBe('Production camera');expect(first.scene.camera.position[1]).toBeCloseTo(1.55);
  const evaluated=evaluateScene({...first.scene,nodes:first.scene.nodes.filter(n=>n.geometry.kind!=='model')});disposeScene(evaluated.root);
  const bare:StagingOpsEmit={...ops,placements:[{...ops.placements[0]!,anchor_kind:'world',anchor_key:'',facing:'fixed'},ops.placements[1]!],props:[]};
  expect(compileStagingOps(bare,null,[],subjects.filter(s=>s.key!=='tin_box'),'x').scene.nodes.some(n=>n.semantic_role==='structure')).toBe(false);
 });
 it('rotates the camera around the subjects until tall geometry no longer blocks the line of sight',()=>{
  const anchors=anchorsFromBlockout(blockout);
  // Iona stands in front of the tree facing it; the requested side angle puts the camera directly behind the trunk.
  const behind:StagingOpsEmit={...ops,placements:[{...ops.placements[0]!,facing:'toward_anchor'}],props:[],camera:{shot:'medium',subject_keys:['iona'],angle:'eye',side_degrees:0,rationale:''}};
  const compiled=compileStagingOps(behind,blockout,anchors,subjects,'salt');
  expect(compiled.camera_resolution.requested_side_degrees).toBe(0);
  expect(compiled.camera_resolution.applied_side_degrees).not.toBe(0);
  expect(compiled.camera_resolution.line_of_sight_clear).toBe(true);
  const iona=compiled.resolved.find(r=>r.subject_key==='iona')!,cam=compiled.scene.camera.position;
  // Distance from the trunk (origin) to the camera→Iona segment exceeds the trunk radius plus margin.
  const dx=iona.position[0]-cam[0],dz=iona.position[2]-cam[2],t=Math.max(0,Math.min(1,(-cam[0]*dx-cam[2]*dz)/(dx*dx+dz*dz)));
  expect(Math.hypot(cam[0]+dx*t,cam[2]+dz*t)).toBeGreaterThan(0.8+0.25);
  // A clear request that fits the room is honored as asked.
  const clear=compileStagingOps({...behind,camera:{...behind.camera,shot:'close',side_degrees:90}},blockout,anchors,subjects,'salt');
  expect(clear.camera_resolution.applied_side_degrees).toBe(90);expect(clear.camera_resolution.line_of_sight_clear).toBe(true);
 });
 it('keeps the camera inside the subjects\' room and ignores shapes a target already stands inside',()=>{
  const anchors=anchorsFromBlockout(blockout);
  // A wide shot of Iona from the greenhouse (8×6 m) cannot be 7 m away; the camera is pulled in along its own axis and stays inside.
  const wide=compileStagingOps({...ops,placements:[ops.placements[0]!],props:[],camera:{...ops.camera,shot:'wide',subject_keys:['iona']}},blockout,anchors,subjects,'salt');
  expect(Math.abs(wide.scene.camera.position[0])).toBeLessThanOrEqual(4-0.4+1e-6);expect(Math.abs(wide.scene.camera.position[2])).toBeLessThanOrEqual(3-0.4+1e-6);
  expect(wide.camera_resolution.line_of_sight_clear).toBe(true);
  // A prop dropped at world origin sits inside the trunk; that trunk does not make every camera angle "blocked".
  const inTrunk:StagingOpsEmit={...ops,props:[{...ops.props[0]!,offset_right_m:0,offset_forward_m:0}],camera:{...ops.camera,subject_keys:['iona','tin_box']}};
  expect(compileStagingOps(inTrunk,blockout,anchors,subjects,'salt').camera_resolution.line_of_sight_clear).toBe(true);
 });
 it('pushes a person out of tall geometry they were placed inside',()=>{
  const anchors=anchorsFromBlockout(blockout);
  // World-anchored placement at the trunk's center: the person ends up beside the trunk, not inside it.
  const inside:StagingOpsEmit={...ops,placements:[{...ops.placements[0]!,anchor_kind:'world',anchor_key:'',offset_right_m:0.1,offset_forward_m:0,facing:'fixed'}],props:[],camera:{...ops.camera,subject_keys:['iona']}};
  const compiled=compileStagingOps(inside,blockout,anchors,subjects,'salt');
  const iona=compiled.resolved.find(r=>r.subject_key==='iona')!;
  expect(Math.hypot(iona.position[0],iona.position[2])).toBeCloseTo(0.8+0.35,5);
  expect(compiled.camera_resolution.line_of_sight_clear).toBe(true);
 });
 it('places ground props beside a named landmark, clear of its footprint',()=>{
  const anchors=anchorsFromBlockout(blockout);
  const beside:StagingOpsEmit={...ops,props:[{...ops.props[0]!,anchor_key:'orange_tree',offset_right_m:0,offset_forward_m:0}]};
  expect(validateStagingOps(beside,anchors,subjects)).toEqual([]);
  expect(validateStagingOps({...ops,props:[{...ops.props[0]!,anchor_key:'fountain'}]},anchors,subjects)).toContain('prop_anchor_unknown');
  const compiled=compileStagingOps(beside,blockout,anchors,subjects,'salt');
  const box=compiled.scene.nodes.find(n=>n.name==='Tin box (placeholder)')!;
  expect(Math.hypot(box.transform.position[0],box.transform.position[2])).toBeGreaterThanOrEqual(0.8+0.2-1e-6);
 });
 it('frames props named by the camera and refuses adjustments that change nothing',()=>{
  const anchors=anchorsFromBlockout(blockout);
  const onlyBox=compileStagingOps({...ops,camera:{...ops.camera,subject_keys:['tin_box']}},blockout,anchors,subjects,'salt');
  const box=onlyBox.scene.nodes.find(n=>n.name==='Tin box (placeholder)')!;
  // The camera is aimed at the box and stands within the medium band (pulled in only as far as the room requires).
  const cam=onlyBox.scene.camera,toBox=new THREE.Vector3(box.transform.position[0]-cam.position[0],1.2-cam.position[1],box.transform.position[2]-cam.position[2]).normalize();
  const forward=new THREE.Vector3(0,0,-1).applyQuaternion(new THREE.Quaternion(...cam.quaternion));
  expect(forward.dot(toBox)).toBeGreaterThan(0.98);
  const reach=Math.hypot(cam.position[0]-box.transform.position[0],cam.position[2]-box.transform.position[2]);expect(reach).toBeGreaterThan(1.2);expect(reach).toBeLessThanOrEqual(2.4+1e-6);
  const reworded={...ops,summary:'Different words',camera:{...ops.camera,rationale:'New rationale'},placements:ops.placements.map(p=>({...p,note:'renamed'}))};
  expect(validateStagingReview({verdict:'adjust',findings:[],adjustments:reworded},anchors,subjects,ops)).toEqual(['adjustment_identical_to_proposal']);
  expect(validateStagingReview({verdict:'adjust',findings:[],adjustments:{...ops,camera:{...ops.camera,side_degrees:-40}}},anchors,subjects,ops)).toEqual([]);
 });
});
