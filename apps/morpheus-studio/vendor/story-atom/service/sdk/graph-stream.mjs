import {createHmac,createHash,timingSafeEqual} from 'node:crypto';
import {ownedProject} from '../sa/projects.mjs';
import {writeBusy,writeSeqOf} from '../sa/pass.mjs';
const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex').slice(0,24);
const edgeKey = e => JSON.stringify([e.source,e.target,e.kind||'']);
const delta = (before,after,key) => {
  const old=new Map(before.map(x=>[key(x),JSON.stringify(x)])),next=new Map(after.map(x=>[key(x),x]));
  return {upsert:after.filter(x=>old.get(key(x))!==JSON.stringify(x)),remove:[...old.keys()].filter(k=>!next.has(k))};
};
export function graphPatch(before,after) {
  return {project:after.project,nodes:delta(before.nodes,after.nodes,x=>x.id),
    timepoints:delta(before.timepoints,after.timepoints,x=>x.id),edges:delta(before.edges,after.edges,edgeKey)};
}
export function streamTicket(secret,user,project,now=Date.now()) {
  const payload=Buffer.from(JSON.stringify({aud:'graph-view',user,project,exp:now+300000})).toString('base64url');
  return payload+'.'+createHmac('sha256',secret).update(payload).digest('base64url');
}
export function verifyStreamTicket(secret,token,now=Date.now()) {
  try {
    if(typeof token!=='string'||token.length>2048)return null;
    const [p,s,...extra]=token.split('.'),expected=createHmac('sha256',secret).update(p).digest(),given=Buffer.from(s||'','base64url');
    if(extra.length||given.length!==expected.length||!timingSafeEqual(given,expected))return null;
    const v=JSON.parse(Buffer.from(p,'base64url'));
    return v.aud==='graph-view'&&typeof v.user==='string'&&typeof v.project==='string'&&Number.isFinite(v.exp)&&v.exp>now&&v.exp<=now+300000?v:null;
  }catch{return null;}
}
// A graph whose pictures are still being made (or could not be read) is read again this often, not every 30 s, until they are in.
export const MEDIA_RETRY_MS=3000;
const mediaWaiting=graph=>graph?.project?.media&&graph.project.media.status!=='ready';

export function createGraphStream({store,secret,getGraph,interval=1000,now=Date.now}) {
  const hubs=new Map();let timer,running=false;
  // A save is several store transactions (and its records reach the base tables after them): a read while one is in
  // flight can hold some of its time points without their nodes. Such a project is not read or sent until it settles.
  const saving=project=>writeBusy(project)||store.busy?.(project)===true;
  const emit=(client,event,data)=>{
    if(client.res.destroyed||client.res.writableLength>1024*1024){client.res.destroy();return;}
    client.res.write('event: '+event+'\ndata: '+JSON.stringify(data)+'\n\n');
  };
  function schedule(){clearTimeout(timer);if(hubs.size)timer=setTimeout(tick,interval);timer?.unref?.();}
  async function update(h,revision) {
    if(h.loading)return h.loading;
    h.loading=(async()=>{
      try {
        await ownedProject(store,h.user,h.project);
        const seq=writeSeqOf(h.project);
        const graph=(await getGraph(h.user,h.project))._meta.graph,newHash=hash(graph);
        // the read overlapped a save (one in flight, or one that started while reading): send nothing from it; the next tick reads again
        if(saving(h.project)||writeSeqOf(h.project)!==seq)return false;
        if(newHash!==h.hash){
          const event=h.graph?'patch':'snapshot',data=h.graph?{base:h.hash,revision:newHash,...graphPatch(h.graph,graph)}:{revision:newHash,graph};
          h.graph=graph;h.hash=newHash;
          for(const c of h.clients)if(c.ready)emit(c,event,data);
        }
        h.revision=revision;h.refreshed=now();return true;
      } catch(e) {
        for(const c of [...h.clients])if(c.ready){emit(c,'unavailable',{retry:true});c.res.end();h.clients.delete(c);}
        return false;
      }
    })().finally(()=>{h.loading=null;});
    return h.loading;
  }
  async function tick(){
    if(running)return;running=true;
    try{
      const rows=await store.list('sa_graph_revisions',{project_id:[...new Set([...hubs.values()].map(h=>h.project))]});
      const revisions=new Map(rows.map(r=>[r.project_id,String(r.revision)]));
      const queue=[...hubs.values()];
      // Bounded snapshots, one revision read per replica, shared by all viewers.
      for(let i=0;i<queue.length;i+=4)await Promise.all(queue.slice(i,i+4).map(async h=>{
        for(const c of [...h.clients])if(c.exp<=now()){emit(c,'renew',{});c.res.end();h.clients.delete(c);}
        if(!h.clients.size)return;
        const revision=revisions.get(h.project)||'0';
        const every=mediaWaiting(h.graph)?MEDIA_RETRY_MS:30000;
        if(!saving(h.project)&&(h.revision!==revision||now()-h.refreshed>=every))await update(h,revision);
        if(now()-h.heartbeat>=10000){h.heartbeat=now();for(const c of h.clients)if(!c.res.writableEnded)c.res.write(': heartbeat\n\n');}
      }));
    }catch{for(const h of hubs.values())for(const c of [...h.clients]){emit(c,'unavailable',{retry:true});c.res.end();h.clients.delete(c);}}
    finally{running=false;schedule();}
  }
  async function handle(req,res) {
    const token=/^Bearer (.+)$/i.exec(req.headers.authorization||'')?.[1],who=verifyStreamTicket(secret,token,now());
    const fail=status=>{res.writeHead(status,{'content-type':'application/json','access-control-allow-origin':'*','cache-control':'no-store'});res.end(JSON.stringify({error:'stream_unavailable'}));};
    if(!who)return fail(401);
    try{await ownedProject(store,who.user,who.project);}catch{return fail(403);}
    let total=0,userTotal=0;for(const h of hubs.values()){total+=h.clients.size;if(h.user===who.user)userTotal+=h.clients.size;}
    const key=who.user+'|'+who.project;
    if(total>=1024||userTotal>=16||(!hubs.has(key)&&hubs.size>=256))return fail(429);
    let h=hubs.get(key);
    if(!h){h={user:who.user,project:who.project,clients:new Set(),refreshed:0,heartbeat:now()};hubs.set(key,h);}
    const client={res,exp:who.exp,ready:false};h.clients.add(client);
    res.on('close',()=>{h.clients.delete(client);if(!h.clients.size&&hubs.get(key)===h){hubs.delete(key);schedule();}});
    // A reconnect must not inherit a cached snapshot before canonical rows are read.
    // Keep the client out of the broadcast set until that read has completed.
    if(saving(h.project)||!await update(h,h.revision)||!h.graph){h.clients.delete(client);return fail(503);}
    res.writeHead(200,{'content-type':'text/event-stream','cache-control':'no-store, no-transform','access-control-allow-origin':'*','x-accel-buffering':'no','connection':'keep-alive'});
    res.flushHeaders?.();
    client.ready=true;
    emit(client,'snapshot',{revision:h.hash,graph:h.graph});
    schedule();
  }
  return {handle,tick,notify(){if(hubs.size&&!running){clearTimeout(timer);timer=setTimeout(tick,50);timer.unref?.();}},close(){clearTimeout(timer);for(const h of hubs.values())for(const c of h.clients)c.res.end();hubs.clear();clearTimeout(timer);}};
}
