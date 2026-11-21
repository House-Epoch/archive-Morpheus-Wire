import {readFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
const env=parseEnv(await readFile(new URL('../../.env',import.meta.url),'utf8'));
const sid='a47503a1-2efd-48d7-84e1-2a55d5d9c45b';
const base=`http://localhost:8000/browser/sessions/${sid}`;
async function frame(){
  const r=await fetch(base+'/frame?mode=auto',{headers:{Accept:'application/json'}});
  return r.json();
}
async function step(body){
  const r=await fetch(base+'/step',{method:'POST',headers:{'Content-Type':'application/json','X-Trace-Id':'motion-ui-20260920'},body:JSON.stringify(body)});
  return {status:r.status,body:await r.json()};
}
const f1=await frame();
const s1=await step({frame_seq:f1.frame_seq,actions:[{action:'fill',ref:1,text:env.MW2_TEST_EMAIL},{action:'click',ref:2}],wait_for:[{type:'text_contains',value:'Password'}],return_frame:'full'});
const f2=s1.body.frame??await frame();
const passRef=(f2.text.match(/\[(\d+)\] .*[Pp]assword/)||[])[1];
const signRef=(f2.text.match(/\[(\d+)\] button "Sign in"/)||[])[1];
if(!passRef||!signRef){
  console.log(JSON.stringify({ok:false,stage:'password_form',status:s1.status,text:(f2.text||s1.body.frame?.text||'').slice(0,800)}));
  process.exit(1);
}
const s2=await step({frame_seq:f2.frame_seq,actions:[{action:'fill',ref:Number(passRef),text:env.MW2_TEST_PASSWORD},{action:'click',ref:Number(signRef)}],wait_for:[{type:'text_contains',value:'Stories'}],return_frame:'diff'});
const text=(s2.body.frame?.text||'');
console.log(JSON.stringify({ok:/Stories|3D Viewer|SCENE CONTENT|Motion/.test(text),status:s2.status,has_stories:/Stories/.test(text),has_spatial:/SCENE CONTENT|3D Viewer|Motion/.test(text),snippet:text.slice(0,500)}));
