import {describe,it,expect} from 'vitest';
import sharp from 'sharp';
import {imageUsageEstimate,referenceEstimate,imagePricing} from './reference-provider.js';
import {inspectStillImage} from './media-storage.js';
import {ReferencePlanSchema,validateReferenceLineage,IMAGE_REFERENCE_PROFILE,emptyDossier} from '@morpheus-wire/contracts';
import {referenceSlots} from './reference.js';
const id='00000000-0000-4000-8000-000000000001';
describe('reference image contracts and validation (no live generation)',()=>{
 it('fixes the requested model and single-image profile without provider fallback',()=>{
  expect(IMAGE_REFERENCE_PROFILE.model).toBe('gpt-image-2');expect(imagePricing.model).toBe('gpt-image-2');expect(IMAGE_REFERENCE_PROFILE.maximum_input_images).toBe(1);
 });
 it('keeps generation text-only at the root and forbids hidden extra images',()=>{
  const input={entity_id:id,expected_entity_revision_id:id,kind:'root',branch_label:'Root',parent_reference_id:null,description:'User creative brief',presentation:'object',quality:'medium',max_cost_usd:1};
  expect(ReferencePlanSchema.safeParse(input).success).toBe(true);
  expect(ReferencePlanSchema.safeParse({...input,parent_reference_id:id}).success).toBe(false);
  expect(ReferencePlanSchema.safeParse({...input,extra_image_ids:[id]}).success).toBe(false);
  expect(ReferencePlanSchema.safeParse({...input,kind:'age'}).success).toBe(false);
 });
 it('never derives a new age from an age or state image',()=>{
  expect(validateReferenceLineage('age',{id,kind:'root',root_reference_id:id})).toBe(null);
  expect(validateReferenceLineage('age',{id:'other',kind:'age',root_reference_id:id})).toBe('age_requires_selected_root_only');
  expect(validateReferenceLineage('state',{id:'other',kind:'state',root_reference_id:id})).toBe('state_requires_selected_root_or_age');
 });
 it('prices actual reported usage and preserves missing usage as unknown',()=>{
  expect(imageUsageEstimate(undefined)).toBe(null);
  expect(imageUsageEstimate({input_tokens:300,input_tokens_details:{text_tokens:100,image_tokens:200},output_tokens:400,total_tokens:700})).toBeCloseTo(0.0141);
  expect(referenceEstimate('brief','medium',true).reserve_recommended_usd).toBeGreaterThan(referenceEstimate('brief','medium',false).reserve_recommended_usd);
 });
 it('assembles prompts from typed slots so states never leak into the neutral identity plate',()=>{
  const dossier=emptyDossier('cast');if(dossier.kind!=='cast')throw new Error('unreachable');
  dossier.core_identity.physical_baseline='slight build, dark hair';dossier.core_identity.gender='woman';
  dossier.age_branches=[{key:'adult_2044',label:'Adult 2044',life_stage:'adult',approximate_age:'forty-two',appearance:'lined face',evidence:[]}];
  dossier.appearance_states=[{key:'green_coat',label:'Green coat',age_branch_key:'adult_2044',description:'deep green coat',trigger:'',evidence:[]},{key:'uniform',label:'School uniform',age_branch_key:null,description:'school uniform',trigger:'',evidence:[]}];
  const entity={entity_kind:'cast',summary:'Keeper',appearance:'',dossier};
  const root=referenceSlots(entity,'root','root');
  expect(root.identity).toBe('woman; slight build, dark hair');expect(root.age).toBe('');expect(root.state).toBe('');expect(root.excluded).toContain('Green coat');expect(root.excluded).toContain('School uniform');
  const age=referenceSlots(entity,'age','Adult 2044');expect(age.age).toBe('Adult 2044; adult; forty-two; lined face');expect(age.state).toBe('');expect(age.excluded).toBe('');
  const state=referenceSlots(entity,'state','green_coat');expect(state.state).toBe('Green coat: deep green coat');expect(state.age).toContain('Adult 2044');
  expect(referenceSlots({entity_kind:'cast',summary:'Legacy identity',appearance:'tall',dossier:{}},'root','root').identity).toBe('tall');
 });
 it('fully decodes actual image bytes and rejects truncation',async()=>{
  // This generated pixel fixture is isolated to the decoder unit test and is never uploaded.
  const bytes=await sharp({create:{width:32,height:32,channels:3,background:'#123456'}}).png().toBuffer();
  const result=await inspectStillImage(bytes);expect(result.width).toBe(32);expect(result.media_type).toBe('image/png');expect(result.content_hash).toHaveLength(64);
  await expect(inspectStillImage(bytes.subarray(0,40))).rejects.toThrow('image_decode_failed');
 });
});
