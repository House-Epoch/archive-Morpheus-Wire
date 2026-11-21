import test from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import {Readable} from 'node:stream';
import {readFile} from 'node:fs/promises';
import {openHostFile,publicAddress,spoolDelivery} from './external-files.mjs';
test('host files reject private destinations and pin DNS without forwarding credentials',async()=>{
  for(const ip of ['127.0.0.1','10.1.2.3','169.254.169.254','100.64.1.1','192.168.1.1','::1','fd00::1','::ffff:127.0.0.1','2001:db8::1'])assert.equal(publicAddress(ip),false,ip);
  assert.equal(publicAddress('8.8.8.8'),true);assert.equal(publicAddress('2606:4700:4700::1111'),true);
  const file={download_url:'https://upload.test/file',file_id:'host_file'};
  await assert.rejects(()=>openHostFile(file,{maxBytes:100,lookupImpl:async()=>[{address:'127.0.0.1',family:4}]}),/private_upload_destination/);
  let options;
  const requestImpl=(_url,o,callback)=>{options=o;const req=new EventEmitter();req.end=()=>{const res=Readable.from([Buffer.from('film')]);res.statusCode=200;res.headers={'content-type':'video/mp4'};callback(res);};return req;};
  const out=await openHostFile(file,{maxBytes:100,lookupImpl:async()=>[{address:'8.8.8.8',family:4}],requestImpl});
  assert.equal(options.headers.authorization,undefined);await new Promise((resolve,reject)=>options.lookup('upload.test',{all:false},(e,address)=>{if(e)return reject(e);assert.equal(address,'8.8.8.8');resolve();}));
  const chunks=[];for await(const chunk of out.body)chunks.push(chunk);assert.equal(Buffer.concat(chunks).toString(),'film');assert.equal(out.mime_type,'video/mp4');
});
test('large binary delivery streams to a private temporary file with quota accounting',async()=>{
  let charged=0;const data=Buffer.alloc(2*1024*1024,7);
  const result=await spoolDelivery(new Response(data),{charge:n=>{charged+=n;}});
  try{assert.equal(charged,data.length);assert.equal(result.bytes,data.length);assert.deepEqual(await readFile(result.file),data);}finally{await result.cleanup();}
  await assert.rejects(()=>spoolDelivery(new Response(data),{charge:()=>{throw Error('delivery_capacity');}}),/delivery_capacity/);
});
