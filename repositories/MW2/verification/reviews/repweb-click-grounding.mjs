const sid='a47503a1-2efd-48d7-84e1-2a55d5d9c45b';
const base=`http://localhost:8000/browser/sessions/${sid}`;
async function frame(){return (await fetch(base+'/frame?mode=auto',{headers:{Accept:'application/json'}})).json();}
async function step(body){
  const r=await fetch(base+'/step',{method:'POST',headers:{'Content-Type':'application/json','Accept':'application/json'},body:JSON.stringify(body)});
  return r.json();
}
const f=await frame();
const buttons=[...f.text.matchAll(/\[(\d+)\] button "([^"]+)"/g)].map(([,ref,name])=>({ref:Number(ref),name}));
const instance=buttons.find(b=>b.name.includes('tin box'))||buttons.find(b=>b.name.includes('Verification placeholder'));
if(!instance){console.log(JSON.stringify({ok:false,buttons:buttons.map(b=>b.name)}));process.exit(1);}
const after=await step({frame_seq:f.frame_seq,actions:[{action:'click',ref:instance.ref}],wait_for:[{type:'text_contains',value:'Motion'}],return_frame:'full'});
const text=after.frame?.text||'';
const found=['Stand on floor','Ground to floor','Attach to named socket','Face this instance','Observe motion (unpaid)','Extend connective path','Promote placeholder'].map(name=>({name,present:text.includes(name)}));
const ground=[...text.matchAll(/\[(\d+)\] button "Ground to floor"/g)][0];
let clicked=null;
if(ground){
  const seq=after.frame.frame_seq;
  clicked=await step({frame_seq:seq,actions:[{action:'click',ref:Number(ground[1])}],wait_for:[{type:'text_contains',value:'Grounding'}],return_frame:'diff'});
}
console.log(JSON.stringify({clicked_instance:instance.name,found,ground_ref:ground?Number(ground[1]):null,click_status:clicked?{ok:true,text:(clicked.frame?.text||'').slice(0,400)}:null},null,2));
