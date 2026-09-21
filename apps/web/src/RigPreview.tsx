import {useEffect,useRef,useState} from 'react';
import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {loadGlbModel,disposeScene} from '@morpheus-wire/spatial';
export function RigPreview({url,bone,axis,degrees}:{url:string|null;bone:string;axis:'x'|'y'|'z';degrees:number}){
 const host=useRef<HTMLDivElement>(null),model=useRef<THREE.Object3D|null>(null),[error,setError]=useState('');
 const rest=useRef(new Map<THREE.Object3D,THREE.Quaternion>());
 useEffect(()=>{if(!host.current||!url)return;let disposed=false;const mount=host.current,scene=new THREE.Scene();scene.background=new THREE.Color('#202a38');
  const renderer=new THREE.WebGLRenderer({antialias:true,alpha:false});renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.domElement.setAttribute('aria-label','Rig review. Drag to orbit, scroll to zoom. Joint movement is a temporary review pose.');mount.append(renderer.domElement);
  const camera=new THREE.PerspectiveCamera(40,1,.001,10000),controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=true;
  scene.add(new THREE.HemisphereLight('#ffffff','#526076',2));const light=new THREE.DirectionalLight('#ffffff',3);light.position.set(4,6,5);scene.add(light);
  const resize=()=>{const {width,height}=mount.getBoundingClientRect();renderer.setSize(Math.max(1,width),Math.max(1,height));camera.aspect=width/Math.max(1,height);camera.updateProjectionMatrix();};const observer=new ResizeObserver(resize);observer.observe(mount);resize();
  setError('');void fetch(url,{redirect:'error'}).then(response=>{if(!response.ok)throw new Error('Rig image link expired. Refresh this panel.');return response.arrayBuffer();}).then(loadGlbModel).then(root=>{if(disposed){disposeScene(root);return;}model.current=root;root.traverse(object=>{if((object as THREE.Bone).isBone)rest.current.set(object,object.quaternion.clone());});scene.add(root);const bounds=new THREE.Box3().setFromObject(root),center=bounds.getCenter(new THREE.Vector3()),size=bounds.getSize(new THREE.Vector3()).length();controls.target.copy(center);camera.position.copy(center).add(new THREE.Vector3(size*.7,size*.35,size*1.1));camera.near=Math.max(.001,size/1000);camera.far=Math.max(100,size*100);camera.updateProjectionMatrix();controls.update();}).catch(e=>{if(!disposed)setError((e as Error).message);});
  renderer.setAnimationLoop(()=>{controls.update();renderer.render(scene,camera);});return()=>{disposed=true;observer.disconnect();renderer.setAnimationLoop(null);controls.dispose();if(model.current)disposeScene(model.current);model.current=null;rest.current.clear();renderer.dispose();renderer.domElement.remove();};
 },[url]);
 useEffect(()=>{for(const [object,quaternion]of rest.current)object.quaternion.copy(quaternion);if(!model.current)return;const direction=new THREE.Vector3(axis==='x'?1:0,axis==='y'?1:0,axis==='z'?1:0);model.current.traverse(object=>{if(object.userData.gltf_source_name===bone){const original=rest.current.get(object);if(original)object.quaternion.copy(original).multiply(new THREE.Quaternion().setFromAxisAngle(direction,degrees*Math.PI/180));}});model.current.updateMatrixWorld(true);},[bone,axis,degrees]);
 return <div className="rig-preview" ref={host}>{!url&&<p>Preview link unavailable. Refresh to request a new link.</p>}{error&&<p role="alert" className="feedback error">{error}</p>}</div>;
}
