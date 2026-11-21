import {Matrix4,Quaternion,Vector3} from 'three';
import {suggestHumanoidMap,type RigBone} from '@morpheus-wire/contracts';
import {decodeGlb,normalizeGlb} from './glb.js';
import {ExecutionError} from './provider.js';
export async function normalizeRiggedGlb(bytes:Buffer,heightMeters:number){
 const normalized=await normalizeGlb(bytes,heightMeters),{json}=decodeGlb(normalized.bytes);
 const gltf=json as unknown as {skins:{joints:number[];inverseBindMatrices?:number}[];nodes:({name?:string;children?:number[];matrix?:number[];rotation?:number[];translation?:number[];scale?:number[];mesh?:number;skin?:number})[]};
 if(gltf.skins?.length!==1||gltf.skins[0]!.joints.length<16||gltf.skins[0]!.joints.length>256)throw new ExecutionError('rig_humanoid_skeleton_required');
 const skin=gltf.skins[0]!,jointSet=new Set(skin.joints);
 if(jointSet.size!==skin.joints.length||skin.inverseBindMatrices===undefined)throw new ExecutionError('rig_bind_matrices_required');
 const meshNodes=gltf.nodes.filter(node=>node.mesh!==undefined);if(meshNodes.some(node=>node.skin!==0))throw new ExecutionError('rig_mesh_skin_binding_incomplete');
 const seen=new Set<string>();
 const bones:RigBone[]=skin.joints.map(index=>{
  const node=gltf.nodes[index];if(!node?.name||node.name.length>200||seen.has(node.name))throw new ExecutionError('rig_unique_original_bone_names_required');seen.add(node.name);
  const position=new Vector3(),rotation=new Quaternion(),scale=new Vector3();
  if(node.matrix)new Matrix4().fromArray(node.matrix).decompose(position,rotation,scale);else{position.fromArray(node.translation??[0,0,0]);rotation.fromArray(node.rotation??[0,0,0,1]);scale.fromArray(node.scale??[1,1,1]);}
  if(scale.toArray().some(value=>Math.abs(value-1)>0.0001)||Math.abs(rotation.length()-1)>0.00001)throw new ExecutionError('rig_rest_transform_incompatible');
  rotation.normalize();
  let parentIndex=gltf.nodes.findIndex(parent=>parent.children?.includes(index));
  while(parentIndex>=0&&!jointSet.has(parentIndex)){const ancestor=parentIndex;parentIndex=gltf.nodes.findIndex(parent=>parent.children?.includes(ancestor));}
  return {name:node.name,parent_name:jointSet.has(parentIndex)?gltf.nodes[parentIndex]!.name??null:null,rest_quaternion:rotation.toArray(),rest_translation:position.toArray(),rest_scale:scale.toArray()};
 });
 return {...normalized,skeleton:{coordinate_space:'joint_local_rest_delta' as const,bones,semantic_suggestions:suggestHumanoidMap(bones.map(bone=>bone.name)),mapping_status:'review_required' as const,joint_count:bones.length,bind_matrix_accessor:skin.inverseBindMatrices,deformation_quality:'requires_visual_review'}};
}
