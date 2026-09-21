import { LoadingManager,type Object3D } from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import type { SceneDraft } from './contracts.js';
import type {LoadedRigProfiles,RuntimeRigProfile} from './rigs.js';
export type LoadedModels=Map<string,Object3D>;
export function inspectSelfContainedGlb(bytes:ArrayBuffer){
 if(bytes.byteLength<24||bytes.byteLength>100_000_000)throw new Error('model_byte_limit');
 const view=new DataView(bytes);if(view.getUint32(0,true)!==0x46546c67||view.getUint32(4,true)!==2||view.getUint32(8,true)!==bytes.byteLength)throw new Error('invalid_glb_header');
 const jsonLength=view.getUint32(12,true);if(view.getUint32(16,true)!==0x4e4f534a||jsonLength>bytes.byteLength-20)throw new Error('invalid_glb_json_chunk');
 const metadata=JSON.parse(new TextDecoder().decode(new Uint8Array(bytes,20,jsonLength)));
 for(const resource of [...(metadata.buffers??[]),...(metadata.images??[])])if(resource.uri&&!String(resource.uri).startsWith('data:'))throw new Error('model_external_resource_not_allowed');
 const vertices=(metadata.accessors??[]).reduce((total:number,a:{count:number})=>total+(a.count??0),0);if(vertices>10_000_000||(metadata.nodes?.length??0)>10_000)throw new Error('model_complexity_limit');
 if(metadata.asset?.version!=='2.0')throw new Error('unsupported_gltf_version');return metadata;
}
export async function loadGlbModel(bytes:ArrayBuffer):Promise<Object3D>{
 const metadata=inspectSelfContainedGlb(bytes);const manager=new LoadingManager();manager.setURLModifier(url=>{if(!url.startsWith('blob:')&&!url.startsWith('data:'))throw new Error('model_external_resource_not_allowed');return url;});
 const loader=new GLTFLoader(manager);const loaded=await loader.parseAsync(bytes,'');loaded.scene.traverse(object=>{const source=loaded.parser.associations.get(object);if(source?.nodes!==undefined)object.userData.gltf_source_name=metadata.nodes?.[source.nodes]?.name??object.name;});loaded.scene.updateMatrixWorld(true);return loaded.scene;
}
export async function loadSceneRigProfiles(state:SceneDraft,resolve:(id:string,revisionId:string)=>Promise<RuntimeRigProfile>):Promise<LoadedRigProfiles>{const profiles:LoadedRigProfiles=new Map();for(const node of state.nodes)if(node.rig_pose&&!profiles.has(node.rig_pose.rig_revision_id))profiles.set(node.rig_pose.rig_revision_id,await resolve(node.rig_pose.rig_id,node.rig_pose.rig_revision_id));return profiles;}
export async function loadSceneModels(state:SceneDraft,resolve:(artifactId:string,revisionId:string)=>Promise<ArrayBuffer>):Promise<LoadedModels>{
 const models:LoadedModels=new Map();for(const node of state.nodes)if(node.geometry.kind==='model'&&!models.has(node.geometry.artifact_revision_id)){const geometry=node.geometry;models.set(geometry.artifact_revision_id,await loadGlbModel(await resolve(geometry.artifact_id,geometry.artifact_revision_id)));}return models;
}
