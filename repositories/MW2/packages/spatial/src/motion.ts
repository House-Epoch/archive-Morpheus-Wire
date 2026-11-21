import { z } from 'zod';
import { Quaternion,Vector3 } from 'three';
import { QuaternionSchema,Vector3Schema,SceneDraftSchema,type SceneDraft } from './contracts.js';
const key=z.object({tick:z.number().int().nonnegative().safe(),position:Vector3Schema,quaternion:QuaternionSchema}).strict();
export const MotionTrackSchema=z.object({id:z.string().uuid(),entry_id:z.string().uuid(),target:z.enum(['camera','instance_root']),instance_id:z.string().uuid().nullable(),interpolation:z.enum(['linear','smoothstep','hold']),keys:z.array(key).min(2).max(1000)}).strict().superRefine((track,ctx)=>{
 if((track.target==='instance_root')!==(track.instance_id!==null))ctx.addIssue({code:'custom',path:['instance_id'],message:'An instance root track requires an instance identity; a camera track must not have one'});
 for(let i=1;i<track.keys.length;i++)if(track.keys[i]!.tick<=track.keys[i-1]!.tick)ctx.addIssue({code:'custom',path:['keys',i,'tick'],message:'Keys must be strictly ordered on playback time'});
 if(track.keys[0]!.tick!==0)ctx.addIssue({code:'custom',path:['keys',0,'tick'],message:'First key must pin the entry start'});
});
export const MotionPlanSchema=z.object({schema_version:z.literal('1.0'),evaluator_version:z.literal('msr-motion-1.0.0'),storyboard_revision_id:z.string().uuid(),tracks:z.array(MotionTrackSchema).max(500)}).strict().superRefine((plan,ctx)=>{
 const targets=new Set<string>(),ids=new Set<string>();for(const [i,track] of plan.tracks.entries()){
  const target=`${track.entry_id}:${track.target}:${track.instance_id}`;
  if(targets.has(target))ctx.addIssue({code:'custom',path:['tracks',i],message:'Conflicting tracks target the same object in one entry'});targets.add(target);
  if(ids.has(track.id))ctx.addIssue({code:'custom',path:['tracks',i,'id'],message:'Duplicate motion track identity'});ids.add(track.id);
 }
});
export type MotionTrack=z.infer<typeof MotionTrackSchema>;
export type MotionPlan=z.infer<typeof MotionPlanSchema>;
export function evaluateMotionFrame(input:SceneDraft,tracks:MotionTrack[],tick:number):SceneDraft{
 const state=SceneDraftSchema.parse(structuredClone(input));
 if(!Number.isSafeInteger(tick)||tick<0)throw new Error('invalid_motion_tick');
 for(const track of tracks){
  const parsed=MotionTrackSchema.parse(track);let left=parsed.keys[0]!,right=parsed.keys[parsed.keys.length-1]!;
  if(tick>=right.tick)left=right;else for(let i=1;i<parsed.keys.length;i++)if(parsed.keys[i]!.tick>=tick){left=parsed.keys[i-1]!;right=parsed.keys[i]!;break;}
  let t=right.tick===left.tick?0:Math.max(0,Math.min(1,(tick-left.tick)/(right.tick-left.tick)));if(parsed.interpolation==='hold')t=t===1?1:0;else if(parsed.interpolation==='smoothstep')t=t*t*(3-2*t);
  const position=new Vector3().fromArray(left.position).lerp(new Vector3().fromArray(right.position),t).toArray();const quaternion=new Quaternion().fromArray(left.quaternion).slerp(new Quaternion().fromArray(right.quaternion),t).toArray();
  if(parsed.target==='camera'){state.camera.position=position;state.camera.quaternion=quaternion;}else{const instance=state.nodes.find(node=>node.id===parsed.instance_id);if(!instance)throw new Error('motion_instance_missing');instance.transform.position=position;instance.transform.quaternion=quaternion;}
 }
 return state;
}
/** Continuous storyboard boundaries keep the same evaluator across the join; hold/cut remain discrete. */
export function continuousBoundary(previous:{transition:string}|undefined){
 return previous?.transition==='continuous';
}
