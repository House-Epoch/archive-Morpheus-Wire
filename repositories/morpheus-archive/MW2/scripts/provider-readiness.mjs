import { writeFile } from 'node:fs/promises';
const definitions=[
 {name:'openai',key:'OPENAI_API_KEY',url:'https://api.openai.com/v1/models'},
 {name:'xai',key:'XAI_API_KEY',url:'https://api.x.ai/v1/models'},
 {name:'replicate',key:'REPLICATE_API_TOKEN',url:'https://api.replicate.com/v1/account'},
];
const results=await Promise.all(definitions.map(async provider=>{
 if(!process.env[provider.key])return {provider:provider.name,configured:false};
 try{
  const response=await fetch(provider.url,{headers:{Authorization:`Bearer ${process.env[provider.key]}`},signal:AbortSignal.timeout(20000)});
  const body=await response.json();
  const models=provider.name==='openai'||provider.name==='xai'?(body.data??[]).map(m=>m.id).filter(id=>/gpt-image-2$|gpt-5\.4$|grok-imagine-video-1\.5$/.test(id)):undefined;
  return {provider:provider.name,configured:true,http_status:response.status,authentication_verified:response.ok,...(models?{requested_or_candidate_models:models}:{})};
 }catch{return {provider:provider.name,configured:true,authentication_verified:false,error:'read_only_probe_failed'};}
}));
results.push({provider:'meshy',configured:!!process.env.MESHY_API_KEY,authentication_verified:false,reason:'No paid task submitted; authentication probe pending documented read-only endpoint'});
await writeFile('C:/Users/Nikoles/Dropbox/01-Central-Docs/MW2/logs/20260919_provider-readiness.json',JSON.stringify({checked_at:new Date().toISOString(),paid_calls:0,results},null,2));
console.log(JSON.stringify(results));
