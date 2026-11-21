import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {KnowledgeIdentityEmitSchema,validateKnowledgeIdentities} from '@morpheus-wire/contracts';
import {knowledgeIdentityInput,diagnoseIdentityEvidence} from '../../apps/api/src/knowledge-identity-evidence.js';
import {prepareKnowledgeV3,applyKnowledgeNotesReuse,knowledgeHash} from '../../apps/api/src/knowledge-v3-plan.js';
// Retained actual evidence only. No database connection, records, or provider calls.
const snapshot=JSON.parse(await readFile('verification/reviews/interknotted-v3-live-snapshot.json','utf8'));
const failed=JSON.parse(await readFile('verification/reviews/interknotted-v3-identity-evidence-failure.json','utf8'));
const manifest=prepareKnowledgeV3(snapshot.manifest.sources.map((s:any)=>({id:s.source_id,revision_id:s.source_revision_id,title:s.title,authored_text:s.chunks.map((c:any)=>c.text).join('')})));
assert.deepEqual(manifest.chunks,snapshot.manifest.chunks);
const briefs=snapshot.checkpoints.filter((c:any)=>c.phase==='notes').map((c:any)=>c.payload),input=knowledgeIdentityInput(manifest,briefs);
assert.equal(briefs.length,6);assert.equal(input.exact_source_anchors.length,6);
assert.equal(input.exact_source_anchors.map(c=>c.text).join(''),manifest.chunks.map(c=>c.text).join(''));
const stages=failed.stages.map((stage:any)=>{const payload=KnowledgeIdentityEmitSchema.parse(stage.payload),diagnostics=diagnoseIdentityEvidence(payload,manifest);assert.equal(diagnostics.invalid_evidence_count,stage.evidence_invalid);assert.ok(validateKnowledgeIdentities(payload,manifest.chunks).includes('invalid_source_quote'));assert.ok(diagnostics.evidence_errors.every(d=>d.path.startsWith('entities[')));return {stage:stage.stage,invalid_evidence_count:diagnostics.invalid_evidence_count,all_remain_rejected:true,diagnostics};});
const report={operation_id:snapshot.operation.id,providers_called:false,database_accessed:false,exact_raw_chunks_in_identity_request:input.exact_source_anchors.length,notes_retained:briefs.length,new_execution_profile:manifest.execution_profile,manifest_hash_without_reuse:knowledgeHash(manifest),normal_plan_before_reuse:manifest.plan,stages};
await writeFile('verification/reviews/identity-evidence-fix-verification.json',JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({raw_chunks:6,notes:6,stages:stages.map(({diagnostics,...s})=>s),report:'verification/reviews/identity-evidence-fix-verification.json'}));
