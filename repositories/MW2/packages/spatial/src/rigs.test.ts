import {randomUUID} from 'node:crypto';
import * as THREE from 'three';
import {describe,it,expect} from 'vitest';
import {emptyScene,type SceneNode} from './contracts.js';
import {evaluateScene,disposeScene} from './evaluator.js';
import {validateRigPose,type RuntimeRigProfile} from './rigs.js';
function fixture(){
 const root=new THREE.Group(),hips=new THREE.Bone(),arm=new THREE.Bone();hips.name='mixamorigHips';hips.userData.gltf_source_name='mixamorig:Hips';arm.name='mixamorigLeftArm';arm.userData.gltf_source_name='mixamorig:LeftArm';arm.position.set(0,1,0);hips.add(arm);
 const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute([0,1,0,1,1,0,0,2,0],3));geometry.setAttribute('skinIndex',new THREE.Uint16BufferAttribute([1,0,0,0,1,0,0,0,1,0,0,0],4));geometry.setAttribute('skinWeight',new THREE.Float32BufferAttribute([1,0,0,0,1,0,0,0,1,0,0,0],4));const mesh=new THREE.SkinnedMesh(geometry,new THREE.MeshBasicMaterial());mesh.add(hips);root.add(mesh);root.updateMatrixWorld(true);mesh.bind(new THREE.Skeleton([hips,arm]));
 const identity={representation_id:randomUUID(),representation_revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:randomUUID()},profile:RuntimeRigProfile={id:randomUUID(),revision_id:randomUUID(),...identity,profile:{coordinate_space:'joint_local_rest_delta',mapping_status:'reviewed',bones:[{name:'mixamorig:Hips',parent_name:null,rest_quaternion:[0,0,0,1],rest_translation:[0,0,0],rest_scale:[1,1,1]},{name:'mixamorig:LeftArm',parent_name:'mixamorig:Hips',rest_quaternion:[0,0,0,1],rest_translation:[0,1,0],rest_scale:[1,1,1]}],semantic_map:{hips:'mixamorig:Hips',left_upper_arm:'mixamorig:LeftArm'},joint_limits:{'mixamorig:LeftArm':{max_rest_angle_radians:Math.PI/2}}}};
 const base:SceneNode={id:randomUUID(),name:'Unit rig',entity_id:null,entity_revision_id:null,parent_id:null,geometry:{kind:'model',...identity},transform:{position:[0,0,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#ffffff',visible:true,semantic_role:'cast_representation'};
 return {root,mesh,arm,base,identity,profile};
}
describe('reviewed static skeletal poses in the shared spatial evaluator',()=>{
 it('deforms an independent skeleton using original GLTF names and leaves the reusable asset and other instance at rest',()=>{
  const f=fixture(),pose={rig_id:f.profile.id,rig_revision_id:f.profile.revision_id,joints:[{node_name:'mixamorig:LeftArm',quaternion:[0,0,Math.SQRT1_2,Math.SQRT1_2] as [number,number,number,number]}]},state=emptyScene();state.nodes=[{...f.base,rig_pose:pose},{...f.base,id:randomUUID(),name:'Unit rest instance',transform:{...f.base.transform,position:[5,0,0]}}];
  const result=evaluateScene(state,new Map([[f.identity.artifact_revision_id,f.root]]),new Map([[f.profile.revision_id,f.profile]]));let first:THREE.SkinnedMesh|undefined,second:THREE.SkinnedMesh|undefined;result.instances.get(state.nodes[0]!.id)!.traverse(o=>{if(o instanceof THREE.SkinnedMesh)first=o;});result.instances.get(state.nodes[1]!.id)!.traverse(o=>{if(o instanceof THREE.SkinnedMesh)second=o;});
  expect(first!.skeleton).not.toBe(second!.skeleton);expect(first!.skeleton.bones[1]).not.toBe(f.arm);expect(first!.skeleton.bones[1]!.quaternion.z).toBeCloseTo(Math.SQRT1_2);expect(second!.skeleton.bones[1]!.quaternion.z).toBe(0);expect(f.arm.quaternion.z).toBe(0);
  const vertex=first!.applyBoneTransform(1,new THREE.Vector3(1,1,0));expect(vertex.x).toBeCloseTo(0);expect(vertex.y).toBeCloseTo(2);disposeScene(result.root);disposeScene(f.root);
 });
 it('refuses unsupported joints, excessive angles, wrong profile pins and incompatible rest transforms',()=>{
  const f=fixture(),pose={rig_id:f.profile.id,rig_revision_id:f.profile.revision_id,joints:[{node_name:'mixamorig:LeftArm',quaternion:[0,0,1,0] as [number,number,number,number]}]};expect(()=>validateRigPose(pose,f.profile,f.identity)).toThrow('rig_joint_limit_exceeded');expect(()=>validateRigPose({...pose,rig_revision_id:randomUUID()},f.profile,f.identity)).toThrow('rig_profile_identity_mismatch');expect(()=>validateRigPose({...pose,joints:[{...pose.joints[0]!,node_name:'unknown'}]},f.profile,f.identity)).toThrow('rig_joint_unavailable');
  const state=emptyScene();state.nodes=[{...f.base,rig_pose:{...pose,joints:[]}}];const wrong=structuredClone(f.profile);wrong.profile.bones[1]!.rest_translation=[0,1.2,0];expect(()=>evaluateScene(state,new Map([[f.identity.artifact_revision_id,f.root]]),new Map([[wrong.revision_id,wrong]]))).toThrow('rig_asset_rest_transform_mismatch');expect(()=>evaluateScene(state,new Map([[f.identity.artifact_revision_id,f.root]]))).toThrow('rig_profile_not_loaded');disposeScene(f.root);
 });
});
