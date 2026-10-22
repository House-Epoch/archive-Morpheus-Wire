import fs from 'node:fs';
import {fetchProviderOutput,OUTPUT_HOSTS} from './src/core/execution/provider-output.js';
const input=JSON.parse(fs.readFileSync(0,'utf8'));
try {
  const result=await fetchProviderOutput(input.url,{hosts:OUTPUT_HOSTS.higgsfield,expectedKind:input.kind || null});
  process.stdout.write(JSON.stringify({...result,bytes:result.bytes.toString('base64')}));
} catch(error) { process.stderr.write(error.message);process.exitCode=1; }
