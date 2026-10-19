import { z } from 'zod';
const id=z.string().uuid();
export const TrainingContributionSchema=z.object({
 operation_id:id,rights_note:z.string().trim().min(1).max(4000),redaction_note:z.string().trim().min(1).max(4000),
 redact_terms:z.array(z.string().min(3).max(2000)).max(30).default([]),
 reviewed_snapshot_hash:z.string().regex(/^[a-f0-9]{64}$/),confirmed:z.literal(true),
}).strict();
export const TrainingPreviewSchema=TrainingContributionSchema.omit({reviewed_snapshot_hash:true,confirmed:true});
export const DatasetCreateSchema=z.object({name:z.string().trim().min(1).max(160),example_ids:z.array(id).min(2).max(200),evaluation_percent:z.number().int().min(10).max(50).default(20)}).strict();
export const TrainingRunRequestSchema=z.object({dataset_id:id,base_model:z.string().trim().min(1).max(120),provider:z.string().trim().min(1).max(80),max_cost_usd:z.number().nonnegative().max(10000),confirmed:z.literal(true)}).strict();
export const LegalDraftSchema=z.object({kind:z.enum(['terms','privacy','training','diagnostics','marketing','beta']),title:z.string().trim().min(1).max(200),version:z.string().trim().min(1).max(100),body:z.string().min(1).max(200000),required:z.boolean(),effective_at:z.string().datetime()}).strict().refine(value=>!value.required||['terms','privacy'].includes(value.kind),'Only service terms and privacy acknowledgements can require reacceptance');
export const PublishLegalSchema=z.object({expected_revision_id:id,review_basis:z.string().trim().min(1).max(4000),confirmation:z.literal('PUBLISH')}).strict();
export const UpdateDraftSchema=z.object({title:z.string().trim().min(1).max(200),body:z.string().min(1).max(20000),audience:z.enum(['all','members','promoters','staff']).default('all'),scheduled_at:z.string().datetime().nullable().optional()}).strict();
export const DeletionConfirmationSchema=z.object({plan_id:id,plan_token:z.string().regex(/^[A-Za-z0-9_-]{43}$/),confirmation_name:z.string().min(1).max(120),action:z.enum(['archive','delete']).default('archive')}).strict();

export type TrainingSplitExample={id:string;project_id:string;source_hashes:string[];source_texts?:string[]};
/** Group complete stories and exact duplicated source lineage before splitting. */
export function assignTrainingSplits(examples:TrainingSplitExample[],evaluationPercent:number):Record<string,'train'|'evaluation'> {
 const parents=examples.map((_,i)=>i);const find=(i:number):number=>parents[i]===i?i:find(parents[i]!);
 const owners=new Map<string,number>();
 examples.forEach((e,i)=>{for(const key of [`project:${e.project_id}`,...e.source_hashes.map(hash=>`source:${hash}`)]){const prior=owners.get(key);if(prior!==undefined)parents[find(i)]=find(prior);else owners.set(key,i);}});
 const shingles=examples.map(example=>(example.source_texts??[]).map(text=>{const words=text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim().split(/\s+/).slice(0,2000);return new Set(words.length<3?[words.join(' ')]:words.slice(0,-2).map((word,index)=>`${word} ${words[index+1]} ${words[index+2]}`));}));
 for(let i=0;i<examples.length;i++)for(let j=0;j<i;j++)if(find(i)!==find(j)){
  const near=shingles[i]!.some(a=>shingles[j]!.some(b=>{let overlap=0;for(const shingle of a)if(b.has(shingle))overlap++;return overlap/Math.max(1,a.size+b.size-overlap)>=.8;}));
  if(near)parents[find(i)]=find(j);
 }
 const groups=new Map<number,TrainingSplitExample[]>();examples.forEach((e,i)=>{const root=find(i);groups.set(root,[...(groups.get(root)??[]),e]);});
 if(groups.size<2)throw new Error('independent_training_and_evaluation_lineages_required');
 const ordered=[...groups.values()].sort((a,b)=>a.map(e=>e.id).sort()[0]!.localeCompare(b.map(e=>e.id).sort()[0]!));
 const evaluationCount=Math.max(1,Math.min(ordered.length-1,Math.round(ordered.length*evaluationPercent/100)));
 return Object.fromEntries(ordered.flatMap((group,index)=>group.map(example=>[example.id,index<evaluationCount?'evaluation':'train'])));
}
export function containsCredentialMaterial(value:string):boolean {
 return /\bsk-[A-Za-z0-9_-]{20,}|\bBearer\s+[A-Za-z0-9._~-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----/.test(value);
}
