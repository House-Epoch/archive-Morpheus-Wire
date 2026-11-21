// Host attachment URLs are public HTTPS input only; pin validated DNS and never forward service credentials.
import {lookup} from 'node:dns/promises';
import {request} from 'node:https';
import {isIP} from 'node:net';
import {Readable,Transform} from 'node:stream';
import {pipeline} from 'node:stream/promises';
import {createWriteStream} from 'node:fs';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
const error=code=>Object.assign(new Error(code),{status:400});
export function publicAddress(address) {
  if(isIP(address)===4){const [a,b,c]=address.split('.').map(Number);return !(a===0||a===10||a===127||a>=224||a===100&&b>=64&&b<=127||a===169&&b===254||a===172&&b>=16&&b<=31||a===192&&(b===168||b===0||b===2)||a===198&&(b===18||b===19||b===51&&c===100)||a===203&&b===0&&c===113);}
  return isIP(address)===6 && /^[23][0-9a-f]{3}:/i.test(address) && !/^2001:0?db8:/i.test(address);
}
export async function openHostFile(file,{maxBytes,lookupImpl=lookup,requestImpl=request,redirects=3}={}) {
  if(!file||typeof file.download_url!=='string'||typeof file.file_id!=='string'||!file.file_id||file.file_id.length>512)throw error('invalid_host_file');
  const open=async(value,left)=>{
    let url;try{url=new URL(value);}catch{throw error('invalid_upload_url');}
    if(url.protocol!=='https:'||url.username||url.password||url.hash||url.port&&url.port!=='443'||url.href.length>16000)throw error('invalid_upload_url');
    const hostname=url.hostname.replace(/^\[|\]$/g,'');
    const records=isIP(hostname)?[{address:hostname,family:isIP(hostname)}]:await lookupImpl(hostname,{all:true,verbatim:true});
    if(!records.length||records.some(r=>!publicAddress(r.address)))throw error('private_upload_destination');
    const selected=records[0];
    const response=await new Promise((resolve,reject)=>{
      const req=requestImpl(url,{method:'GET',signal:AbortSignal.timeout(120000),headers:{'accept-encoding':'identity'},
        lookup:(_host,options,done)=>options?.all?done(null,[selected]):done(null,selected.address,selected.family)},resolve);
      req.on('error',reject);req.end();
    });
    if([301,302,303,307,308].includes(response.statusCode)){
      response.resume();if(!left||!response.headers.location)throw error('upload_redirect_refused');
      return open(new URL(response.headers.location,url).href,left-1);
    }
    if(response.statusCode!==200){response.resume();throw error('upload_download_failed');}
    if(Number(response.headers['content-length'])>maxBytes){response.destroy();throw error('upload_too_large');}
    let size=0;const bound=new Transform({transform(chunk,_encoding,done){size+=chunk.length;if(size>maxBytes){response.destroy();return done(error('upload_too_large'));}done(null,chunk);}});
    response.on('error',e=>bound.destroy(e));response.pipe(bound);
    return {body:bound,mime_type:String(response.headers['content-type']||'application/octet-stream').split(';')[0]};
  };
  return open(file.download_url,redirects);
}
export async function spoolDelivery(response,{charge=()=>{}}={}) {
  const dir=await mkdtemp(path.join(tmpdir(),'studio-mcp-delivery-')),file=path.join(dir,'asset');let bytes=0;
  try{
    await pipeline(Readable.fromWeb(response.body),new Transform({transform(chunk,_encoding,done){try{charge(chunk.length);bytes+=chunk.length;done(null,chunk);}catch(e){done(e);}}}),createWriteStream(file,{mode:0o600}));
    return {file,dir,bytes,cleanup:()=>rm(dir,{recursive:true,force:true})};
  }catch(e){await rm(dir,{recursive:true,force:true});throw e;}
}
