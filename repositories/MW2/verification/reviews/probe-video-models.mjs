// Read-only provider probes for gate X01 (video): which exact model slugs exist for the configured accounts.
// No prediction or generation is created; nothing is charged. Prints statuses only, never keys.
import {readFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {fileURLToPath} from 'node:url';
const env=parseEnv(await readFile(fileURLToPath(new URL('../../.env',import.meta.url)),'utf8'));
const out={checked_at:new Date().toISOString(),replicate:[],xai:null};
if(env.REPLICATE_API_TOKEN){
 for(const slug of ['bytedance/seedance-2.5-lite','bytedance/seedance-2-5-lite','bytedance/seedance-2.5','bytedance/seedance-1-lite','bytedance/seedance-1-pro']){
  const r=await fetch(`https://api.replicate.com/v1/models/${slug}`,{headers:{Authorization:`Bearer ${env.REPLICATE_API_TOKEN}`}});
  const body=r.ok?await r.json():null;
  out.replicate.push({slug,status:r.status,latest_version:body?.latest_version?.id?.slice(0,12)??null,description:body?.description?.slice(0,120)??null});
 }
 const search=await fetch('https://api.replicate.com/v1/models?query=seedance',{method:'QUERY',headers:{Authorization:`Bearer ${env.REPLICATE_API_TOKEN}`,'Content-Type':'text/plain'},body:'seedance'}).catch(()=>null);
 if(search?.ok){const list=await search.json();out.replicate_search=(list.results??[]).map(m=>`${m.owner}/${m.name}`).slice(0,20);}else out.replicate_search={status:search?.status??'unavailable'};
}else out.replicate='REPLICATE_API_TOKEN not configured';
if(env.XAI_API_KEY){
 const r=await fetch('https://api.x.ai/v1/models',{headers:{Authorization:`Bearer ${env.XAI_API_KEY}`}});
 const body=r.ok?await r.json():null;const ids=(body?.data??[]).map(m=>m.id);
 out.xai={status:r.status,video_models:ids.filter(id=>/video|imagine/i.test(id)),has_grok_imagine_video_1_5:ids.includes('grok-imagine-video-1.5')};
}else out.xai='XAI_API_KEY not configured';
console.log(JSON.stringify(out,null,2));
