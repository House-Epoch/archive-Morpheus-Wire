import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
import {z} from 'zod';
import {emptyScene} from '@morpheus-wire/spatial';
import {createMutationService,DomainError} from './core.js';
import {registerSpatialRoutes} from './spatial.js';
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{
 const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{
  if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};
  const params:any[]=[];let query=parts[0]??'';
  values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value){query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';}else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);
 };sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;
}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()}),user=randomUUID();
let accountId:string,projectId:string,productionId:string;
async function one(query:string,params:unknown[]=[]){return (await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{
 await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of (await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));
 await embedded.query('insert into auth.users values($1)',[user]);
 accountId=(await one("insert into accounts(user_id,display_name) values($1,'Motion unit') returning id",[user])).id;
 projectId=(await one("insert into projects(account_id,name) values($1,'Motion story') returning id",[accountId])).id;
 productionId=(await one("insert into productions(account_id,project_id,name,output_mode) values($1,$2,'Motion production','video') returning id",[accountId,projectId])).id;
 app.setErrorHandler((error,_req,reply)=>reply.code(error instanceof DomainError?error.status:error instanceof z.ZodError?422:500).send({error:error instanceof DomainError?error.code:error instanceof z.ZodError?'validation_failed':'unexpected_test_error'}));
 app.register(async secured=>registerSpatialRoutes(secured,{db,actor:()=>user,account:async()=>({id:accountId,display_name:'Unit',status:'active'}),mutate:createMutationService(db)}),{prefix:'/api'});
 await app.ready();
},40000);
afterAll(async()=>{await app.close();await embedded.close();});
describe('spatial motion routes are called',()=>{
 it('saves a scene then look-at and socket-attach persist through catalogued operations',async()=>{
  const holder=randomUUID(),prop=randomUUID();
  const scene={...emptyScene(),nodes:[
   {id:holder,name:'Holder',entity_id:null,entity_revision_id:null,parent_id:null,geometry:{kind:'box',width:1,height:2,depth:1},transform:{position:[0,1,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#c9a267',visible:true,semantic_role:'prop'},
   {id:prop,name:'Lantern',entity_id:null,entity_revision_id:null,parent_id:null,geometry:{kind:'box',width:0.2,height:0.3,depth:0.2},transform:{position:[2,0.15,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#d4a017',visible:true,semantic_role:'prop'},
  ]};
  const saved=await app.inject({method:'PUT',url:`/api/productions/${productionId}/scene`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:null,scene}});
  expect(saved.statusCode,saved.body).toBe(200);
  const revision=saved.json().scene.revision_id;
  const look=await app.inject({method:'POST',url:`/api/productions/${productionId}/scene/look-at`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:revision,instance_id:holder,target_id:prop}});
  expect(look.statusCode,look.body).toBe(200);
  const next=look.json().scene.revision_id;
  const attach=await app.inject({method:'POST',url:`/api/productions/${productionId}/scene/sockets/attach`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:next,child_id:prop,parent_id:holder,parent_socket:'right_hand',child_socket:'grip'}});
  expect(attach.statusCode,attach.body).toBe(200);
  const lantern=attach.json().scene.state.nodes.find((n:any)=>n.id===prop);
  expect(lantern.parent_id).toBe(holder);
  let revisionId=attach.json().scene.revision_id;
  const lifted={...attach.json().scene.state,nodes:attach.json().scene.state.nodes.map((n:any)=>n.id===holder?{...n,transform:{...n.transform,position:[0,2,0]}}:n)};
  const savedLift=await app.inject({method:'PUT',url:`/api/productions/${productionId}/scene`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:revisionId,scene:lifted}});
  expect(savedLift.statusCode,savedLift.body).toBe(200);
  revisionId=savedLift.json().scene.revision_id;
  const pose=await app.inject({method:'POST',url:`/api/productions/${productionId}/scene/pose`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:revisionId,intents:[{instance_id:holder,intent:'stand',target_id:null,socket_key:null}]}});
  expect(pose.statusCode,pose.body).toBe(200);
  revisionId=pose.json().scene.revision_id;
  const ground=await app.inject({method:'POST',url:`/api/productions/${productionId}/scene/constraints`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:revisionId,constraints:[{kind:'grounding',instance_id:holder,floor_y:0}]}});
  expect(ground.statusCode,ground.body).toBe(200);
  revisionId=ground.json().scene.revision_id;
  const connective=await app.inject({method:'POST',url:`/api/productions/${productionId}/scene/connective`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:revisionId,space:{from_location_id:holder,to_location_id:prop,kind:'path',length_m:4,width_m:1.2,segments:2}}});
  expect(connective.statusCode,connective.body).toBe(200);
  revisionId=connective.json().scene.revision_id;
  const meshy=await app.inject({method:'POST',url:`/api/productions/${productionId}/scene/meshy-motion`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:revisionId,instance_id:holder,prompt:'local unpaid observe'}});
  expect(meshy.statusCode,meshy.body).toBe(200);
  expect(meshy.json().paid_dispatch).toBe(false);
  const placeholder=randomUUID();
  const withPlaceholder={...meshy.json().scene.state,nodes:[...meshy.json().scene.state.nodes,{id:placeholder,name:'Block',entity_id:null,entity_revision_id:null,parent_id:null,geometry:{kind:'box',width:0.4,height:0.4,depth:0.4},transform:{position:[1,0.2,1],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#888888',visible:true,semantic_role:'prop'}]};
  const savedBlock=await app.inject({method:'PUT',url:`/api/productions/${productionId}/scene`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:meshy.json().scene.revision_id,scene:withPlaceholder}});
  expect(savedBlock.statusCode,savedBlock.body).toBe(200);
  const promote=await app.inject({method:'POST',url:`/api/productions/${productionId}/scene/placeholders/promote`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:savedBlock.json().scene.revision_id,placeholder_id:placeholder,representation_id:randomUUID()}});
  expect(promote.statusCode).toBe(409);
  expect(promote.json().error).toBe('model_representation_revision_unavailable');
  expect((await one("select count(*)::int as n from operations where operation_type in ('scene.look_at.solve','scene.socket.attach','scene.pose.resolve','scene.constraint.solve','scene.connective.extend','motion.meshy.observe')")).n).toBe(6);
 });
});
