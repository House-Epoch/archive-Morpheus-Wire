const sid='a47503a1-2efd-48d7-84e1-2a55d5d9c45b';
const base=`http://localhost:8000/browser/sessions/${sid}`;
const spatial='http://host.docker.internal:3000/#/stories/1825fd31-7926-4dcf-8ef4-059debc292ef/spatial';
async function call(path,method='GET',body){
  const r=await fetch(base+path,{method,headers:{'Content-Type':'application/json','Accept':'application/json','X-Trace-Id':'motion-ui-20260920'},...(body?{body:JSON.stringify(body)}:{})});
  return {status:r.status,body:await r.json()};
}
const nav=await call('/navigate','POST',{url:spatial});
await new Promise(r=>setTimeout(r,2500));
const f=await call('/frame?mode=auto');
const text=f.body.text||'';
const buttons=[...text.matchAll(/\[(\d+)\] button "([^"]+)"/g)].map(([,ref,name])=>({ref:Number(ref),name}));
const pick=name=>buttons.find(b=>b.name===name);
const wanted=['Stand on floor','Ground to floor','Attach to named socket','Face this instance','Observe motion (unpaid)','Extend connective path','Promote placeholder'];
const found=Object.fromEntries(wanted.map(n=>[n,pick(n)?.ref??null]));
console.log(JSON.stringify({nav:nav.status,url:nav.body.session?.url,found,buttons:buttons.map(b=>b.name).filter(n=>/Stand|Ground|Attach|Face|Observe|Connective|Promote|Save scene|box|sphere/i.test(n)).slice(0,40),text_has_motion:text.includes('Motion (saved scene)'),text_has_instances:/instances/i.test(text)},null,2));
