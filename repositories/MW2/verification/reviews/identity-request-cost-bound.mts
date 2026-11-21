import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {zodTextFormat} from 'openai/helpers/zod';
import {KnowledgeIdentityEmitSchema} from '@morpheus-wire/contracts';
import {knowledgeIdentityInput,diagnoseIdentityEvidence} from '../../apps/api/src/knowledge-identity-evidence.js';
import {textPricing} from '../../apps/api/src/provider.js';
const snapshot=JSON.parse(await readFile('verification/reviews/interknotted-v3-live-snapshot.json','utf8'));
const failed=JSON.parse(await readFile('verification/reviews/interknotted-v3-identity-evidence-failure.json','utf8'));
const code=await readFile('apps/api/src/knowledge-v3.ts','utf8'),behavior=code.match(/const behavior=`([^`]+)`;/)![1]!,identity=code.match(/this\.structured\('v3_identities','identities',behavior\+'([^']+)',knowledgeIdentityInput/)![1]!;
assert.ok(behavior&&identity);
const input=knowledgeIdentityInput(snapshot.manifest,snapshot.checkpoints.filter((c:any)=>c.phase==='notes').map((c:any)=>c.payload));
function bound(stage:string,instructions:string,input:object){const request={model:'gpt-5.4',instructions,input:JSON.stringify(input),max_output_tokens:14000,store:false,service_tier:'default',reasoning:{effort:'low'},text:{format:zodTextFormat(KnowledgeIdentityEmitSchema,stage)}};const inputBytes=Buffer.byteLength(JSON.stringify(request),'utf8');return {stage,input_upper_tokens_utf8_bytes:inputBytes,output_token_cap:14000,conservative_dispatch_upper_usd:(inputBytes*textPricing.input+14000*textPricing.output)/textPricing.per};}
const primary=bound('v3_identities',behavior+identity,input);
const prior=KnowledgeIdentityEmitSchema.parse(failed.stages.at(-1).payload);
const repair=bound('v3_identities_repair',behavior+identity+' This is the only bounded repair. Correct the supplied validation failures. Keep valid decisions and exact quotations. Produce the complete bounded scope; do not skip rows to meet the token limit.',{...input,invalid_output:JSON.stringify(prior),validation_errors:['invalid_source_quote'],validation_details:diagnoseIdentityEvidence(prior,snapshot.manifest)});
const report={read_only:true,providers_called:false,operation_id:snapshot.operation.id,measured_input:'Complete retained source, six retained briefs, exact production instructions and compiled output schema',primary,repair_with_prior_actual_rejected_payload:repair,limitation:'A future repair uses its actual rejected payload, so its bound is rechecked at dispatch. These are individual conservative dispatch bounds, not a total-run price or promise of success within cap.'};
await writeFile('verification/reviews/identity-request-cost-bound.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
