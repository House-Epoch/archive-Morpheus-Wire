import { existsSync } from 'node:fs';
import { mkdtemp,readFile,rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join,resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createHash } from 'node:crypto';
import puppeteer from 'puppeteer-core';
import { build } from 'esbuild';
import type { SceneDraft,MotionTrack,RuntimeRigProfile } from '@morpheus-wire/spatial';
export type RenderEntry={entry_id:string;duration_ticks:number;scene:SceneDraft;tracks:MotionTrack[]};
export function chromiumLaunchArgs(){
 return ['--no-sandbox','--disable-setuid-sandbox','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage'];
}
export function chromiumPath(){
 if(process.env.MW2_CHROMIUM_PATH){if(!existsSync(process.env.MW2_CHROMIUM_PATH))throw new Error('configured_chromium_not_found');return process.env.MW2_CHROMIUM_PATH;}
 const localRoot=process.env.LOCALAPPDATA;
 const programFiles=process.env.PROGRAMFILES;
 const programFilesX86=process.env['PROGRAMFILES(X86)'];
 const paths=['/usr/bin/chromium','/usr/bin/chromium-browser',
  ...(programFiles?[join(programFiles,'Google/Chrome/Application/chrome.exe'),join(programFiles,'Microsoft/Edge/Application/msedge.exe')]:['C:/Program Files/Google/Chrome/Application/chrome.exe','C:/Program Files/Microsoft/Edge/Application/msedge.exe']),
  ...(programFilesX86?[join(programFilesX86,'Microsoft/Edge/Application/msedge.exe'),join(programFilesX86,'Google/Chrome/Application/chrome.exe')]:['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe']),
  ...(localRoot?[join(localRoot,'Google/Chrome/Application/chrome.exe'),join(localRoot,'Microsoft/Edge/Application/msedge.exe')]:[])];
 const path=paths.find(p=>existsSync(p));if(!path)throw new Error('chromium_not_configured');return path;
}
async function run(executable:string,args:string[]){return new Promise<string>((accept,reject)=>{const child=spawn(executable,args,{windowsHide:true,shell:false});let result='';child.stdout.on('data',data=>{result+=data.toString();});child.on('error',reject);child.on('close',code=>code===0?accept(result):reject(new Error('media_process_failed')));});}
function frameSize(aspect:number){
 const width=aspect<1?Math.max(2,Math.round(720*aspect/2)*2):1280,height=aspect<1?720:Math.max(2,Math.round(1280/aspect/2)*2);
 if(width>1920||height>1920)throw new Error('animatic_dimensions_not_supported');return {width,height};
}
/** One headless page with the MSR renderer bundle, models and rig profiles loaded; the same evaluator the animatic uses. */
async function withRendererPage<T>(width:number,height:number,assets:{revision_id:string;base64:string}[],rigProfiles:RuntimeRigProfile[],work:(page:import('puppeteer-core').Page,browser:import('puppeteer-core').Browser)=>Promise<T>):Promise<T>{
 const browser=await puppeteer.launch({executablePath:chromiumPath(),headless:true,args:chromiumLaunchArgs(),timeout:60_000});
 try{
  const page=await browser.newPage();await page.setViewport({width,height,deviceScaleFactor:1});await page.setRequestInterception(true);page.on('request',request=>void (request.url().startsWith('blob:')||request.url().startsWith('data:')?request.continue():request.abort()));await page.setContent('<!doctype html><html><body style="margin:0"></body></html>');
  const bundlePath=fileURLToPath(new URL('../dist/browser.js',import.meta.url));
  let browserCode:string;
  if(existsSync(bundlePath))browserCode=await readFile(bundlePath,'utf8');else{const bundle=await build({entryPoints:[fileURLToPath(new URL('./browser.ts',import.meta.url))],bundle:true,write:false,format:'iife',globalName:'MW2Renderer',platform:'browser'});browserCode=bundle.outputFiles[0]!.text;}
  await page.addScriptTag({content:browserCode});await page.evaluate((w,h)=>(globalThis as any).MW2Renderer.initialize(w,h),width,height);
  if(assets.length)await page.evaluate(input=>(globalThis as any).MW2Renderer.loadModels(input),assets);
  if(rigProfiles.length)await page.evaluate(input=>(globalThis as any).MW2Renderer.loadRigProfiles(input),rigProfiles);
  return await work(page,browser);
 }finally{await browser.close();}
}
/** A single clean frame of a scene from its own camera: what Astra looks at when it checks its staging. */
export async function renderStill(scene:SceneDraft,assets:{revision_id:string;base64:string}[]=[],rigProfiles:RuntimeRigProfile[]=[]){
 const {width,height}=frameSize(scene.camera.aspect);
 return withRendererPage(width,height,assets,rigProfiles,async(page,browser)=>{
  const encoded=await page.evaluate(state=>(globalThis as any).MW2Renderer.renderFrame(state,[],0) as string,scene);const bytes=Buffer.from(encoded,'base64');
  return {bytes,width,height,profile:{evaluator_version:'msr-motion-1.0.0',renderer:'three-0.180.0',browser:await browser.version(),graphics:'angle-swiftshader',color_space:'srgb',pixel_ratio:1}};
 });
}
export async function renderAnimatic(entries:RenderEntry[],progress:(completed:number,total:number)=>Promise<void>,assets:{revision_id:string;base64:string}[]=[],rigProfiles:RuntimeRigProfile[]=[]){
 const ticks=entries.reduce((n,e)=>n+e.duration_ticks,0),fps=24,frameCount=ticks/1000;
 if(!Number.isInteger(frameCount)||frameCount<1||frameCount>1440||entries.some(e=>e.duration_ticks%1000!==0))throw new Error('render_requires_frame_aligned_timeline_max_60_seconds');
 const aspect=entries[0]!.scene.camera.aspect;if(entries.some(e=>Math.abs(e.scene.camera.aspect-aspect)>0.0001))throw new Error('animatic_camera_aspects_must_match');
 const {width,height}=frameSize(aspect);
 const directory=await mkdtemp(join(tmpdir(),'mw2-render-'));const output=join(directory,'animatic.mp4');
 let encoder:ReturnType<typeof spawn>|null=null;
 try{
 return await withRendererPage(width,height,assets,rigProfiles,async(page,browser)=>{
  encoder=spawn(process.env.MW2_FFMPEG_PATH??'ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-framerate',String(fps),'-i','pipe:0','-an','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-movflags','+faststart','-frames:v',String(frameCount),output],{windowsHide:true,shell:false,stdio:['pipe','ignore','pipe']});
  const encoding=new Promise<void>((accept,reject)=>{encoder!.on('error',reject);encoder!.on('close',code=>code===0?accept():reject(new Error('animatic_encode_failed')));});
  // Handle failure while the producer is still rendering, without an unhandled rejection.
  void encoding.catch(()=>{});encoder.stderr?.resume();
  let entryIndex=0,entryStart=0;const sampledFrames:{frame:number;sha256:string}[]=[];
  for(let frame=0;frame<frameCount;frame++){
   const tick=frame*1000;while(tick>=entryStart+entries[entryIndex]!.duration_ticks){entryStart+=entries[entryIndex]!.duration_ticks;entryIndex++;}
   const entry=entries[entryIndex]!;const encoded=await page.evaluate((scene,tracks,localTick)=>(globalThis as any).MW2Renderer.renderFrame(scene,tracks,localTick) as string,entry.scene,entry.tracks,tick-entryStart);const bytes=Buffer.from(encoded,'base64');
   if(frame===0||frame===frameCount-1||frame%24===0)sampledFrames.push({frame,sha256:createHash('sha256').update(bytes).digest('hex')});
   if(!encoder.stdin!.write(bytes))await once(encoder.stdin!,'drain');
   if(frame%12===0||frame===frameCount-1)await progress(frame+1,frameCount);
  }
  encoder.stdin!.end();await encoding;
  const probe=JSON.parse(await run(process.env.MW2_FFPROBE_PATH??'ffprobe',['-v','error','-count_frames','-show_entries','stream=codec_name,width,height,nb_read_frames,r_frame_rate:format=duration','-of','json',output]));
  const stream=probe.streams?.[0];if(stream?.codec_name!=='h264'||stream.width!==width||stream.height!==height||Number(stream.nb_read_frames)!==frameCount||Math.abs(Number(probe.format?.duration)-ticks/24000)>0.001)throw new Error('animatic_media_validation_failed');
  const bytes=await readFile(output);const ffmpegVersion=(await run(process.env.MW2_FFMPEG_PATH??'ffmpeg',['-version'])).split('\n')[0];
  return {bytes,width,height,frame_count:frameCount,duration_ticks:ticks,fps,profile:{evaluator_version:'msr-motion-1.0.0',renderer:'three-0.180.0',browser:await browser.version(),encoder:ffmpegVersion,graphics:'angle-swiftshader',color_space:'srgb',pixel_ratio:1},sampled_frames:sampledFrames,probe};
 });
 }finally{
  const active=encoder as ReturnType<typeof spawn>|null;active?.stdin?.destroy();if(active&&active.exitCode===null)active.kill();
  const absolute=resolve(directory),base=resolve(tmpdir());if(absolute.startsWith(base+'\\')||absolute.startsWith(base+'/'))await rm(absolute,{recursive:true,force:true});
 }
}
