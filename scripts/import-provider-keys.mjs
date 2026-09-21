import { createReadStream } from 'node:fs';
import { createInterface } from 'node:readline';
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const source='C:/Users/Nikoles/Dropbox/bots/CENTRAL_ACCESS_LIBRARY.env';
const destination=resolve('.env');
if(destination.replaceAll('\\','/')!=='C:/Users/Nikoles/Documents/MW2/.env')throw new Error('Run only from MW2 workspace');
// Only read the global provider section. Never load or source project blocks.
const allowed=new Set(['OPENAI_API','OPENAI_API_KEY','XAI_API_KEY','REPLICATE_API_TOKEN']);
const selected=new Map();
const counts=new Map();
const reader=createInterface({input:createReadStream(source,{encoding:'utf8'}),crlfDelay:Infinity});
for await(const line of reader){
 if(line.includes('BEGIN PROJECT BLOCK'))break;
 const match=line.match(/^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/);
 if(!match||!allowed.has(match[1]))continue;
 let value=match[2].trim();
 if((value.startsWith('"')&&value.endsWith('"'))||(value.startsWith("'")&&value.endsWith("'")))value=value.slice(1,-1);
 else value=value.replace(/\s+#.*$/,'').trim();
 if(!value)continue;
 selected.set(match[1],value);counts.set(match[1],(counts.get(match[1])??0)+1);
}
reader.close();
const keys={
 OPENAI_API_KEY:selected.get('OPENAI_API_KEY')??selected.get('OPENAI_API'),
 XAI_API_KEY:selected.get('XAI_API_KEY'),
 REPLICATE_API_TOKEN:selected.get('REPLICATE_API_TOKEN'),
};
for(const[name,value]of Object.entries(keys))if(!value||/[\r\n]/.test(value))throw new Error(`Missing or invalid ${name}`);
const previous=await readFile(destination,'utf8');
const retained=previous.split(/\r?\n/).filter(line=>!Object.keys(keys).some(key=>line.startsWith(key+'='))).join('\n').trimEnd();
await writeFile(destination,retained+'\n'+Object.entries(keys).map(([key,value])=>`${key}=${value}`).join('\n')+'\n',{mode:0o600});
const written=await readFile(destination,'utf8');
for(const[name,value]of Object.entries(keys))if(!written.split('\n').includes(`${name}=${value}`))throw new Error(`Verification failed for ${name}`);
console.log(JSON.stringify({configured:Object.keys(keys),source_section:'global provider keys only',openai_source:selected.has('OPENAI_API_KEY')?'OPENAI_API_KEY':'OPENAI_API',xai_duplicate_definitions:counts.get('XAI_API_KEY')??0,duplicate_policy:'last nonempty definition wins',values_printed:false}));
