import {z} from 'zod';
const id=z.string().uuid(),tick=z.number().int().nonnegative().safe();
export const VideoCoverageSchema=z.object({entity_id:id,entity_revision_id:id,reference_id:id.nullable(),reference_revision_id:id.nullable(),start_tick:tick,end_tick:tick,visibility:z.enum(['visible','offscreen','unknown']),person:z.enum(['yes','no','unknown']),note:z.string().trim().max(2000)}).strict().superRefine((v,c)=>{
 if(v.end_tick<=v.start_tick)c.addIssue({code:'custom',message:'Coverage interval must have positive duration'});
 if((v.reference_id===null)!==(v.reference_revision_id===null))c.addIssue({code:'custom',message:'Reference identity and revision must be paired'});
});
export const VideoPlanSchema=z.object({master_artifact_id:id,master_artifact_revision_id:id,expected_storyboard_revision_id:id,segment_seconds:z.number().int().min(1).max(15),narrative_direction:z.string().trim().min(1).max(8000),coverage_reviewed:z.boolean(),coverage_review_note:z.string().trim().max(4000),coverage:z.array(VideoCoverageSchema).max(500)}).strict().superRefine((v,c)=>{if(v.coverage_reviewed&&!v.coverage_review_note)c.addIssue({code:'custom',path:['coverage_review_note'],message:'Describe the complete-master and entrance review'});});
export const VideoPreviewPlanSchema=z.object({expected_segment_revision_id:id,max_cost_usd:z.number().min(0.5).max(10),mode:z.literal('reference_only_preview'),acknowledge_no_animatic_or_continuation:z.literal(true)}).strict();
export const ApproveVideoPreviewSchema=z.object({expected_revision_id:id}).strict();
export type VideoCoverage=z.infer<typeof VideoCoverageSchema>;
/** Owner decision 2026-09-20 (DECISIONS.md D-SEEDANCE amendment): the synthetic route is bytedance/seedance-2.0-fast on Replicate, pinned to the probed version. */
export const SEEDANCE_MODEL={
 provider:'replicate',slug:'bytedance/seedance-2.0-fast',version:'8a876cb913d631d9a4d47b3f777df7326d5571f37c49ed020fdcf4103240b158',probed_at:'2026-09-20',probe:'verification/reviews/seedance-2-0-fast-probe.json',
 /** The published schema only says -1..15; the model itself rejected a 3 s request on 2026-09-20 (prediction 6drqzye97hrmy0d0qxc81j6gcw, error E006: "Duration must be between 4 and 15 seconds, or -1 for intelligent duration"). The live minimum is authoritative. */
 limits:{duration_seconds:{min:4,max:15,adaptive:-1,minimum_source:'live_rejection_E006_2026-09-20'},resolutions:['480p','720p'],aspect_ratios:['16:9','4:3','1:1','3:4','9:16','21:9','9:21','adaptive'],reference_images_max:9,reference_videos_max:3,reference_video_seconds_total_max:15,reference_audios_max:3},
 constraints:['image / last_frame_image cannot be combined with reference_images or reference_videos','last_frame_image requires image','reference_audios require at least one reference image or video','duration below 4 seconds is rejected at prediction time (E006) even though the schema minimum is -1'],
 output:'single mp4 uri; native synchronized audio when generate_audio is true',
 pricing:{source:'https://replicate.com/bytedance/seedance-2.0-fast',metric:'usd_per_output_second',tiers:{'video_in:480p':0.08,'non_video_in:480p':0.07,'video_in:720p':0.17,'non_video_in:720p':0.15},note:'The prediction response carries no cost. Spend is settled as measured output seconds times the matching tier.'},
} as const;
export type SeedanceResolution=(typeof SEEDANCE_MODEL.limits.resolutions)[number];
export function seedanceUsdPerSecond(resolution:SeedanceResolution,videoInputs:boolean){return SEEDANCE_MODEL.pricing.tiers[`${videoInputs?'video_in':'non_video_in'}:${resolution}`];}
export function seedanceEstimateUsd(seconds:number,resolution:SeedanceResolution,videoInputs:boolean){return Math.round(seconds*seedanceUsdPerSecond(resolution,videoInputs)*1e6)/1e6;}
export type SeedanceInputMapping={
 sent:{input:'animatic_segment'|'predecessor_clip'|'identity_reference'|'exact_prompt';field:string;prompt_token:string|null;detail:string}[];
 not_sent:{input:'terminal_frame'|'predecessor_clip';reason:string;detail:string}[];
 audio:'native_dialogue_and_effects';limits:{reference_images:{used:number;max:number};reference_videos:{used:number;max:number;seconds_used:number;seconds_max:number}};
};
/** Declares exactly how each required sequential-generation input maps onto the model. Nothing is dropped silently: every unsent input is listed with its reason. */
export function seedanceInputMapping(index:number,referenceCount:number,segmentSeconds:number,predecessorSeconds:number|null):SeedanceInputMapping{
 const sent:SeedanceInputMapping['sent']=[{input:'exact_prompt',field:'prompt',prompt_token:null,detail:'Style prefix, direction, timed reference legend, exact dialogue and camera/continuity notes.'},{input:'animatic_segment',field:'reference_videos[0]',prompt_token:'[Video1]',detail:'Clean animatic interval as the motion and camera reference.'}];
 const not_sent:SeedanceInputMapping['not_sent']=[];let videoSeconds=segmentSeconds,videos=1;
 if(index>0){if(predecessorSeconds!==null){sent.push({input:'predecessor_clip',field:'reference_videos[1]',prompt_token:'[Video2]',detail:'Machine-validated predecessor clip for continuity of characters, scene and motion.'});videoSeconds+=predecessorSeconds;videos++;}else not_sent.push({input:'predecessor_clip',reason:'predecessor_not_validated',detail:'The previous segment has no machine-validated clip yet; generation stays blocked until decode, duration and native audio pass.'});}
 for(let i=0;i<referenceCount;i++)sent.push({input:'identity_reference',field:`reference_images[${i}]`,prompt_token:`[Image${i+1}]`,detail:'Selected appearance plate for a visible subject.'});
 not_sent.push({input:'terminal_frame',reason:'first_frame_input_cannot_combine_with_reference_inputs',detail:'The model accepts a first-frame image only without reference images or videos; continuity is carried by the predecessor clip instead.'});
 return {sent,not_sent,audio:'native_dialogue_and_effects',limits:{reference_images:{used:referenceCount,max:SEEDANCE_MODEL.limits.reference_images_max},reference_videos:{used:videos,max:SEEDANCE_MODEL.limits.reference_videos_max,seconds_used:videoSeconds,seconds_max:SEEDANCE_MODEL.limits.reference_video_seconds_total_max}}};
}
export const VideoSegmentDispatchSchema=z.object({expected_segment_revision_id:id,max_cost_usd:z.number().min(0.1).max(10),resolution:z.enum(['480p','720p']),acknowledged_unsent_inputs:z.array(z.enum(['terminal_frame','predecessor_clip'])).max(2)}).strict();
export {machineValidateClip} from './clip-validation.js';
export const VIDEO_CAPABILITY_EVIDENCE={
 checked_at:'2026-09-20',
 seedance:{requested_model:SEEDANCE_MODEL.slug,provider:'replicate',exact_slug:SEEDANCE_MODEL.slug,version:SEEDANCE_MODEL.version,exact_model_status:'probe_passed',combined_inputs:'reference_videos_and_reference_images_accepted_together; first_frame_image_excluded_with_references',dispatch_enabled:true,source:SEEDANCE_MODEL.pricing.source,probe:SEEDANCE_MODEL.probe,fallback:{provider:'xai',slug:'grok-imagine-video-1.5',role:'live_action_person_visible',automatic_failover:false},note:'Owner decision 2026-09-20 locks bytedance/seedance-2.0-fast and replaces Seedance 2.5 Lite. Animatic segment and predecessor clip go in as reference videos, identity plates as reference images; the terminal frame is declared unsent. xAI is the live-action/person-visible fallback route, not a silent synthetic substitute.'},
 xai:{requested_model:'grok-imagine-video-1.5',provider:'xai',exact_model_status:'documented',role:'live_action_person_visible_fallback',reference_video:true,max_reference_images:7,max_reference_seconds:15,max_reference_resolution:'720p',animatic_plus_references:'documented_incompatible',predecessor_plus_animatic_plus_references:'not_established',sequential_dispatch_enabled:false,reference_source:'https://docs.x.ai/developers/model-capabilities/video/reference-to-video',extension_source:'https://docs.x.ai/developers/model-capabilities/video/extension',pricing_source:'https://docs.x.ai/developers/models/grok-imagine-video-1.5',note:'Owner 2026-09-20: xAI is the live-action/person-visible fallback, not automatic failover from Seedance. Reference-to-video cannot be combined with video editing. Full continuation inputs remain a release gate (X02).'},
} as const;
export function segmentIntervals(durationTicks:number,seconds:number){
 if(!Number.isSafeInteger(durationTicks)||durationTicks<=0||durationTicks%1000||!Number.isInteger(seconds)||seconds<1||seconds>15)throw new Error('video_segment_timing_invalid');
 const result:{index:number;start_tick:number;end_tick:number;duration_ticks:number}[]=[];
 for(let start=0;start<durationTicks;start+=seconds*24000)result.push({index:result.length,start_tick:start,end_tick:Math.min(durationTicks,start+seconds*24000),duration_ticks:Math.min(seconds*24000,durationTicks-start)});
 return result;
}
/** Media style is the first gate. Synthetic styles (illustrated in motion, animated, 3D) carry no real-person likeness and route to Seedance; person visibility only matters inside live action. */
export function videoRoute(mediaFormat:string,coverage:VideoCoverage[],reviewed:boolean){
 if(mediaFormat==='animated'||mediaFormat==='3d'||mediaFormat==='illustrated')return 'seedance' as const;
 if(mediaFormat!=='live_action')return 'incompatible_format' as const;
 if(coverage.some(row=>row.visibility==='visible'&&row.person==='yes'))return 'xai' as const;
 if(!reviewed||coverage.some(row=>row.visibility==='unknown'||row.visibility==='visible'&&row.person==='unknown'))return 'coverage_unknown' as const;
 return 'seedance' as const;
}
export function segmentCoverage(coverage:VideoCoverage[],start:number,end:number){return coverage.filter(row=>row.start_tick<end&&row.end_tick>start).map(row=>({...row,local_start_tick:Math.max(start,row.start_tick)-start,local_end_tick:Math.min(end,row.end_tick)-start}));}
export function sequentialReadiness(route:ReturnType<typeof videoRoute>,referenceCount:number,index:number,segmentSeconds=0){
 const issues:string[]=[];
 if(route==='seedance'){
  if(segmentSeconds<SEEDANCE_MODEL.limits.duration_seconds.min)issues.push('seedance_duration_below_minimum');
  if(referenceCount>SEEDANCE_MODEL.limits.reference_images_max)issues.push('seedance_reference_image_limit_exceeded');
  if(segmentSeconds*(index>0?2:1)>SEEDANCE_MODEL.limits.reference_video_seconds_total_max)issues.push('seedance_reference_video_seconds_exceeded');
 }
 if(route==='xai'){issues.push('xai_animatic_plus_identity_references_incompatible');if(referenceCount>7)issues.push('xai_reference_limit_exceeded');if(index>0)issues.push('combined_continuation_inputs_unverified');}
 if(route==='coverage_unknown')issues.push('full_interval_person_visibility_unresolved');
 if(route==='incompatible_format')issues.push('video_requires_animated_3d_or_live_action');
 return issues;
}
export type VideoPromptComponents={style_prefix:string;narrative_direction:string;reference_legend:{label:string;entity_name:string;appearance:string;start_seconds:number;end_seconds:number}[];events:{title:string;description:string}[];actions:string[];dialogue:{speaker:string;text:string;delivery:string;voice:string;start_seconds:number;end_seconds:number}[];camera:string;continuity:string;motion_reference?:string};
export function flattenVideoPrompt(p:VideoPromptComponents){
 return [p.style_prefix,`Cinematic direction: ${p.narrative_direction}`,
  ...(p.motion_reference?[p.motion_reference]:[]),
  `Visual references:\n${p.reference_legend.map(r=>`${r.label}: ${r.entity_name}. ${r.appearance} Applicable ${r.start_seconds.toFixed(3)}–${r.end_seconds.toFixed(3)} seconds.`).join('\n')||'No visual references supplied.'}`,
  `Scene and action:\n${p.events.map(e=>`${e.title}: ${e.description}`).join('\n')}\n${p.actions.join('\n')}`,
  `Exact dialogue and delivery:\n${p.dialogue.map(d=>`${d.start_seconds.toFixed(3)}–${d.end_seconds.toFixed(3)} seconds, ${d.speaker}: ${JSON.stringify(d.text)}. Delivery: ${d.delivery||'Unspecified'}. Voice: ${d.voice||'Unspecified'}.`).join('\n')||'No spoken dialogue is scheduled.'}`,
  `Camera: ${p.camera}\nContinuity: ${p.continuity}`,
  'Audio: dialogue, sound effects and atmosphere only; no background music. Preserve the exact scheduled words, speaker attribution, and timing. Do not introduce additional speech. Clean video only: no subtitles, captions, interface, labels, or watermarks.'
 ].join('\n\n');
}
