import {describe,it,expect} from 'vitest';
import {estimateTextCost} from './provider.js';
import {zodTextFormat} from 'openai/helpers/zod';
import {KnowledgeEmitSchema,DialogueEmitSchema,KnowledgeIdentityEmitSchema,KnowledgeSectionEmitSchema,KnowledgeDialogueBindingsSchema} from '@morpheus-wire/contracts';
describe('real provider request contracts (no live generation)',()=>{
 it('compiles both structured output schemas',()=>{
  for(const schema of [KnowledgeEmitSchema,DialogueEmitSchema,KnowledgeIdentityEmitSchema,KnowledgeSectionEmitSchema,KnowledgeDialogueBindingsSchema]){
   const format=zodTextFormat(schema,'knowledge');
   expect(format.strict).toBe(true);
   expect(format.schema.additionalProperties).toBe(false);
  }
 });
 it('estimates cached and uncached usage without calling it invoiced cost',()=>{
  expect(estimateTextCost({input_tokens:1000,output_tokens:100,input_tokens_details:{cached_tokens:500}})).toBeCloseTo(0.002875);
 });
});
