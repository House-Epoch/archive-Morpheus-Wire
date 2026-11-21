import {describe,it,expect} from 'vitest';
import sharp from 'sharp';
import {HUMANOID_JOINTS,RigReviewSchema,RigProfileSchema,suggestHumanoidMap} from '@morpheus-wire/contracts';
import {buildMeshyRigRequest} from './meshy-provider.js';
import {encodeGlb} from './glb.js';
import {normalizeRiggedGlb} from './rig-validation.js';
const names=['Hips','Spine','Neck','Head','LeftArm','LeftForeArm','LeftHand','RightArm','RightForeArm','RightHand','LeftUpLeg','LeftLeg','LeftFoot','RightUpLeg','RightLeg','RightFoot'].map(name=>`mixamorig:${name}`);
async function binaryRig(){
 // Isolated binary validator fixture. Never uploaded or used as a generated application artifact.
 const png=await sharp({create:{width:4,height:4,channels:3,background:'#435567'}}).png().toBuffer();
 const chunks=[Buffer.from(new Float32Array([-.5,0,0,.5,0,0,0,2,0]).buffer),Buffer.from(new Float32Array([0,0,1,0,0,1,0,0,1]).buffer),Buffer.from(new Float32Array([0,0,1,0,.5,1]).buffer),Buffer.from(new Uint16Array(12).buffer),Buffer.from(new Float32Array([1,0,0,0,1,0,0,0,1,0,0,0]).buffer),Buffer.from(new Float32Array(Array.from({length:16},()=>[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]).flat()).buffer),png];
 let offset=0;const bufferViews=chunks.map((chunk,index)=>{const view={buffer:0,byteOffset:offset,byteLength:chunk.length,...(index<5?{target:34962}:{})};offset+=chunk.length;return view;}),binary=Buffer.concat(chunks);
 const nodes:Array<{name?:string;mesh?:number;skin?:number;children?:number[]}>=[{mesh:0,skin:0},...names.map((name,index)=>({name,...(index===0?{children:Array.from({length:15},(_,i)=>i+2)}:{})}))];
 const json={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0,1]}],nodes,buffers:[{byteLength:binary.length}],bufferViews,accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-.5,0,0],max:[.5,2,0]},{bufferView:1,componentType:5126,count:3,type:'VEC3'},{bufferView:2,componentType:5126,count:3,type:'VEC2'},{bufferView:3,componentType:5123,count:3,type:'VEC4'},{bufferView:4,componentType:5126,count:3,type:'VEC4'},{bufferView:5,componentType:5126,count:16,type:'MAT4'}],images:[{bufferView:6,mimeType:'image/png'}],textures:[{source:0}],materials:[{pbrMetallicRoughness:{baseColorTexture:{index:0},metallicFactor:0}}],meshes:[{primitives:[{attributes:{POSITION:0,NORMAL:1,TEXCOORD_0:2,JOINTS_0:3,WEIGHTS_0:4},material:0}]}],skins:[{joints:Array.from({length:16},(_,i)=>i+1),inverseBindMatrices:5,skeleton:1}]};
 return {json,binary,bytes:encodeGlb(json,binary)};
}
describe('humanoid rig validation and explicit review',()=>{
 it('uses the retained modeling task with explicit measured height and no substituted mesh input',()=>{
  expect(buildMeshyRigRequest('retained-model-task',1.75)).toEqual({input_task_id:'retained-model-task',height_meters:1.75});expect(()=>buildMeshyRigRequest('',1.75)).toThrow('rigging_input_invalid');expect(()=>buildMeshyRigRequest('task',0)).toThrow('rigging_input_invalid');
 });
 it('preserves original bone names and marks actual valid skin bytes as awaiting visual review',async()=>{
  const fixture=await binaryRig(),result=await normalizeRiggedGlb(fixture.bytes,1.8);
  expect(result.skeleton.bones).toHaveLength(16);expect(result.skeleton.bones[1]?.parent_name).toBe('mixamorig:Hips');expect(result.skeleton.mapping_status).toBe('review_required');expect(result.skeleton.semantic_suggestions.left_forearm).toBe('mixamorig:LeftForeArm');expect(result.bounds.max[1]).toBeCloseTo(1.8);
 });
 it('rejects duplicate bones and missing inverse bind evidence despite well formed GLB bytes',async()=>{
  const fixture=await binaryRig();fixture.json.nodes[2]!.name=fixture.json.nodes[1]!.name!;await expect(normalizeRiggedGlb(encodeGlb(fixture.json,fixture.binary),1.8)).rejects.toThrow('rig_unique_original_bone_names_required');
  const missing=await binaryRig();delete (missing.json.skins[0] as {inverseBindMatrices?:number}).inverseBindMatrices;await expect(normalizeRiggedGlb(encodeGlb(missing.json,missing.binary),1.8)).rejects.toThrow('rig_bind_matrices_required');
 });
 it('requires complete unique mappings, known bones, limits, and explicit review evidence',async()=>{
  const fixture=await binaryRig(),result=await normalizeRiggedGlb(fixture.bytes,1.8),semantic_map=suggestHumanoidMap(names),joint_limits=Object.fromEntries(names.map(name=>[name,{max_rest_angle_radians:Math.PI/4}]));
  const review={expected_rig_revision_id:'00000000-0000-4000-8000-000000000001',semantic_map,joint_limits,rest_pose_viewed:true,limb_mapping_checked:true,skin_deformation_checked:true,reason:'Isolated validation fixture'};
  expect(Object.keys(semantic_map)).toHaveLength(HUMANOID_JOINTS.length);expect(RigReviewSchema.safeParse(review).success).toBe(true);expect(RigReviewSchema.safeParse({...review,skin_deformation_checked:false}).success).toBe(false);
  expect(RigReviewSchema.safeParse({...review,semantic_map:{...semantic_map,left_hand:semantic_map.right_hand}}).success).toBe(false);
  const profile={coordinate_space:'joint_local_rest_delta',bones:result.skeleton.bones,semantic_map,joint_limits,mapping_status:'reviewed'};expect(RigProfileSchema.safeParse(profile).success).toBe(true);expect(RigProfileSchema.safeParse({...profile,semantic_map:{...semantic_map,head:'MissingBone'}}).success).toBe(false);expect(suggestHumanoidMap([...names,'LeftArm']).left_upper_arm).toBeUndefined();
 });
});
