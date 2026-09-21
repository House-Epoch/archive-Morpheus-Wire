import * as THREE from 'three';
import { addProductionLights,disposeScene,evaluateMotionFrame,evaluateScene,loadGlbModel,type LoadedModels,type LoadedRigProfiles,type RuntimeRigProfile,type SceneDraft,type MotionTrack } from '@morpheus-wire/spatial';
let renderer:THREE.WebGLRenderer;
const models:LoadedModels=new Map();
const rigs:LoadedRigProfiles=new Map();
export function loadRigProfiles(profiles:RuntimeRigProfile[]){for(const profile of profiles)rigs.set(profile.revision_id,profile);}
export async function loadModels(assets:{revision_id:string;base64:string}[]){for(const asset of assets){const raw=atob(asset.base64);const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));models.set(asset.revision_id,await loadGlbModel(bytes.buffer));}}
export function initialize(width:number,height:number){renderer=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});renderer.setPixelRatio(1);renderer.setSize(width,height);renderer.outputColorSpace=THREE.SRGBColorSpace;document.body.appendChild(renderer.domElement);}
export function renderFrame(state:SceneDraft,tracks:MotionTrack[],tick:number){
 const evaluated=evaluateMotionFrame(state,tracks,tick),scene=new THREE.Scene();scene.background=new THREE.Color(evaluated.background);addProductionLights(scene);
 const model=evaluateScene(evaluated,models,rigs);scene.add(model.root);
 const c=evaluated.camera,camera=new THREE.PerspectiveCamera(c.fov,c.aspect,c.near,c.far);camera.position.fromArray(c.position);camera.quaternion.fromArray(c.quaternion);
 try{renderer.render(scene,camera);return renderer.domElement.toDataURL('image/png').slice('data:image/png;base64,'.length);}finally{disposeScene(model.root);}
}
