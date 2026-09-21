import type postgres from 'postgres';
import {RuntimeRigProfileSchema,validateRigPose,type LoadedRigProfiles,type SceneDraft} from '@morpheus-wire/spatial';
import {DomainError} from './core.js';
export async function authorizedRigProfiles(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string,scene:SceneDraft):Promise<LoadedRigProfiles>{
 const profiles:LoadedRigProfiles=new Map();
 for(const node of scene.nodes){
  if(!node.rig_pose)continue;if(node.geometry.kind!=='model')throw new DomainError(409,'rig_pose_requires_model');
  let profile=profiles.get(node.rig_pose.rig_revision_id);
  if(!profile){const [row]=await sql`select * from rig_profiles where account_id=${accountId} and project_id=${projectId} and id=${node.rig_pose.rig_id} and revision_id=${node.rig_pose.rig_revision_id}`;if(!row)throw new DomainError(409,'reviewed_rig_profile_unavailable');profile=RuntimeRigProfileSchema.parse(row);profiles.set(profile.revision_id,profile);}
  try{validateRigPose(node.rig_pose,profile,node.geometry);}catch(error){throw new DomainError(422,error instanceof Error?error.message:'rig_pose_invalid');}
 }
 return profiles;
}
