import {z} from 'zod';
import {TICKS_PER_SECOND} from './compiler-decisions.js';
const ticks=z.number().int().nonnegative().safe().max(86400*TICKS_PER_SECOND);
export const CompositionItemSchema=z.object({
 id:z.string().uuid(),track_id:z.string().uuid(),artifact_id:z.string().uuid(),artifact_revision_id:z.string().uuid(),
 label:z.string().trim().min(1).max(200),kind:z.enum(['video','audio','image']),
 start_tick:ticks,duration_ticks:ticks.refine(t=>t>0),source_in_tick:ticks,
 gain_db:z.number().min(-60).max(0),muted:z.boolean(),native_audio:z.boolean(),
 opacity:z.number().min(0).max(1),fade_in_ticks:ticks,fade_out_ticks:ticks,
 linked_item_id:z.string().uuid().optional(),
}).strict().superRefine((item,ctx)=>{
 if(item.start_tick+item.duration_ticks>86400*TICKS_PER_SECOND)ctx.addIssue({code:z.ZodIssueCode.custom,message:'The composition cannot exceed 24 hours'});
 if(item.fade_in_ticks+item.fade_out_ticks>item.duration_ticks)ctx.addIssue({code:z.ZodIssueCode.custom,path:['fade_out_ticks'],message:'Fades must fit within the placement'});
 if(item.kind==='image'&&item.source_in_tick!==0)ctx.addIssue({code:z.ZodIssueCode.custom,path:['source_in_tick'],message:'Still images have no source trim'});
});
export const CompositionStateSchema=z.object({schema_version:z.literal('1.0'),
 tracks:z.array(z.object({id:z.string().uuid(),name:z.string().trim().min(1).max(100),kind:z.enum(['video','audio']),muted:z.boolean()}).strict()).max(16),
 items:z.array(CompositionItemSchema).max(200),
}).strict().superRefine((value,ctx)=>{
 const tracks=new Map(value.tracks.map(t=>[t.id,t]));
 if(tracks.size!==value.tracks.length||new Set(value.items.map(i=>i.id)).size!==value.items.length)ctx.addIssue({code:z.ZodIssueCode.custom,message:'Timeline IDs must be unique'});
 for(const [index,item]of value.items.entries()){
  const track=tracks.get(item.track_id);
  if(!track||(track.kind==='audio'&&item.kind!=='audio')||(track.kind==='video'&&item.kind==='audio'))ctx.addIssue({code:z.ZodIssueCode.custom,path:['items',index,'track_id'],message:'Choose a compatible track'});
  if(item.linked_item_id){
   const partner=value.items.find(i=>i.id===item.linked_item_id);
   if(!partner||partner.id===item.id||partner.linked_item_id!==item.id||![item.kind,partner.kind].includes('video')||![item.kind,partner.kind].includes('audio')||item.start_tick!==partner.start_tick||item.duration_ticks!==partner.duration_ticks||(item.kind==='video'?item:partner).native_audio)
    ctx.addIssue({code:z.ZodIssueCode.custom,path:['items',index,'linked_item_id'],message:'Linked video and audio must share timing, refer to each other, and play the soundtrack only once'});
  }
 }
});
export const SaveCompositionSchema=z.object({expected_revision_id:z.string().uuid().nullable(),composition:CompositionStateSchema}).strict();
export type CompositionState=z.infer<typeof CompositionStateSchema>;
export type CompositionItem=z.infer<typeof CompositionItemSchema>;
export const compositionDuration=(state:CompositionState)=>Math.max(0,...state.items.map(i=>i.start_tick+i.duration_ticks));
export function placementAt(item:CompositionItem,tick:number){
 const local=tick-item.start_tick;
 if(local<0||local>=item.duration_ticks)return null;
 const envelope=Math.min(1,item.fade_in_ticks?local/item.fade_in_ticks:1,item.fade_out_ticks?(item.duration_ticks-local)/item.fade_out_ticks:1);
 return {source_tick:item.source_in_tick+local,opacity:item.opacity*envelope,gain:item.muted?0:10**(item.gain_db/20)*envelope};
}
export function splitPlacement(item:CompositionItem,atTick:number,newId:string):[CompositionItem,CompositionItem]{
 const local=atTick-item.start_tick;if(local<=0||local>=item.duration_ticks)throw new Error('Place the playhead inside the selected item.');
 return [CompositionItemSchema.parse({...item,duration_ticks:local,fade_in_ticks:Math.min(item.fade_in_ticks,local),fade_out_ticks:0}),CompositionItemSchema.parse({...item,id:newId,start_tick:atTick,source_in_tick:item.kind==='image'?0:item.source_in_tick+local,duration_ticks:item.duration_ticks-local,fade_in_ticks:0,fade_out_ticks:Math.min(item.fade_out_ticks,item.duration_ticks-local)})];
}
export function removePlacement(state:CompositionState,id:string,ripple:boolean):CompositionState{
 const removed=state.items.find(i=>i.id===id);if(!removed)return state;
 const removedIds=new Set([id,...(removed.linked_item_id?[removed.linked_item_id]:[])]),tracks=new Set(state.items.filter(i=>removedIds.has(i.id)).map(i=>i.track_id));
 const shift=new Set(ripple?state.items.filter(i=>!removedIds.has(i.id)&&tracks.has(i.track_id)&&i.start_tick>=removed.start_tick+removed.duration_ticks).flatMap(i=>[i.id,...(i.linked_item_id?[i.linked_item_id]:[])]):[]);
 return {...state,items:state.items.filter(i=>!removedIds.has(i.id)).map(i=>shift.has(i.id)?{...i,start_tick:i.start_tick-removed.duration_ticks}:i)};
}

export type CompositionSource={id:string;revision_id:string;media_type:string;metadata:{duration_ticks?:number|null;has_audio?:boolean;name?:string;[key:string]:unknown}};
export function validateCompositionSources(state:CompositionState,sources:readonly CompositionSource[]):CompositionState{
 const parsed=CompositionStateSchema.parse(state);
 for(const item of parsed.items){
  const source=sources.find(s=>s.id===item.artifact_id&&s.revision_id===item.artifact_revision_id);
  if(!source)throw new Error(`The pinned source for “${item.label}” is unavailable. Reload the media library.`);
  const kind=source.media_type.split('/')[0];
  if(kind!==item.kind&&!(item.kind==='audio'&&kind==='video'&&source.metadata.has_audio))throw new Error(`Choose a compatible ${item.kind} source.`);
  if(item.kind!=='image'&&(!Number.isSafeInteger(source.metadata.duration_ticks)||item.source_in_tick+item.duration_ticks>source.metadata.duration_ticks!))throw new Error(`“${item.label}” extends beyond its source. Shorten its duration or choose longer media.`);
 }
 return parsed;
}
export function replacePlacementSource(state:CompositionState,id:string,source:CompositionSource,sources:readonly CompositionSource[]):CompositionState{
 const item=state.items.find(i=>i.id===id);if(!item)throw new Error('Select a placement to replace.');
 return validateCompositionSources({...state,items:state.items.map(i=>i.id===id?{...i,artifact_id:source.id,artifact_revision_id:source.revision_id,label:source.metadata.name??i.label}:i)},sources);
}
export function reorderCompositionTrack(state:CompositionState,id:string,direction:'up'|'down'):CompositionState{
 const from=state.tracks.findIndex(t=>t.id===id),to=from+(direction==='up'?1:-1);
 if(from<0||to<0||to>=state.tracks.length)return state;
 const tracks=[...state.tracks];[tracks[from],tracks[to]]=[tracks[to]!,tracks[from]!];return {...state,tracks};
}
export function patchCompositionPlacement(state:CompositionState,id:string,patch:Partial<CompositionItem>):CompositionState{
 const item=state.items.find(i=>i.id===id);if(!item)return state;
 const sourceDelta=patch.source_in_tick===undefined?0:patch.source_in_tick-item.source_in_tick;
 return {...state,items:state.items.map(i=>i.id===id?{...i,...patch}:i.id===item.linked_item_id?{...i,...(patch.start_tick===undefined?{}:{start_tick:patch.start_tick}),...(patch.duration_ticks===undefined?{}:{duration_ticks:patch.duration_ticks}),source_in_tick:i.source_in_tick+sourceDelta}:i)};
}
export function linkCompositionAudio(state:CompositionState,videoId:string,audioId:string):CompositionState{
 const video=state.items.find(i=>i.id===videoId),audio=state.items.find(i=>i.id===audioId);
 if(!video||video.kind!=='video'||!audio||audio.kind!=='audio'||video.linked_item_id||audio.linked_item_id)throw new Error('Choose an unlinked video and audio placement.');
 if(video.start_tick!==audio.start_tick||video.duration_ticks!==audio.duration_ticks)throw new Error('Align the video and audio start and duration before linking.');
 return CompositionStateSchema.parse({...state,items:state.items.map(i=>i.id===videoId?{...i,linked_item_id:audioId,native_audio:false}:i.id===audioId?{...i,linked_item_id:videoId}:i)});
}
export function unlinkCompositionAudio(state:CompositionState,id:string):CompositionState{
 const item=state.items.find(i=>i.id===id);if(!item?.linked_item_id)return state;
 return {...state,items:state.items.map(i=>{if(i.id!==id&&i.id!==item.linked_item_id)return i;const {linked_item_id,...unlinked}=i;return unlinked;})};
}
export function separateCompositionAudio(state:CompositionState,id:string,newItemId:string,newTrackId:string,sources:readonly CompositionSource[]):CompositionState{
 const item=state.items.find(i=>i.id===id),source=sources.find(s=>s.id===item?.artifact_id&&s.revision_id===item?.artifact_revision_id);
 if(!item||item.kind!=='video'||item.linked_item_id||!source?.metadata.has_audio)throw new Error('This video has no available native soundtrack to separate.');
 let tracks=state.tracks,track=tracks.find(t=>t.kind==='audio');
 if(!track){track={id:newTrackId,name:'Audio 1',kind:'audio',muted:false};tracks=[...tracks,track];}
 const audio:CompositionItem={...item,id:newItemId,kind:'audio',track_id:track.id,label:`${item.label} — mixed soundtrack`,opacity:1,native_audio:false};
 return validateCompositionSources(linkCompositionAudio({...state,tracks,items:[...state.items,audio]},id,newItemId),sources);
}
export function splitCompositionPlacement(state:CompositionState,id:string,atTick:number,newIds:[string,string]):CompositionState{
 const item=state.items.find(i=>i.id===id);if(!item)throw new Error('Select a placement to split.');
 const partner=state.items.find(i=>i.id===item.linked_item_id),parts=splitPlacement(item,atTick,newIds[0]);
 const partnerParts=partner?splitPlacement(partner,atTick,newIds[1]):null;
 if(partnerParts){parts[1].linked_item_id=partnerParts[1].id;partnerParts[1].linked_item_id=parts[1].id;}
 return CompositionStateSchema.parse({...state,items:state.items.flatMap(i=>i.id===id?parts:partnerParts&&i.id===partner?.id?partnerParts:[i])});
}
