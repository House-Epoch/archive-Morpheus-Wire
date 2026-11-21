import {describe,it,expect} from 'vitest';
import {CompositionStateSchema,splitPlacement,placementAt,removePlacement,separateCompositionAudio,unlinkCompositionAudio,linkCompositionAudio,replacePlacementSource,reorderCompositionTrack,patchCompositionPlacement,splitCompositionPlacement,validateCompositionSources,type CompositionItem,type CompositionState} from './composition.js';
const id=(n:number)=>`00000000-0000-4000-8000-${String(n).padStart(12,'0')}`;
const item:CompositionItem={id:id(1),track_id:id(2),artifact_id:id(3),artifact_revision_id:id(4),label:'Isolated unit clip',kind:'video',start_tick:24000,duration_ticks:96000,source_in_tick:48000,gain_db:0,muted:false,native_audio:true,opacity:1,fade_in_ticks:24000,fade_out_ticks:24000};
describe('non-destructive composition timing',()=>{
 it('uses half-open presentation intervals and exact source mapping',()=>{expect(placementAt(item,23999)).toBeNull();expect(placementAt(item,120000)).toBeNull();expect(placementAt(item,48000)).toEqual({source_tick:72000,opacity:1,gain:1});expect(placementAt(item,36000)?.gain).toBe(.5);});
 it('splits source ranges without duplicating or mutating source identity',()=>{const [left,right]=splitPlacement(item,72000,id(5));expect(left.duration_ticks+right.duration_ticks).toBe(item.duration_ticks);expect(left.source_in_tick+left.duration_ticks).toBe(right.source_in_tick);expect(right.artifact_id).toBe(item.artifact_id);expect(right.artifact_revision_id).toBe(item.artifact_revision_id);expect(()=>splitPlacement(item,24000,id(5))).toThrow();});
 it('applies explicit ripple only to following placements on the same track',()=>{const next={...item,id:id(6),start_tick:120000},other={...next,id:id(7),track_id:id(8)};const state={schema_version:'1.0' as const,tracks:[],items:[item,next,other]};expect(removePlacement(state,item.id,true).items.map(i=>i.start_tick)).toEqual([24000,120000]);expect(removePlacement(state,item.id,false).items.map(i=>i.start_tick)).toEqual([120000,120000]);});
 it('rejects incompatible tracks and duplicate placement identities',()=>{const state={schema_version:'1.0',tracks:[{id:id(2),kind:'audio',name:'Audio',muted:false}],items:[item]};expect(CompositionStateSchema.safeParse(state).success).toBe(false);expect(CompositionStateSchema.safeParse({...state,tracks:[{...state.tracks[0],kind:'video'}],items:[item,item]}).success).toBe(false);});
});

describe('linked soundtrack and validated replacement',()=>{
 const source={id:id(3),revision_id:id(4),media_type:'video/mp4',metadata:{duration_ticks:240000,has_audio:true}};
 const state:CompositionState={schema_version:'1.0',tracks:[{id:id(2),kind:'video',name:'Video 1',muted:false}],items:[item]};
 const separate=()=>separateCompositionAudio(state,item.id,id(20),id(21),[source]);
 it('separates one mixed soundtrack without duplicating bytes or playing native audio twice',()=>{
  const linked=separate(),[video,audio]=linked.items;
  expect(video?.native_audio).toBe(false);expect(video?.linked_item_id).toBe(audio?.id);expect(audio?.linked_item_id).toBe(video?.id);
  expect(audio?.artifact_id).toBe(source.id);expect(audio?.artifact_revision_id).toBe(source.revision_id);expect(audio?.kind).toBe('audio');expect(state.items[0]?.native_audio).toBe(true);
  expect(()=>separateCompositionAudio(state,item.id,id(20),id(21),[{...source,metadata:{...source.metadata,has_audio:false}}])).toThrow(/no available native soundtrack/);
 });
 it('moves, trims, splits and removes linked pairs atomically',()=>{
  const linked=patchCompositionPlacement(separate(),item.id,{start_tick:48000,source_in_tick:24000,duration_ticks:72000});
  expect(linked.items.map(i=>[i.start_tick,i.source_in_tick,i.duration_ticks])).toEqual([[48000,24000,72000],[48000,24000,72000]]);
  const split=splitCompositionPlacement(linked,item.id,96000,[id(30),id(31)]);
  expect(split.items).toHaveLength(4);expect(split.items.find(i=>i.id===id(30))?.linked_item_id).toBe(id(31));
  expect(split.items.find(i=>i.id===id(31))?.source_in_tick).toBe(72000);
  const removed=removePlacement(split,item.id,true);expect(removed.items).toHaveLength(2);expect(removed.items.map(i=>i.start_tick)).toEqual([48000,48000]);expect(CompositionStateSchema.safeParse(removed).success).toBe(true);
 });
 it('unlinks without restoring duplicate native audio, then relinks only aligned placements',()=>{
  const unlinked=unlinkCompositionAudio(separate(),item.id);expect(unlinked.items.every(i=>!i.linked_item_id)).toBe(true);expect(unlinked.items[0]?.native_audio).toBe(false);
  expect(linkCompositionAudio(unlinked,item.id,id(20)).items[0]?.linked_item_id).toBe(id(20));
  const moved=patchCompositionPlacement(unlinked,item.id,{start_tick:1000});expect(moved.items[1]?.start_tick).toBe(item.start_tick);expect(()=>linkCompositionAudio(moved,item.id,id(20))).toThrow(/Align/);
 });
 it('replaces only the selected visual, retaining its source mapping and the old linked soundtrack',()=>{
  const replacement={...source,id:id(40),revision_id:id(41),metadata:{duration_ticks:240000,has_audio:false,name:'Replacement visual'}};
  const result=replacePlacementSource(separate(),item.id,replacement,[source,replacement]);
  expect(result.items[0]).toMatchObject({artifact_id:replacement.id,source_in_tick:item.source_in_tick,start_tick:item.start_tick,duration_ticks:item.duration_ticks,native_audio:false});
  expect(result.items[1]?.artifact_id).toBe(source.id);expect(result.items[1]?.artifact_revision_id).toBe(source.revision_id);
  expect(()=>replacePlacementSource(separate(),item.id,{...replacement,metadata:{duration_ticks:48000}},[source,{...replacement,metadata:{duration_ticks:48000}}])).toThrow(/extends beyond/);
  expect(()=>replacePlacementSource(state,item.id,{...replacement,media_type:'image/png'},[source,{...replacement,media_type:'image/png'}])).toThrow(/compatible video/);
 });
 it('checks both linked source bounds and rejects malformed pair identities or double audio',()=>{
  expect(()=>validateCompositionSources(patchCompositionPlacement(separate(),item.id,{source_in_tick:200000}),[source])).toThrow(/extends beyond/);
  const linked=separate();expect(CompositionStateSchema.safeParse({...linked,items:linked.items.map(i=>i.id===item.id?{...i,native_audio:true}:i)}).success).toBe(false);
  expect(CompositionStateSchema.safeParse({...linked,items:[linked.items[0]]}).success).toBe(false);
 });
 it('reorders compositing tracks without retiming placements or changing source pins',()=>{
  const initial={...state,tracks:[...state.tracks,{id:id(50),kind:'video' as const,name:'Video 2',muted:false}]};const moved=reorderCompositionTrack(initial,id(2),'up');
  expect(moved.tracks.map(t=>t.id)).toEqual([id(50),id(2)]);expect(moved.items).toEqual(state.items);expect(reorderCompositionTrack(moved,id(2),'up')).toBe(moved);
 });
});
