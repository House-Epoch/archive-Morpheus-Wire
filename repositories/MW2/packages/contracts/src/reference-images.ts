import {z} from 'zod';
export const ReferencePlanSchema=z.object({
 entity_id:z.string().uuid(),expected_entity_revision_id:z.string().uuid(),
 kind:z.enum(['root','age','state']),branch_label:z.string().trim().min(1).max(100),
 parent_reference_id:z.string().uuid().nullable(),description:z.string().trim().min(1).max(8000),
 presentation:z.enum(['human','nonhuman','object']),
 quality:z.enum(['low','medium','high']),max_cost_usd:z.number().min(0.5).max(10),
}).strict().superRefine((input,ctx)=>{
 if((input.kind==='root')!==(input.parent_reference_id===null))ctx.addIssue({code:'custom',path:['parent_reference_id'],message:'Root references use text only. Age and state branches require exactly one selected reference image.'});
});
export const ApproveReferencePlanSchema=z.object({expected_revision_id:z.string().uuid()}).strict();
export const SelectReferenceSchema=z.object({expected_revision_id:z.string().uuid()}).strict();
export type ReferencePlanInput=z.infer<typeof ReferencePlanSchema>;
export const IMAGE_REFERENCE_PROFILE={model:'gpt-image-2',adapter_revision:'images-v1-2026-09-19',size:'1024x1024',format:'png',maximum_input_images:1} as const;
export function validateReferenceLineage(kind:string,parent:{kind:string;id:string;root_reference_id:string}|null):string|null{
 if(kind==='root')return parent?'root_reference_must_be_text_only':null;
 if(!parent)return 'reference_input_required';
 if(kind==='age'&&(parent.kind!=='root'||parent.root_reference_id!==parent.id))return 'age_requires_selected_root_only';
 if(kind==='state'&&!['root','age'].includes(parent.kind))return 'state_requires_selected_root_or_age';
 return null;
}
