import {createPrivateKey,randomUUID,sign} from 'node:crypto';
const AUDIENCE='storyatom-db/acnlwzpoxmugdnduwlan';
const TARGET='https://acnlwzpoxmugdnduwlan.supabase.co/functions/v1/storyatom-storage';
export function createStorage({url=process.env.STORYATOM_STORAGE_URL,privateKey=process.env.STORYATOM_GATEWAY_PRIVATE_KEY,fetchImpl=fetch}={}){
 const configured=Boolean(url&&privateKey);
 if(url&&url!==TARGET)throw new Error('INVALID_STORAGE_TARGET');
 let key=null;if(configured)key=createPrivateKey(privateKey);
 async function call(action,input={},subject='dev:nik'){
  if(!configured)throw new Error('STORAGE_NOT_CONFIGURED');
  const iat=Math.floor(Date.now()/1000);
  const body=JSON.stringify({v:1,iss:'storyatom-cloud-mcp',aud:AUDIENCE,sub:subject,iat,exp:iat+30,jti:randomUUID(),action,input});
  const signature=sign(null,Buffer.from(body),key).toString('base64url');
  let response;
  try{response=await fetchImpl(url,{method:'POST',headers:{'content-type':'application/json','x-storyatom-signature':signature},body,redirect:'error',signal:AbortSignal.timeout(15000)});}
  catch{throw new Error('STORAGE_UNAVAILABLE');}
  let packet;try{packet=await response.json();}catch{throw new Error('INVALID_STORAGE_RESPONSE');}
  if(!response.ok||!packet?.ok){const code=typeof packet?.error==='string'&&/^[A-Z_]{1,64}$/.test(packet.error)?packet.error:'STORAGE_UNAVAILABLE';throw new Error(code);}
  return packet.result;
 }
 return {configured,call};
}
