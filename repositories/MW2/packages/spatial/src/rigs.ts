import {z} from 'zod';
import {Bone,Quaternion,type Object3D} from 'three';
const id=z.string().uuid(),finite=z.number().finite(),vector=z.tuple([finite,finite,finite]),quaternion=z.tuple([finite,finite,finite,finite]).refine(q=>Math.abs(Math.hypot(...q)-1)<0.000001,'Joint quaternion must be normalized');
export const RigPoseSchema=z.object({rig_id:id,rig_revision_id:id,joints:z.array(z.object({node_name:z.string().min(1).max(200),quaternion}).strict()).max(256)}).strict().refine(p=>new Set(p.joints.map(j=>j.node_name)).size===p.joints.length,'A joint may only have one local rest delta');
export const RuntimeRigProfileSchema=z.object({id,revision_id:id,representation_id:id,representation_revision_id:id,artifact_id:id,artifact_revision_id:id,profile:z.object({coordinate_space:z.literal('joint_local_rest_delta'),mapping_status:z.literal('reviewed'),bones:z.array(z.object({name:z.string().min(1).max(200),parent_name:z.string().nullable(),rest_quaternion:quaternion,rest_translation:vector,rest_scale:vector})).min(1).max(256),semantic_map:z.record(z.string()),joint_limits:z.record(z.object({max_rest_angle_radians:z.number().min(0).max(Math.PI)}))})});
export type RigPose=z.infer<typeof RigPoseSchema>;
export type RuntimeRigProfile=z.infer<typeof RuntimeRigProfileSchema>;
export type LoadedRigProfiles=Map<string,RuntimeRigProfile>;
type ModelIdentity={representation_id:string;representation_revision_id:string;artifact_id:string;artifact_revision_id:string};
export function validateRigPose(pose:RigPose,input:RuntimeRigProfile,model:ModelIdentity){
 const profile=RuntimeRigProfileSchema.parse(input);RigPoseSchema.parse(pose);
 if(profile.id!==pose.rig_id||profile.revision_id!==pose.rig_revision_id||Object.entries(model).some(([key,value])=>key!=='kind'&&value!==profile[key as keyof ModelIdentity]))throw new Error('rig_profile_identity_mismatch');
 const names=new Set(profile.profile.bones.map(b=>b.name));if(names.size!==profile.profile.bones.length)throw new Error('rig_profile_duplicate_bone');
 for(const bone of profile.profile.bones)if(bone.parent_name&&!names.has(bone.parent_name))throw new Error('rig_profile_parent_unavailable');
 for(const joint of pose.joints){if(!names.has(joint.node_name))throw new Error('rig_joint_unavailable');const limit=profile.profile.joint_limits[joint.node_name];if(!limit)throw new Error('rig_joint_limit_unreviewed');const angle=2*Math.acos(Math.min(1,Math.abs(joint.quaternion[3])));if(angle>limit.max_rest_angle_radians+0.000001)throw new Error('rig_joint_limit_exceeded');}
 return profile;
}
/** Apply only reviewed local rest deltas to the independent SkeletonUtils clone. */
export function applyRigPose(root:Object3D,pose:RigPose,record:RuntimeRigProfile,model:ModelIdentity){
 const {profile}=validateRigPose(pose,record,model),bones=new Map<string,Bone>();
 root.traverse(object=>{if(object instanceof Bone){const name=String(object.userData.gltf_source_name??object.name);if(bones.has(name))throw new Error('rig_asset_duplicate_bone');bones.set(name,object);}});
 if(bones.size!==profile.bones.length)throw new Error('rig_profile_bone_count_mismatch');
 for(const rest of profile.bones){
  const bone=bones.get(rest.name);if(!bone)throw new Error('rig_asset_bone_unavailable');
  let parent=bone.parent;while(parent&&!(parent instanceof Bone))parent=parent.parent;const parentName=parent?String(parent.userData.gltf_source_name??parent.name):null;if(parentName!==rest.parent_name)throw new Error('rig_asset_hierarchy_mismatch');
  if(1-Math.abs(bone.quaternion.dot(new Quaternion(...rest.rest_quaternion)))>0.000001||bone.position.toArray().some((v,i)=>Math.abs(v-rest.rest_translation[i]!)>0.0001)||bone.scale.toArray().some((v,i)=>Math.abs(v-rest.rest_scale[i]!)>0.0001))throw new Error('rig_asset_rest_transform_mismatch');
 }
 for(const joint of pose.joints){const bone=bones.get(joint.node_name)!,rest=profile.bones.find(b=>b.name===joint.node_name)!;bone.quaternion.fromArray(rest.rest_quaternion).multiply(new Quaternion(...joint.quaternion));bone.updateMatrix();}
 root.updateMatrixWorld(true);
}
