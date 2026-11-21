import { randomUUID } from 'node:crypto';
import { describe,it,expect } from 'vitest';
import { Box3,Mesh } from 'three';
import { inspectSelfContainedGlb,loadGlbModel } from './models.js';
import { emptyScene,type SceneNode } from './contracts.js';
import { evaluateScene,disposeScene } from './evaluator.js';
function triangleGlb(external=false){
 const content={asset:{version:'2.0'},buffers:[{byteLength:36,...(external?{uri:'https://not-allowed.example/resource.bin'}:{})}],bufferViews:[{buffer:0,byteOffset:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[0,0,0],max:[1,1,0]}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],nodes:[{mesh:0,name:'Original:Node.Name'}],scenes:[{nodes:[0]}],scene:0};
 const raw=new TextEncoder().encode(JSON.stringify(content)),jsonSize=Math.ceil(raw.length/4)*4,bytes=new ArrayBuffer(12+8+jsonSize+8+36),view=new DataView(bytes);
 view.setUint32(0,0x46546c67,true);view.setUint32(4,2,true);view.setUint32(8,bytes.byteLength,true);view.setUint32(12,jsonSize,true);view.setUint32(16,0x4e4f534a,true);new Uint8Array(bytes,20,jsonSize).fill(32);new Uint8Array(bytes,20,raw.length).set(raw);
 const offset=20+jsonSize;view.setUint32(offset,36,true);view.setUint32(offset+4,0x004e4942,true);new Float32Array(bytes,offset+8,9).set([0,0,0,1,0,0,0,1,0]);return bytes;
}
describe('real self-contained GLB hydration',()=>{
 it('loads actual triangles and instances one immutable asset at independent transforms',async()=>{
  const bytes=triangleGlb(),model=await loadGlbModel(bytes),revision=randomUUID();let vertices=0;model.traverse(object=>{if(object instanceof Mesh){vertices+=object.geometry.attributes.position!.count;expect(object.userData.gltf_source_name).toBe('Original:Node.Name');expect(object.name).not.toBe('Original:Node.Name');}});expect(vertices).toBe(3);
  const node:SceneNode={id:randomUUID(),name:'Unit GLB instance',entity_id:randomUUID(),entity_revision_id:randomUUID(),parent_id:null,geometry:{kind:'model',representation_id:randomUUID(),representation_revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:revision},transform:{position:[0,0,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#ffffff',visible:true,semantic_role:'prop'};
  const other={...node,id:randomUUID(),transform:{...node.transform,position:[5,0,0] as [number,number,number]}};const evaluated=evaluateScene({...emptyScene(),nodes:[node,other]},new Map([[revision,model]]));expect(evaluated.bounds[0]!.min[0]).toBe(0);expect(evaluated.bounds[1]!.min[0]).toBe(5);expect(new Box3().setFromObject(model).min.x).toBe(0);disposeScene(evaluated.root);disposeScene(model);
 });
 it('refuses external asset fetches and refuses invisible substitutes when bytes are missing',()=>{
  expect(()=>inspectSelfContainedGlb(triangleGlb(true))).toThrow('model_external_resource_not_allowed');
  const scene=emptyScene();scene.nodes.push({id:randomUUID(),name:'Unit missing model',entity_id:null,entity_revision_id:null,parent_id:null,geometry:{kind:'model',representation_id:randomUUID(),representation_revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:randomUUID()},transform:{position:[0,0,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#ffffff',visible:true,semantic_role:'prop'});expect(()=>evaluateScene(scene)).toThrow('model_asset_not_loaded');
 });
});
