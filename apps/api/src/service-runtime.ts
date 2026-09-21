import Fastify from 'fastify';
import type postgres from 'postgres';
import {randomUUID} from 'node:crypto';
import {existsSync} from 'node:fs';
import {readFile} from 'node:fs/promises';
import {mediaProcess} from './media-process.js';
import {registerReadinessRoutes,checkServiceReadiness,loadSchemaManifest} from './readiness.js';
import {serviceLogger,safeLoggerOptions} from './observability.js';

type Check={ready:boolean;code:string};
export async function probeWorkerDependencies(service:'worker'|'render-worker'):Promise<Record<string,Check>> {
 const checks:Record<string,Check>={storage_configuration:{ready:!!process.env.SUPABASE_URL&&!!(process.env.SUPABASE_SECRET_KEY??process.env.SUPABASE_SERVICE_ROLE_KEY),code:'supabase_storage_credentials_required'},comic_font:{ready:existsSync(new URL('../../../packages/spatial/assets/DejaVuSans.ttf',import.meta.url)),code:'bundled_comic_font_required'}};
 try{const encoders=await mediaProcess(process.env.FFMPEG_PATH??process.env.MW2_FFMPEG_PATH??'ffmpeg',['-hide_banner','-encoders'],10000);checks.ffmpeg_h264={ready:encoders.includes('libx264'),code:'ffmpeg_libx264_required'};checks.ffmpeg_aac={ready:/\baac\b/.test(encoders),code:'ffmpeg_aac_required'};}catch{checks.ffmpeg_h264={ready:false,code:'ffmpeg_unavailable'};}
 try{await mediaProcess(process.env.FFPROBE_PATH??process.env.MW2_FFPROBE_PATH??'ffprobe',['-version'],10000);checks.ffprobe={ready:true,code:'available'};}catch{checks.ffprobe={ready:false,code:'ffprobe_unavailable'};}
 if(service==='render-worker') {
  checks.renderer_bundle={ready:existsSync(new URL('../../render-worker/dist/browser.js',import.meta.url)),code:'renderer_build_required'};
  try{
   const {chromiumPath}=await import('../../render-worker/src/renderer.js');const {default:puppeteer}=await import('puppeteer-core');
   const browser=await puppeteer.launch({executablePath:chromiumPath(),headless:true,args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage'],timeout:25000});
   try{const page=await browser.newPage();const ready=await page.evaluate(()=>!!document.createElement('canvas').getContext('webgl2'));checks.chromium_webgl2={ready,code:ready?'sandboxed_browser_webgl2_available':'webgl2_unavailable'};}finally{await browser.close();}
  }catch{checks.chromium_webgl2={ready:false,code:'sandboxed_chromium_unavailable'};}
 }
 return checks;
}

/** Starts claims only after executable dependencies and the complete schema pass.
 * Its heartbeat describes this process's readiness, never provider task success. */
export async function startWorkerService(options:{kind:'worker'|'render-worker';db:postgres.Sql;capabilities:string[];workers:{start():void;stop():Promise<void>}[]}) {
 const {kind,db,workers}=options,id=randomUUID(),log=serviceLogger(kind);let draining=false,started=false,ticking=false;
 const dependencies=await probeWorkerDependencies(kind);
 const app=Fastify({logger:safeLoggerOptions,disableRequestLogging:true});app.get('/health',async()=>({service:kind,status:draining?'draining':'alive'}));
 registerReadinessRoutes(app,db,{service:kind,dependencies:async()=>dependencies,draining:()=>draining,requiredWorkers:[]});
 const tick=async()=>{
  if(ticking||draining)return;ticking=true;
  try{
   const readiness=await checkServiceReadiness(db,{service:kind,dependencies:async()=>dependencies,requiredWorkers:[]});
   if(readiness.ready&&!started){for(const worker of workers)worker.start();started=true;log({event:'worker_claims_started',worker_id:id,count:workers.length});}
   const build=await loadSchemaManifest();
   const resourceClass=kind==='render-worker'?'gpu_render':(process.env.MW2_WORKER_RESOURCE_CLASS??'cpu_small');
   await db`insert into mw2_private.service_heartbeats(service_id,service_kind,status,capabilities,dependency_checks,schema_hash,release,resource_class) values(${id},${kind},${readiness.ready?'ready':'degraded'},${options.capabilities},${db.json(dependencies)},${build.hash},${process.env.MW2_RELEASE??'development'},${resourceClass}) on conflict(service_id) do update set status=excluded.status,dependency_checks=excluded.dependency_checks,seen_at=now(),resource_class=excluded.resource_class`;
  }catch{log({event:'service_readiness_failed',worker_id:id});}finally{ticking=false;}
 };
 await tick();const timer=setInterval(()=>void tick(),10000);
 let closing:Promise<void>|undefined;
 const shutdown=()=>closing??=(async()=>{
  draining=true;clearInterval(timer);log({event:'service_draining',worker_id:id});
  try{await db`update mw2_private.service_heartbeats set status='draining',seen_at=now() where service_id=${id}`;}catch{/* Readiness remains locally draining if DB connectivity is lost. */}
  await Promise.all(workers.map(worker=>worker.stop()));await app.close();
  try{await db`delete from mw2_private.service_heartbeats where service_id=${id}`;}finally{await db.end();}
 })();
 for(const signal of ['SIGINT','SIGTERM'] as const)process.once(signal,()=>{void shutdown().catch(()=>{log({event:'shutdown_failed'});process.exitCode=1;});});
 const port=Number((kind==='worker'?process.env.MW2_WORKER_PORT:process.env.MW2_RENDER_WORKER_PORT)??(kind==='worker'?3002:3003));if(!Number.isInteger(port)||port<1||port>65535)throw new Error('WORKER_PORT_invalid');
 await app.listen({port,host:'0.0.0.0'});log({event:'service_listening',worker_id:id});
 return {shutdown};
}
