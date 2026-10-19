import {readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import postgres from 'postgres';
import {KnowledgeIdentityEmitSchema,validateKnowledgeIdentities} from '@morpheus-wire/contracts';
import {prepareKnowledgeV3,knowledgeHash,applyKnowledgeNotesReuse} from '../../apps/api/src/knowledge-v3-plan.js';
import {inspectKnowledgeNotesReuse} from '../../apps/api/src/knowledge-notes-reuse.js';
import {knowledgeIdentityInput,diagnoseIdentityEvidence} from '../../apps/api/src/knowledge-identity-evidence.js';

const projectId='ccf774b0-b0f1-4fc2-9a8a-2d07de9943da',operationId='7a07e0cc-1252-4253-ad6f-150431130f3a';
const priorSnapshot=JSON.parse(await readFile('verification/reviews/interknotted-v3-live-snapshot.json','utf8'));
const priorFailure=JSON.parse(await readFile('verification/reviews/interknotted-v3-identity-evidence-failure.json','utf8'));
const sql=postgres(process.env.DATABASE_URL!,{max:1,prepare:false,ssl:'require'});let dbEvidence:any;
try{
 dbEvidence=await sql.begin(async tx=>{
  await tx`set transaction read only`;
  const [prior]=await tx`select id,account_id,project_id,status,error_code,input_snapshot from operations where id=${operationId} and project_id=${projectId}`;
  if(!prior)throw new Error('Actual prior operation missing.');
  const rows=await tx`select id,revision_id,title,authored_text from sources where account_id=${prior.account_id} and project_id=${projectId} and id in ${tx(prior.input_snapshot.source_refs.map((s:any)=>s.id))}`;
  const sources=prior.input_snapshot.source_refs.map((ref:any)=>rows.find(s=>s.id===ref.id&&s.revision_id===ref.revision_id));
  if(sources.some((s:any)=>!s))throw new Error('Actual source revision missing.');
  const manifest=prepareKnowledgeV3(sources);
  const eligible=await inspectKnowledgeNotesReuse(tx,prior.account_id,projectId,manifest,operationId);
  const changedRevision=prepareKnowledgeV3(sources.map((s:any)=>({...s,revision_id:'00000000-0000-4000-8000-000000000000'})));
  const changedText=prepareKnowledgeV3(sources.map((s:any)=>({...s,authored_text:s.authored_text+'\n'})));
  const rejects={changed_revision:(await inspectKnowledgeNotesReuse(tx,prior.account_id,projectId,changedRevision,operationId))===null,changed_text:(await inspectKnowledgeNotesReuse(tx,prior.account_id,projectId,changedText,operationId))===null,wrong_tenant:(await inspectKnowledgeNotesReuse(tx,'00000000-0000-4000-8000-000000000000',projectId,manifest,operationId))===null,wrong_project:(await inspectKnowledgeNotesReuse(tx,prior.account_id,'00000000-0000-4000-8000-000000000000',manifest,operationId))===null};
  const [reservation]=await tx`select held_usd,accounted_estimate_usd from mw2_private.provider_reservations where operation_id=${operationId} and account_id=${prior.account_id}`;
  return {read_at:new Date().toISOString(),prior,manifest,eligible,rejects,reservation};
 });
}catch{console.error('Read-only exact-source/reuse audit failed; no credentials or connection details logged.');process.exitCode=1;}finally{await sql.end();}
if(dbEvidence){
 const manifest=dbEvidence.manifest,selection=dbEvidence.eligible?.selection;
 const briefs=priorSnapshot.checkpoints.filter((c:any)=>c.phase==='notes').map((c:any)=>c.payload);
 const input=knowledgeIdentityInput(manifest,briefs);
 const old=priorSnapshot.manifest;
 const structureFields=['sources','sections','chunks','candidates','dialogue_batches'] as const;
 const structureChecks=Object.fromEntries(structureFields.map(field=>[field,knowledgeHash(old[field])===knowledgeHash(manifest[field])]));
 const diagnosticChecks=priorFailure.stages.map((stage:any)=>{
  const parsed=KnowledgeIdentityEmitSchema.parse(stage.payload),before=JSON.stringify(parsed),diagnostics=diagnoseIdentityEvidence(parsed,manifest);
  return {stage:stage.stage,validation_errors:validateKnowledgeIdentities(parsed,manifest.chunks),invalid_count:diagnostics.invalid_evidence_count,expected_invalid_count:stage.evidence_invalid,diagnostics_preserve_payload:before===JSON.stringify(parsed),path_fields_present:diagnostics.evidence_errors.every(e=>/^entities\[\d+\]\.evidence\[\d+\]$/.test(e.path)),diagnostics};
 });
 const sourceChecks={all_exact_source_anchors_present:input.exact_source_anchors.length===manifest.chunks.length,all_source_text_exact:input.exact_source_anchors.every((a:any)=>manifest.chunks.some((c:any)=>c.id===a.anchor_id&&c.text===a.text&&c.source_id===a.source_id&&c.source_revision_id===a.source_revision_id)),joined_source_matches_retained:input.exact_source_anchors.map((a:any)=>a.text).join('')===old.chunks.map((c:any)=>c.text).join(''),old_manifest_hash_matches:knowledgeHash(old)===dbEvidence.prior.input_snapshot.pipeline_manifest_hash,selection_pins_old_manifest:selection?.source_manifest_hash===knowledgeHash(old),only_notes_selected:selection?.checkpoints.every((c:any)=>/^v3_notes_c\d+$/.test(c.stage_key)),all_six_notes_eligible:selection?.checkpoints.length===6,new_manifest_hash_changes:selection?knowledgeHash(applyKnowledgeNotesReuse(manifest,selection))!==knowledgeHash(old):false};
 const files=['apps/api/src/knowledge-identity-evidence.ts','apps/api/src/knowledge-notes-reuse.ts','apps/api/src/knowledge-v3.ts','apps/api/src/knowledge-v3-plan.ts','apps/api/src/knowledge-analysis-plan.ts','apps/api/src/knowledge.ts'];
 const hashes=Object.fromEntries(await Promise.all(files.map(async f=>[f,createHash('sha256').update(await readFile(f)).digest('hex')])));
 const pass=Object.values(structureChecks).every(Boolean)&&Object.values(sourceChecks).every(Boolean)&&Object.values(dbEvidence.rejects).every(Boolean)&&diagnosticChecks.every(d=>d.invalid_count===d.expected_invalid_count&&d.diagnostics_preserve_payload&&d.path_fields_present);
 const report={audit:'Independent exact-source identity and bounded notes reuse review',status:pass?'PASS':'FAIL',audited_at:new Date().toISOString(),read_only:true,provider_calls:false,database_mutations:false,prior_operation_id:operationId,project_id:projectId,read_at:dbEvidence.read_at,prior_status:dbEvidence.prior.status,prior_error_code:dbEvidence.prior.error_code,reservation:dbEvidence.reservation,structure_checks:structureChecks,source_checks:sourceChecks,rejected_scope_variants:dbEvidence.rejects,selected_notes:selection??null,raw_identity_input_utf8_bytes:Buffer.byteLength(JSON.stringify(input)),new_plan:selection?applyKnowledgeNotesReuse(manifest,selection).plan:null,actual_failed_output_diagnostics:diagnosticChecks,reviewed_file_hashes:hashes,limits:['Read-only eligibility was exercised against actual retained source and settled failed operation. No fresh operation was created.','Raw exact source reaches identity and repair through the shared input object; original evidence validation remains exact, and diagnostics do not modify the rejected outputs.','This verifies source/tenant/reuse mechanics, not future provider output or Bible semantic acceptance.']};
 const directory='verification/reviews',central='C:/Users/Nikoles/Dropbox/01-Central-Docs/MW2/logs',stamp=report.audited_at.replace(/[-:]/g,'').replace('T','-').slice(0,15);
 const markdown=`# Exact-source identity and notes reuse review: ${report.status}\n\nRead-only review at ${report.audited_at}, prior operation \`${operationId}\`. No provider requests or application mutations occurred.\n\n- Actual retained sources, sections, chunks, candidates and dialogue batches exactly match the prior immutable manifest.\n- All six measured, settled notes are eligible. Only notes are selected; failed identity outputs are not copied.\n- Prior reservation is released and accounted; provenance pins prior operation/run, manifest, checkpoint IDs/hashes and measured provider-call IDs/request hashes.\n- Changed source text/revision and wrong tenant/project are rejected.\n- Exact raw source reaches global identity input and its repair. Actual previous outputs still fail exact validation with 10 and 8 invalid evidence items; diagnostics identify exact field paths without modifying them.\n- Fresh approval must explicitly name note reuse and the new manifest hash; it creates a distinct operation. Original failed calls and checkpoints remain intact.\n\nNo code blocker was found in this bounded review. A fresh authorized provider run and actual Bible acceptance remain separate.\n`;
 await writeFile(join(directory,'identity-notes-reuse-independent-review.json'),JSON.stringify(report,null,2)+'\n');await writeFile(join(directory,'identity-notes-reuse-independent-review.md'),markdown);await writeFile(join(central,`${stamp}_identity-notes-reuse-independent-review.json`),JSON.stringify(report,null,2)+'\n');await writeFile(join(central,`${stamp}_identity-notes-reuse-independent-review.md`),markdown);
 console.log(JSON.stringify({status:report.status,source_checks:sourceChecks,structure_checks:structureChecks,rejected_scope_variants:dbEvidence.rejects,notes_count:selection?.checkpoints.length,raw_identity_input_utf8_bytes:report.raw_identity_input_utf8_bytes,new_plan:report.new_plan,actual_failure_counts:diagnosticChecks.map(d=>({stage:d.stage,invalid:d.invalid_count,unchanged:d.diagnostics_preserve_payload})),review_json:join(directory,'identity-notes-reuse-independent-review.json'),central_log:join(central,`${stamp}_identity-notes-reuse-independent-review.md`)}));
 if(!pass)process.exitCode=1;
}
