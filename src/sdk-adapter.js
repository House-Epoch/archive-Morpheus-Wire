// Compatibility shell only: the existing OAuth/provider entrypoints stay at their
// established URLs. ALL MCP operations go to the single canonical Story Atom core.
import {createHash,randomUUID} from 'node:crypto';
const send=(res,status,body,headers={})=>{
  res.writeHead(status,{'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff',
    'access-control-allow-origin':'*','access-control-allow-headers':'Authorization,Content-Type,Mcp-Protocol-Version,Mcp-Session-Id',
    'access-control-allow-methods':'GET,POST,DELETE,OPTIONS',...headers});
  res.end(body===undefined?'':JSON.stringify(body));
};
const bodyOf=req=>new Promise((resolve,reject)=>{
  let size=0,parts=[],failed=false;
  req.on('data',d=>{size+=d.length;if(size>36*1024*1024){failed=true;parts=[];}else if(!failed)parts.push(d);});
  req.on('end',()=>{if(failed)return reject(Object.assign(Error('too_large'),{status:413}));try{resolve(JSON.parse(Buffer.concat(parts).toString('utf8')||'{}'));}catch{reject(Object.assign(Error('invalid_json'),{status:400}));}});
  req.on('error',()=>reject(Object.assign(Error('invalid_request'),{status:400})));
});
// How long the adapter waits on Story Atom. Planning and approval calls do real work downstream (morpheus_generate_all plans a whole
// production; Story Atom waits up to 300 s on Morpheus Wire for it), so they get longer than that; studio calls 120 s; the rest 30 s.
export const LONG_TOOLS=Object.freeze(new Set(['morpheus_generate_all','morpheus_plan_boards','morpheus_compose_board_sheets','morpheus_compose_director_board',
  'morpheus_compose_style_sheet','morpheus_prepare_style_transfer','morpheus_generate_style_reference','morpheus_request_wave_approval',
  'morpheus_prepare_wave_item','morpheus_prepare_provider_job','morpheus_explore_image','morpheus_custom_world','morpheus_custom_scene','story_atom_approval','story_atom_press']));
export const upstreamTimeoutMs=messages=>{
  const names=messages.filter(x=>x?.method==='tools/call').map(x=>String(x.params?.name||''));
  if(names.some(n=>LONG_TOOLS.has(n)))return 330000;
  if(messages.some(x=>x?.method==='tools/call'&&(String(x.params?.name||'').startsWith('studio_')||(x.params?.name==='get_skill'&&x.params?.arguments?.skill==='studio:connection-check'))))return 120000;
  return 30000;
};
export function createAdapter({legacy,env=process.env,fetchImpl=fetch,log=r=>console.log(JSON.stringify(r))}){
  const origin=(env.PUBLIC_ORIGIN||'https://morpheus-cloud-sdk-production.up.railway.app').replace(/\/+$/,'');
  const upstream=env.SA_INTERNAL_URL?.replace(/\/+$/,'');
  const configured=Boolean(upstream&&env.SERVICE_TOKEN);
  const challenge={'www-authenticate':'Bearer resource_metadata="'+origin+'/.well-known/oauth-protected-resource"'};
  const budgets=new Map();
  return async(req,res)=>{
    const path=new URL(req.url,'http://sdk').pathname;
    if(path!=='/mcp' && !['/readyz','/health','/healthz','/'].includes(path)){
      // Legacy graph, execution approval and portal handlers are no longer reachable.
      if(/^\/(?:oauth(?:\/|$)|authorize$|token$|register$|revoke$|\.well-known\/|providers\/|brand\/)/.test(path))return legacy(req,res);
      return send(res,410,{error:'retired_endpoint',mcp:'/mcp'});
    }
    if(req.method==='OPTIONS')return send(res,204);
    const id=randomUUID(),start=Date.now();
    res.on('finish',()=>log({event:'sdk_adapter',request_id:id,path,status:res.statusCode,ms:Date.now()-start}));
    try{
      if(path!=='/mcp'){
        if(!configured)return send(res,503,{status:'unavailable',code:'STORY_ATOM_NOT_CONFIGURED'});
        const r=await fetchImpl(upstream+'/internal/health',{headers:{authorization:'Bearer '+env.SERVICE_TOKEN},signal:AbortSignal.timeout(5000),redirect:'error'});
        const data=await r.json();
        return send(res,r.ok&&data.status==='ok'?200:503,{status:r.ok&&data.status==='ok'?'ready':'unavailable',service:'storyatom-sdk-adapter',git_sha:env.RAILWAY_GIT_COMMIT_SHA||null,contract_version:'1.0.0'});
      }
      if(!configured)return send(res,503,{error:'story_atom_not_configured'});
      if(!/^Bearer [A-Za-z0-9_\-.~+/]{16,512}=*$/.test(req.headers.authorization||''))return send(res,401,{error:'authorization_required'},challenge);
      if(req.method==='GET')return send(res,405,{error:'POST only'});
      if(req.method==='DELETE')return send(res,200,{});
      if(req.method!=='POST')return send(res,405,{error:'POST only'});
      const now=Date.now(),key=createHash('sha256').update(req.headers.authorization).digest('hex');
      for(const [k,v]of budgets)if(v.until<now)budgets.delete(k);
      const v=budgets.get(key)||{n:0,until:now+60000};v.n++;budgets.set(key,v);
      if(v.n>120||budgets.size>10000)return send(res,429,{error:'rate_limited'},{'retry-after':'60'});
      const m=await bodyOf(req);
      if(m?.method==='server/discover')return send(res,400,{jsonrpc:'2.0',id:m.id??null,error:{code:-32022,message:'Unsupported protocol version',data:{supported:['2025-06-18']}}});
      const messages=Array.isArray(m)?m:[m];
      const r=await fetchImpl(upstream+'/internal/sdk/mcp',{method:'POST',redirect:'error',signal:AbortSignal.timeout(upstreamTimeoutMs(messages)),
        headers:{'content-type':'application/json',authorization:'Bearer '+env.SERVICE_TOKEN,'x-storyatom-authorization':req.headers.authorization,'x-request-id':id},
        body:JSON.stringify(m)});
      const raw=await r.text(),data=raw?JSON.parse(raw):undefined;
      return send(res,r.status===403?503:r.status,data,{'x-request-id':id,...(r.status===401?challenge:{})});
    }catch(e){
      if(['TimeoutError','AbortError'].includes(e?.name))return send(res,504,{error:'upstream_timeout',message:'Story Atom did not answer in time and may still be working. Read the saved outcome (the wave, job or approval) before retrying.',request_id:id});
      return send(res,e.status||503,{error:e.status?e.message:'upstream_unavailable',request_id:id});
    }
  };
}
