const sid='a47503a1-2efd-48d7-84e1-2a55d5d9c45b';
const base=`http://localhost:8000/browser/sessions/${sid}`;
async function j(path,method='GET',body){
  const r=await fetch(base+path,{method,headers:{'Content-Type':'application/json','Accept':'application/json'},...(body?{body:JSON.stringify(body)}:{})});
  return r.json();
}
await j('/navigate','POST',{url:'http://host.docker.internal:3000/?built=grounding#/stories/1825fd31-7926-4dcf-8ef4-059debc292ef/spatial'});
await new Promise(r=>setTimeout(r,4000));
const f1=await j('/frame?mode=auto');
const names=[...f1.text.matchAll(/\[(\d+)\] button "([^"]+)"/g)].map(([,ref,name])=>({ref:Number(ref),name}));
const instance=names.find(b=>b.name.includes('tin box (placeholder)'))||names.find(b=>/box/i.test(b.name)&&!['Box','Save scene'].includes(b.name));
if(!instance){console.log(JSON.stringify({stage:'no_instance',sample:names.slice(0,20)}));process.exit(1);}
const after=await j('/step','POST',{frame_seq:f1.frame_seq,actions:[{action:'click',ref:instance.ref}],wait_for:[{type:'text_contains',value:'INSTANCE'}],return_frame:'full'});
const text=after.frame?.text||'';
console.log(JSON.stringify({
  instance:instance.name,
  motion_heading:text.includes('Motion (saved scene)'),
  grounding:text.includes('Ground to floor'),
  stand:text.includes('Stand on floor'),
  attach:text.includes('Attach to named socket'),
  promote:text.includes('Promote placeholder'),
  observe:text.includes('Observe motion (unpaid)'),
  connective:text.includes('Extend connective path'),
  look:text.includes('Face this instance'),
},null,2));
