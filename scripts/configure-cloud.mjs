import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
const root=path.resolve(import.meta.dirname,'..');
const p=JSON.parse(fs.readFileSync(path.join(root,'package.json'),'utf8'));
p.name='morpheus-cloud-mcp';p.version='0.3.0';p.engines={node:'>=24 <27'};
p.scripts.test='node --test tests/*.test.js';
fs.writeFileSync(path.join(root,'package.json'),JSON.stringify(p,null,2)+'\n');
const reference=path.resolve(root,'../reference-electron');
const manifest=JSON.parse(fs.readFileSync(path.join(root,'reference/manifest.json'),'utf8'));
const files=[];
for(const entry of manifest.files){
 const source=path.join(reference,entry.path);
 if(!fs.existsSync(source))throw Error('Missing authoritative reference: '+entry.path);
 const bytes=fs.readFileSync(source);const dest=path.join(root,'reference/electron',entry.path);
 fs.mkdirSync(path.dirname(dest),{recursive:true});fs.writeFileSync(dest,bytes);
 files.push({...entry,sha256:createHash('sha256').update(bytes).digest('hex'),bytes:bytes.length});
}
manifest.source_commit='49b5ca9d144d03674e7d73a6c379886c85d8e656';
manifest.source_repository='House-Epoch/morpheuswire-local-electron';manifest.files=files;
fs.writeFileSync(path.join(root,'reference/manifest.json'),JSON.stringify(manifest,null,2)+'\n');
fs.writeFileSync(path.join(root,'railway.json'),JSON.stringify({build:{builder:'RAILPACK',buildCommand:'npm run build'},deploy:{startCommand:'npm start',healthcheckPath:'/healthz',healthcheckTimeout:120,restartPolicyType:'ON_FAILURE',restartPolicyMaxRetries:3}},null,2)+'\n');
fs.mkdirSync(path.join(root,'docs'),{recursive:true});
console.log('Cloud package configured; refreshed '+files.length+' read-only references to '+manifest.source_commit);
