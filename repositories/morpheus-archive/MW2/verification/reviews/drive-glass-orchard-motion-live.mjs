// Live motion-route driver against Glass Orchard staging. Signs in as the authorized
// verification admin from ignored .env; prints no secrets. Captures clean frames via
// the real Chromium renderer. Does not dispatch paid Meshy.
import {mkdir,writeFile,readFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {randomUUID} from 'node:crypto';
import {createClient} from '@supabase/supabase-js';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {chromiumPath,renderStill} from '../../apps/render-worker/src/renderer.ts';

const root=fileURLToPath(new URL('../../',import.meta.url));
const env=parseEnv(await readFile(root+'.env','utf8'));
if(env.SUPABASE_URL!=='https://vbngnuvzcqpvzizrmvdj.supabase.co'||!env.MW2_TEST_EMAIL||!env.MW2_TEST_PASSWORD)throw new Error('Authorized verification login missing');
const supabase=createClient(env.SUPABASE_URL,env.SUPABASE_PUBLISHABLE_KEY,{auth:{persistSession:false,autoRefreshToken:false}});
const signin=await supabase.auth.signInWithPassword({email:env.MW2_TEST_EMAIL,password:env.MW2_TEST_PASSWORD});
if(signin.error)throw new Error('Sign-in failed: '+signin.error.status);
const token=signin.data.session.access_token;
const base='http://127.0.0.1:3000/api';
const productionId='38cc2c18-414d-4ee2-bc61-76a23938b3af';
const projectId='1825fd31-7926-4dcf-8ef4-059debc292ef';
const stamp=new Date().toISOString().replace(/[:.]/g,'-');
const outDir=join(root,'verification','creative-proof','files',`motion-live-${stamp}`);
await mkdir(outDir,{recursive:true});
const evidence={stamp,production_id:productionId,project_id:projectId,account:{roles:[],permissions:{}},chromium:null,routes:[],frames:[],operations:[]};

async function api(path,method='GET',body){
  const r=await fetch(base+path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json','Idempotency-Key':randomUUID()},...(body!==undefined?{body:JSON.stringify(body)}:{})});
  const text=await r.text();
  let j={};try{j=JSON.parse(text);}catch{j={raw:text.slice(0,400)};}
  return {ok:r.ok,status:r.status,body:j};
}

function nodeSummary(nodes){
  return (nodes??[]).map(n=>({id:n.id,name:n.name,kind:n.geometry?.kind,role:n.semantic_role,parent_id:n.parent_id,y:n.transform?.position?.[1],sockets:(n.attachment_sockets??[]).map(s=>s.key)}));
}

async function loadAssets(scene){
  const assets=[];
  for(const n of scene.nodes??[]){
    if(n.geometry?.kind!=='model')continue;
    if(assets.some(a=>a.revision_id===n.geometry.artifact_revision_id))continue;
    const access=await api(`/productions/${productionId}/model-artifacts/${n.geometry.artifact_id}?revision_id=${encodeURIComponent(n.geometry.artifact_revision_id)}`);
    if(!access.ok)throw new Error('model artifact '+access.status+' '+JSON.stringify(access.body));
    const bin=Buffer.from(await (await fetch(access.body.url)).arrayBuffer());
    assets.push({revision_id:n.geometry.artifact_revision_id,base64:bin.toString('base64')});
  }
  return assets;
}
let cachedAssets=null;
async function frame(label,scene){
  cachedAssets??=await loadAssets(scene);
  const rendered=await renderStill(scene,cachedAssets);
  const path=join(outDir,`${label}.png`);
  await writeFile(path,rendered.bytes);
  evidence.frames.push({label,path,bytes:rendered.bytes.length,width:rendered.width,height:rendered.height});
  return path;
}

const account=await api('/account/settings');
if(!account.ok)throw new Error('account '+account.status+' '+JSON.stringify(account.body));
evidence.account={roles:account.body.roles,permissions:account.body.permissions,display_name:account.body.settings?.display_name,mail_transport:account.body.mail_transport};
if(!account.body.permissions?.admin)throw new Error('verification account is not admin roles='+JSON.stringify(account.body.roles)+' permissions='+JSON.stringify(account.body.permissions));

try{evidence.chromium={path_configured:true,resolved:chromiumPath()};}catch(e){evidence.chromium={path_configured:false,error:String(e.message??e)};}

const staging=await api(`/productions/${productionId}/staging`);
if(!staging.ok)throw new Error('staging '+staging.status+' '+JSON.stringify(staging.body));
let scene=staging.body.scene?.state;
let revision=staging.body.scene?.revision_id??null;
if(!scene?.nodes?.length)throw new Error('Glass Orchard staging has no scene nodes');
const catalog=await api(`/productions/${productionId}/model-catalog`);
const representations=(catalog.body.representations??[]).filter(r=>r.readiness?.static_inspection&&r.readiness?.mesh_valid);

const holder=scene.nodes.find(n=>n.semantic_role==='cast_representation'||n.semantic_role==='cast_blockout')??scene.nodes[0];
let prop=scene.nodes.find(n=>n.id!==holder.id&&n.geometry?.kind!=='room'&&n.semantic_role!=='structure');
if(!prop){
  const id=randomUUID();
  scene={...scene,nodes:[...scene.nodes,{id,name:'Verification lantern prop',entity_id:null,entity_revision_id:null,parent_id:null,geometry:{kind:'box',width:0.18,height:0.28,depth:0.18},transform:{position:[0.6,0.14,0.2],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#d4a017',visible:true,semantic_role:'prop'}]};
  const saved=await api(`/productions/${productionId}/scene`,'PUT',{expected_revision_id:revision,scene});
  evidence.routes.push({route:'PUT /scene',status:saved.status,ok:saved.ok,note:'added verification lantern prop'});
  if(!saved.ok)throw new Error('save scene failed '+JSON.stringify(saved.body));
  scene=saved.body.scene.state;revision=saved.body.scene.revision_id;prop=scene.nodes.find(n=>n.id===id);
}

const placeholderId=randomUUID();
{
  const withBlock={...scene,nodes:[...scene.nodes,{id:placeholderId,name:'Verification placeholder',entity_id:null,entity_revision_id:null,parent_id:null,geometry:{kind:'box',width:0.5,height:1.6,depth:0.4},transform:{position:[-1.2,0.8,0.4],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#7a8494',visible:true,semantic_role:'prop'}]};
  const saved=await api(`/productions/${productionId}/scene`,'PUT',{expected_revision_id:revision,scene:withBlock});
  evidence.routes.push({route:'PUT /scene',status:saved.status,ok:saved.ok,note:'added verification placeholder'});
  if(!saved.ok)throw new Error('placeholder save failed '+JSON.stringify(saved.body));
  scene=saved.body.scene.state;revision=saved.body.scene.revision_id;
}

const lifted={...scene,nodes:scene.nodes.map(n=>n.id===holder.id?{...n,transform:{...n.transform,position:[n.transform.position[0],2.4,n.transform.position[2]]}}:n)};
{
  const saved=await api(`/productions/${productionId}/scene`,'PUT',{expected_revision_id:revision,scene:lifted});
  if(!saved.ok)throw new Error('lift save failed '+JSON.stringify(saved.body));
  scene=saved.body.scene.state;revision=saved.body.scene.revision_id;
}
if(evidence.chromium.path_configured)await frame('01-before-pose-grounding',scene);

async function post(path,body,label){
  const result=await api(`/productions/${productionId}${path}`,'POST',{expected_revision_id:revision,...body});
  evidence.routes.push({route:`POST ${path}`,status:result.status,ok:result.ok,label,error:result.body.error,paid_dispatch:result.body.paid_dispatch,meshy:result.body.meshy,nodes:nodeSummary(result.body.scene?.state?.nodes)});
  if(result.ok){scene=result.body.scene.state;revision=result.body.scene.revision_id;}
  return result;
}

const pose=await post('/scene/pose',{intents:[{instance_id:holder.id,intent:'stand',target_id:null,socket_key:null}]},'live pose');
if(!pose.ok)throw new Error('pose failed');
if(evidence.chromium.path_configured)await frame('02-after-pose',scene);

const ground=await post('/scene/constraints',{constraints:[{kind:'grounding',instance_id:holder.id,floor_y:0}]},'grounding constraint');
if(!ground.ok)throw new Error('grounding failed');
if(evidence.chromium.path_configured)await frame('03-after-grounding',scene);

const look=await post('/scene/look-at',{instance_id:holder.id,target_id:prop.id},'look-at');
if(!look.ok)throw new Error('look-at failed');

const attach=await post('/scene/sockets/attach',{child_id:prop.id,parent_id:holder.id,parent_socket:'right_hand',child_socket:'grip'},'socket attach');
if(!attach.ok)throw new Error('socket attach failed');
if(evidence.chromium.path_configured)await frame('04-after-socket-attach',scene);

const connective=await post('/scene/connective',{space:{from_location_id:holder.id,to_location_id:prop.id,kind:'path',length_m:4,width_m:1.2,segments:2}},'connective space');
if(!connective.ok)throw new Error('connective failed');

const meshy=await post('/scene/meshy-motion',{instance_id:holder.id,prompt:'local unpaid observe'},'unpaid meshy observe');
if(!meshy.ok)throw new Error('meshy observe failed');
if(meshy.body.paid_dispatch!==false)throw new Error('paid Meshy must not dispatch');

let promote;
if(representations[0]){
  promote=await post('/scene/placeholders/promote',{placeholder_id:placeholderId,representation_id:representations[0].id},'placeholder promotion');
  if(!promote.ok)throw new Error('promote failed '+JSON.stringify(promote.body));
  if(evidence.chromium.path_configured)await frame('05-after-placeholder-promote',scene);
}else{
  promote=await post('/scene/placeholders/promote',{placeholder_id:placeholderId,representation_id:randomUUID()},'placeholder promotion without catalog');
  evidence.routes.at(-1).note='no validated representation on this production; route was hit and refused honestly';
}

const ops=await api(`/projects/${projectId}/operations`);
if(ops.ok){
  evidence.operations=(ops.body.operations??[]).filter(o=>['scene.pose.resolve','scene.constraint.solve','scene.look_at.solve','scene.socket.attach','scene.connective.extend','motion.meshy.observe','scene.placeholder.promote'].includes(o.operation_type)).slice(0,20).map(o=>({id:o.id,type:o.operation_type,status:o.status,updated_at:o.updated_at}));
}

const jsonPath=join(outDir,'evidence.json');
await writeFile(jsonPath,JSON.stringify(evidence,null,2));
console.log(JSON.stringify({ok:evidence.routes.filter(r=>r.route.startsWith('POST')).every(r=>r.ok||r.error==='model_representation_revision_unavailable'),outDir,chromium:evidence.chromium,account_roles:evidence.account.roles,routes:evidence.routes.map(r=>({route:r.route,status:r.status,ok:r.ok,label:r.label,error:r.error})),frames:evidence.frames.map(f=>({label:f.label,path:f.path,bytes:f.bytes})),mail_transport:evidence.account.mail_transport},null,2));
