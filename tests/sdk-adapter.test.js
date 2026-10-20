import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {createAdapter} from '../src/sdk-adapter.js';
async function fixture(fn,{configured=true}={}){
  const calls=[],legacy=[];
  const env=configured?{SA_INTERNAL_URL:'http://story.internal',SERVICE_TOKEN:'private_service_secret',PUBLIC_ORIGIN:'https://sdk.example'}:{};
  const server=createServer(createAdapter({env,log:()=>{},legacy:(req,res)=>{legacy.push(req.url);res.end('legacy');},
    fetchImpl:async(url,init)=>{calls.push({url,init});return fn?fn(url,init):Response.json({jsonrpc:'2.0',id:1,result:{ok:true}});}}));
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  return {url:'http://127.0.0.1:'+server.address().port,calls,legacy,close:()=>new Promise(resolve=>{server.close(resolve);server.closeAllConnections();})};
}
test('MCP goes only to canonical core with separate service and user credentials',async()=>{
  const x=await fixture();try{
    const auth='Bearer '+'a'.repeat(43),m={id:1,method:'tools/call',params:{name:'get_project_state',arguments:{project_id:'project_any'}}};
    const r=await fetch(x.url+'/mcp',{method:'POST',headers:{authorization:auth,'content-type':'application/json','x-user-id':'forged'},body:JSON.stringify(m)});
    assert.equal(r.status,200);assert.equal(x.legacy.length,0);assert.equal(x.calls.length,1);
    assert.equal(x.calls[0].url,'http://story.internal/internal/sdk/mcp');
    assert.equal(x.calls[0].init.headers.authorization,'Bearer private_service_secret');
    assert.equal(x.calls[0].init.headers['x-storyatom-authorization'],auth);
    assert.equal(x.calls[0].init.headers['x-user-id'],undefined);
    assert.deepEqual(JSON.parse(x.calls[0].init.body),m);
  }finally{await x.close();}
});
test('existing OAuth routes survive; retired portal/approval routes never execute',async()=>{
  const x=await fixture();try{
    assert.equal(await (await fetch(x.url+'/oauth/token',{method:'POST',body:'grant_type=refresh_token'})).text(),'legacy');
    for(const path of ['/portal/workspace/anything','/operations/approve','/connection-catalog'])assert.equal((await fetch(x.url+path)).status,410);
    assert.deepEqual(x.legacy,['/oauth/token']);
  }finally{await x.close();}
});
test('unconfigured adapter fails closed without falling back to retired graph engine',async()=>{
  const x=await fixture(null,{configured:false});try{
    assert.equal((await fetch(x.url+'/mcp',{method:'POST'})).status,503);
    assert.equal(x.legacy.length,0);assert.equal(x.calls.length,0);
  }finally{await x.close();}
});
test('401 supplies the existing OAuth resource metadata and no private upstream credential',async()=>{
  const x=await fixture(()=>Response.json({error:'authorization_required'},{status:401}));try{
    const r=await fetch(x.url+'/mcp',{method:'POST',headers:{authorization:'Bearer '+'b'.repeat(43)},body:'{"id":1,"method":"tools/list"}'});
    assert.equal(r.status,401);assert.match(r.headers.get('www-authenticate'),/https:\/\/sdk.example\/.well-known\/oauth-protected-resource/);
    assert.ok(!(await r.text()).includes('private_service_secret'));
  }finally{await x.close();}
});
