const ENDPOINT='https://api.typesafe.ai/v1/systemone';
export const PACK_QUESTIONS=Object.freeze({route:{type:'choice',instructions:'Which context routing action best matches the request?',criteria:{direct:'Exact deterministic graph lookup',hydrate:'Retrieve relevant graph context',review:'Ambiguous request requiring review'}},needs_sensitivity:{type:'noul',instructions:'Would changing one of the supplied graph facts materially change the requested decision?'},effort:{type:'score',instructions:'How much reasoning effort is needed for this request?',criteria:['simple classification','moderate synthesis','high-impact complex judgment']}});
export const UNPACK_QUESTIONS=Object.freeze({change_type:{type:'choice',instructions:'Classify the proposed change without treating it as canon.',criteria:{new_fact:'New proposed fact',revision:'Proposed revision to an existing fact',expression:'Derived expression only',none:'No graph change'}},needs_review:{type:'noul',instructions:'Could this proposal conflict with established constraints, temporal facts, or viewer disclosure rules?'},ripple:{type:'score',instructions:'How broadly could this proposed change affect dependent graph decisions?',criteria:['local only','few dependent nodes','multiple narrative branches','foundational or global impact']}});
export async function decide({state,questions,fetchImpl=fetch,key=process.env.TYPE_SAFE_API,timeoutMs=12000}){
 if(!key) return {ok:false,error:'JEV_NOT_CONFIGURED'};
 if(!state || !questions || !Object.keys(questions).length) return {ok:false,error:'INVALID_DECISION_REQUEST'};
 const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),timeoutMs);
 try{
  const response=await fetchImpl(ENDPOINT,{method:'POST',headers:{Authorization:`Bearer ${key}`,'Content-Type':'application/json'},body:JSON.stringify({model:'jev-latest',state,questions}),signal:controller.signal});
  if(!response.ok)return {ok:false,error:'JEV_PROVIDER_ERROR',status:response.status};
  const body=await response.json();
  if(!body || typeof body.answers!=='object' || !body.answers || Object.keys(questions).some(q=>!(q in body.answers)))return {ok:false,error:'INVALID_JEV_RESPONSE'};
  return {ok:true,model:body.model??null,answers:body.answers,usage:body.usage??null,advisory:true};
 }catch(e){return {ok:false,error:e?.name==='AbortError'?'JEV_TIMEOUT':'JEV_UNAVAILABLE'};}finally{clearTimeout(timer);}
}
export const pack=({state,...opts})=>decide({state,questions:PACK_QUESTIONS,...opts});
export const unpack=({state,...opts})=>decide({state,questions:UNPACK_QUESTIONS,...opts});
