import {createApp} from '../src/app.js';
import {repository,hash,nonce} from '../src/repository.js';
import {fixture,users} from './helpers.js';
export const resource='https://plugin.test/mcp';
export function makeRepo(db){
 // Local Postgres adapter; only external Supabase identity/Storage are fixtures.
 const adapter={
  rpc:async(name,args)=>{
   const specs={mwcp_owner:['select public.mwcp_owner($1,$2,$3) result',[args.p_hash,args.p_scope,args.p_resource]],
    mwcp_gateway:['select public.mwcp_gateway($1,$2,$3::jsonb,$4) result',[args.p_hash,args.p_action,JSON.stringify(args.p),args.p_resource]],
    mwcp_oauth:['select public.mwcp_oauth($1,$2::jsonb) result',[args.action,JSON.stringify(args.p)]]};
   try{
    if(!specs[name])throw Error('Unexpected test RPC');
    const [sql,params]=specs[name];
    const data=await db.transaction(async tx=>{await tx.exec('set local role service_role');return (await tx.query(sql,params)).rows[0].result;});
    return {data,error:null};
   }catch(error){return {data:null,error};}
  },
  auth:{getUser:async token=>token==='fixture-supabase'?{data:{user:{id:users[0],email_confirmed_at:'2026-01-01T00:00:00Z'}},error:null}:{data:{user:null},error:Error('fixture identity denied')}},
  from:table=>{
   if(!['mwcp_projects','beta_terms_acceptances'].includes(table))throw Error('Unexpected test relation');
   const filters=[];const builder={select:()=>builder,eq:(key,value)=>{if(!['user_id','terms_version'].includes(key))throw Error('Unexpected filter');filters.push([key,value]);return builder;},
    limit:async limit=>{const where=filters.length?' where '+filters.map(([key],i)=>key+'=$'+(i+1)).join(' and '):'';
     return {data:(await db.query('select id from public.'+table+where+' limit '+Number(limit),filters.map(([,value])=>value))).rows,error:null};}};
   return builder;
  },
  storage:{from:()=>({createSignedUploadUrl:async()=>({error:Error('External Storage is not emulated')}),
   createSignedUrl:async()=>({error:Error('External Storage is not emulated')}),
   createSignedUrls:async()=>({error:Error('External Storage is not emulated')})})}
 };
 return repository(adapter);
}
export async function stack(envOverrides={}){
 const db=await fixture(),token=nonce();
 await db.query("update public.mwcp_tokens set hash=$1 where hash='token0'",[hash(token)]);
 const repo=makeRepo(db),env={PLUGIN_ORIGIN:'https://plugin.test',HOMEPAGE_ORIGIN:'https://home.test',NODE_ENV:'test',...envOverrides};
 const server=createApp({env,repo}).listen(0,'127.0.0.1');
 await new Promise(r=>server.on('listening',r));
 return {db,repo,token,server,env,url:'http://127.0.0.1:'+server.address().port,close:async()=>{await new Promise(r=>server.close(r));await db.close();}};
}
