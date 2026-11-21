import {z} from 'zod';
export const HUMANOID_JOINTS=['hips','spine','neck','head','left_upper_arm','left_forearm','left_hand','right_upper_arm','right_forearm','right_hand','left_thigh','left_shin','left_foot','right_thigh','right_shin','right_foot'] as const;
export const RiggingPlanSchema=z.object({representation_id:z.string().uuid(),expected_representation_revision_id:z.string().uuid(),humanoid_confirmed:z.literal(true),limbs_clear:z.literal(true),review_note:z.string().trim().min(1).max(4000),max_native_credits:z.number().int().min(5).max(100)}).strict();
export const RigReviewSchema=z.object({expected_rig_revision_id:z.string().uuid(),semantic_map:z.record(z.enum(HUMANOID_JOINTS),z.string().min(1).max(200)),joint_limits:z.record(z.string().min(1).max(200),z.object({max_rest_angle_radians:z.number().positive().max(Math.PI)}).strict()),rest_pose_viewed:z.literal(true),limb_mapping_checked:z.literal(true),skin_deformation_checked:z.literal(true),reason:z.string().trim().min(1).max(4000)}).strict().superRefine((value,ctx)=>{
 for(const key of HUMANOID_JOINTS)if(!value.semantic_map[key])ctx.addIssue({code:'custom',path:['semantic_map',key],message:'Every required humanoid joint must be mapped'});
 const bones=Object.values(value.semantic_map);if(new Set(bones).size!==bones.length)ctx.addIssue({code:'custom',path:['semantic_map'],message:'Semantic joints must map to distinct bones'});
 for(const bone of bones)if(!value.joint_limits[bone])ctx.addIssue({code:'custom',path:['joint_limits',bone],message:'A supported rest-angle limit is required for each mapped joint'});
});
const scalar=z.number().finite(),vector=z.tuple([scalar,scalar,scalar]),quaternion=z.tuple([scalar,scalar,scalar,scalar]).refine(q=>Math.abs(Math.hypot(...q)-1)<0.00001);
export const RigBoneSchema=z.object({name:z.string().min(1),parent_name:z.string().nullable(),rest_quaternion:quaternion,rest_translation:vector,rest_scale:vector}).strict();
export const RigProfileSchema=z.object({coordinate_space:z.literal('joint_local_rest_delta'),bones:z.array(RigBoneSchema).min(16).max(256),semantic_map:z.record(z.string(),z.string()),joint_limits:z.record(z.string(),z.object({max_rest_angle_radians:z.number().positive().max(Math.PI)}).strict()),mapping_status:z.literal('reviewed')}).strict().superRefine((value,ctx)=>{
 const names=new Set(value.bones.map(bone=>bone.name)),mapped=Object.values(value.semantic_map);
 if(names.size!==value.bones.length||new Set(mapped).size!==mapped.length)ctx.addIssue({code:'custom',message:'Bone names and semantic mappings must be unique'});
 for(const joint of HUMANOID_JOINTS){const bone=value.semantic_map[joint];if(!bone||!names.has(bone)||!value.joint_limits[bone])ctx.addIssue({code:'custom',path:['semantic_map',joint],message:'Required joint needs a known bone and reviewed limit'});}
 if(Object.keys(value.joint_limits).some(name=>!names.has(name)))ctx.addIssue({code:'custom',path:['joint_limits'],message:'Unknown bone limit'});
 for(const bone of value.bones)if((bone.parent_name&&!names.has(bone.parent_name))||bone.rest_scale.some(scale=>Math.abs(scale-1)>0.0001))ctx.addIssue({code:'custom',path:['bones'],message:'Invalid rest hierarchy or scale'});
});
export type RigBone=z.infer<typeof RigBoneSchema>;
export type RigProfile=z.infer<typeof RigProfileSchema>;
export function suggestHumanoidMap(names:string[]){
 const aliases:Record<string,string[]>={hips:['hips','pelvis'],spine:['spine','spine01'],neck:['neck','neck01'],head:['head'],left_upper_arm:['leftarm','leftupperarm','upperarml'],left_forearm:['leftforearm','leftlowerarm','lowerarml'],left_hand:['lefthand','handl'],right_upper_arm:['rightarm','rightupperarm','upperarmr'],right_forearm:['rightforearm','rightlowerarm','lowerarmr'],right_hand:['righthand','handr'],left_thigh:['leftupleg','leftthigh','thighl'],left_shin:['leftleg','leftshin','calfl'],left_foot:['leftfoot','footl'],right_thigh:['rightupleg','rightthigh','thighr'],right_shin:['rightleg','rightshin','calfr'],right_foot:['rightfoot','footr']};
 const result:Record<string,string>={};for(const joint of HUMANOID_JOINTS){const matches=names.filter(name=>aliases[joint]!.includes(name.toLowerCase().replace(/^mixamorig[:_]?/,'').replace(/[^a-z0-9]/g,'')));if(matches.length===1)result[joint]=matches[0]!;}return result;
}
