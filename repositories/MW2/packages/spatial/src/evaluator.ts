import * as THREE from 'three';
import { SceneDraftSchema, type SceneDraft, type SceneNode, type Geometry } from './contracts.js';
import { clone } from 'three/addons/utils/SkeletonUtils.js';
import type { LoadedModels } from './models.js';
import {applyRigPose,type LoadedRigProfiles} from './rigs.js';

export function addProductionLights(scene:THREE.Scene){scene.add(new THREE.HemisphereLight(0xdce8ff,0x5c5245,2.4));const sun=new THREE.DirectionalLight(0xffffff,3);sun.position.set(4,12,7);scene.add(sun);}

type WallPart={width:number;height:number;depth:number;position:[number,number,number]};
/** Rooms are physical wall segments surrounding true voids, not opaque boxes. */
export function roomParts(g:Extract<Geometry,{kind:'room'}>):WallPart[]{
  const parts:WallPart[]=[];const t=g.wall_thickness;
  if(g.floor)parts.push({width:g.width+t*2,height:t,depth:g.depth+t*2,position:[0,-t/2,0]});
  if(g.ceiling)parts.push({width:g.width+t*2,height:t,depth:g.depth+t*2,position:[0,g.height+t/2,0]});
  for(const wall of ['north','south','east','west'] as const){
    const horizontal=wall==='north'||wall==='south';const length=horizontal?g.width:g.depth;
    const openings=g.openings.filter(o=>o.wall===wall);
    const xs=[...new Set([0,length,...openings.flatMap(o=>[o.offset,o.offset+o.width])])].sort((a,b)=>a-b);
    const ys=[...new Set([0,g.height,...openings.flatMap(o=>[o.bottom,o.bottom+o.height])])].sort((a,b)=>a-b);
    for(let xi=0;xi<xs.length-1;xi++)for(let yi=0;yi<ys.length-1;yi++){
      const x0=xs[xi]!,x1=xs[xi+1]!,y0=ys[yi]!,y1=ys[yi+1]!;const x=(x0+x1)/2,y=(y0+y1)/2;
      if(openings.some(o=>x>o.offset&&x<o.offset+o.width&&y>o.bottom&&y<o.bottom+o.height))continue;
      parts.push({width:horizontal?x1-x0:t,height:y1-y0,depth:horizontal?t:x1-x0,position:horizontal?[x-length/2,y,(wall==='north'?-1:1)*(g.depth+t)/2]:[(wall==='west'?-1:1)*(g.width+t)/2,y,x-length/2]});
    }
  }
  return parts;
}
export function buildNode(node:SceneNode,models?:LoadedModels,rigs?:LoadedRigProfiles):THREE.Group{
  const group=new THREE.Group();group.name=node.name;group.userData.instanceId=node.id;group.visible=node.visible;
  if(node.geometry.kind==='model'){
    const model=models?.get(node.geometry.artifact_revision_id);if(!model)throw new Error('model_asset_not_loaded');
    const instance=clone(model);if(node.rig_pose){const profile=rigs?.get(node.rig_pose.rig_revision_id);if(!profile)throw new Error('rig_profile_not_loaded');applyRigPose(instance,node.rig_pose,profile,node.geometry);}instance.traverse(child=>{child.userData={...child.userData,instanceId:node.id,sharedAsset:true};});group.add(instance);group.position.fromArray(node.transform.position);group.quaternion.fromArray(node.transform.quaternion);group.scale.fromArray(node.transform.scale);return group;
  }
  const material=new THREE.MeshStandardMaterial({color:node.color,roughness:0.72,metalness:0.05});
  const add=(geometry:THREE.BufferGeometry,position?:[number,number,number])=>{const mesh=new THREE.Mesh(geometry,material);if(position)mesh.position.fromArray(position);mesh.castShadow=true;mesh.receiveShadow=true;mesh.userData.instanceId=node.id;group.add(mesh);};
  const g=node.geometry;
  if(g.kind==='box')add(new THREE.BoxGeometry(g.width,g.height,g.depth));
  if(g.kind==='sphere')add(new THREE.SphereGeometry(g.radius,32,20));
  if(g.kind==='cylinder')add(new THREE.CylinderGeometry(g.radius,g.radius,g.height,32));
  if(g.kind==='room')for(const p of roomParts(g))add(new THREE.BoxGeometry(p.width,p.height,p.depth),p.position);
  group.position.fromArray(node.transform.position);group.quaternion.fromArray(node.transform.quaternion);group.scale.fromArray(node.transform.scale);return group;
}
export function evaluateScene(input:SceneDraft,models?:LoadedModels,rigs?:LoadedRigProfiles){
  const state=SceneDraftSchema.parse(input);const root=new THREE.Group();const instances=new Map(state.nodes.map(node=>[node.id,buildNode(node,models,rigs)]));
  for(const node of state.nodes)(node.parent_id?instances.get(node.parent_id)!:root).add(instances.get(node.id)!);
  root.updateMatrixWorld(true);
  root.traverse(object=>{if(object instanceof THREE.SkinnedMesh){object.skeleton.update();object.computeBoundingBox();object.computeBoundingSphere();}});
  const bounds=state.nodes.map(node=>{const object=instances.get(node.id)!;const box=new THREE.Box3().setFromObject(object);return {id:node.id,min:box.min.toArray(),max:box.max.toArray(),world_matrix:object.matrixWorld.toArray()};});
  return {root,instances,bounds,evaluator_version:state.evaluator_version};
}
export function disposeScene(root:THREE.Object3D){
  const materials=new Set<THREE.Material>();
  root.traverse(object=>{if(object instanceof THREE.Mesh&&!object.userData.sharedAsset){object.geometry.dispose();for(const material of Array.isArray(object.material)?object.material:[object.material])materials.add(material);}});
  for(const material of materials)material.dispose();
}
