import fs from 'node:fs';
import path from 'node:path';
const root=path.resolve(import.meta.dirname,'..');
function patch(file,before,after){const p=path.join(root,file),text=fs.readFileSync(p,'utf8');if(!text.includes(before))throw Error('Patch anchor missing: '+file);fs.writeFileSync(p,text.replace(before,after));}
patch('scripts/build.mjs',"if(/\\.(md|json|py)$/i.test(f.path))files.push({...f,text:bytes.toString('utf8')});",`if(/\\.(md|json|py)$/i.test(f.path)){
  const source_encoding=bytes[0]===0xff&&bytes[1]===0xfe?'utf-16le':bytes[0]===0xfe&&bytes[1]===0xff?'utf-16be':'utf-8';
  const text=new TextDecoder(source_encoding,{fatal:true}).decode(bytes);
  files.push({...f,source_encoding,text_sha256:createHash('sha256').update(text).digest('hex'),text});
 }`);
patch('src/repository.js','return {data:{path:f.path,sha256:f.sha256,offset:p.offset,','return {data:{path:f.path,sha256:f.sha256,source_encoding:f.source_encoding,text_sha256:f.text_sha256,offset:p.offset,');
patch('tests/cloud-workflows.test.js',"digest('hex'),file.sha256,file.path)","digest('hex'),file.text_sha256,file.path)");
patch('tests/http.test.js',"init.body.result.serverInfo.name,'morpheuswire'","init.body.result.serverInfo.name,'morpheus-cloud-mcp'");
console.log('Preserved original byte hashes, decoded BOM-declared text without replacement characters, and added decoded-text hashes.');
