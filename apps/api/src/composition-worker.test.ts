import {afterAll,beforeAll,describe,expect,it} from 'vitest';
import {mkdtemp,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import type {CompositionState,CompositionItem} from '@morpheus-wire/contracts';
import {renderComposition,compositionFilters} from './composition-worker.js';
import {mediaProcess,removeMediaScratch} from './media-process.js';
const id=(n:number)=>`00000000-0000-4000-8000-${String(n).padStart(12,'0')}`;
const clip:CompositionItem={id:id(1),track_id:id(2),artifact_id:id(3),artifact_revision_id:id(4),label:'Isolated renderer fixture',kind:'video',start_tick:0,duration_ticks:24000,source_in_tick:12000,gain_db:-6,muted:false,native_audio:true,opacity:1,fade_in_ticks:2400,fade_out_ticks:2400};
const state:CompositionState={schema_version:'1.0',tracks:[{id:id(2),kind:'video',name:'Video',muted:false}],items:[clip]};
describe('composition renderer against actual isolated media',()=>{
 let directory:string,source:string;const sources=[{id:id(3),revision_id:id(4),metadata:{has_audio:true}}];
 beforeAll(async()=>{directory=await mkdtemp(join(tmpdir(),'mw2-media-unit-'));source=join(directory,'source.mp4');await mediaProcess('ffmpeg',['-nostdin','-y','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=24:d=2','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',source]);});
 afterAll(async()=>{if(directory)await removeMediaScratch(directory);});
 it('renders trimmed, faded native audio at measured exact output frame count',async()=>{const original=await readFile(source);const output=await renderComposition(state,sources,[source],directory);expect(output.measured).toMatchObject({width:1280,height:720,frame_count:24,duration_ticks:24000,has_audio:true,video_codec:'h264',audio_codec:'aac'});expect(output.bytes.length).toBeGreaterThan(10000);expect(await readFile(source)).toEqual(original);},60000);
 it('keeps track order, source pins, mute, and half-open visibility in the render graph',()=>{const muted={...state,tracks:state.tracks.map(t=>({...t,muted:true}))};const result=compositionFilters(muted,sources,[source]);expect(result.audio).toBe(false);expect(result.filter).toContain("gte(t,0.000000)*lt(t,1.000000)");expect(()=>compositionFilters(state,[{...sources[0],revision_id:id(8)}],[source])).toThrow('composition_source_missing');});
 it('quantizes delivery to measured 24 fps while retaining requested subframe timing',async()=>{const output=await renderComposition({...state,items:[{...clip,duration_ticks:24500}]},sources,[source],directory);expect(output.measured.frame_count).toBe(25);expect(Math.abs(output.measured.duration_ticks-24500)).toBeLessThanOrEqual(1500);},60000);
});
