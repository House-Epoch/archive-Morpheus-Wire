import type {ExistingCanonEntity} from '@morpheus-wire/contracts';
import {KNOWLEDGE_V3_PROFILE,type V3Manifest} from './knowledge-v3-plan.js';

/** Contract version 4 execution profile: version 3 stages plus the bounded notebook loop and typed dossiers. */
export const STORY_UNDERSTANDING_PROFILE={
 ...KNOWLEDGE_V3_PROFILE,version:'4',
 notebook_iterations_max:2,notebook_output_tokens:12000,
 identity_output_tokens:20000,section_output_tokens:10000,
 edit_output_tokens:6000,
} as const;
export type V4CanonEntity=ExistingCanonEntity&{revision_id:string;identity_status:string;state_keys:string[]};
export type V4Manifest=Omit<V3Manifest,'version'>&{version:'4';mode:'initial'|'incremental';existing_canon:V4CanonEntity[];existing_event_count:number;notebook:{iterations_max:number;output_tokens:number}};

/** Wrap a prepared version 3 manifest (after any notes reuse) into the version 4 plan. Pure and deterministic. */
export function prepareStoryUnderstanding(base:V3Manifest,existing:V4CanonEntity[],existingEventCount:number):V4Manifest{
 const p=STORY_UNDERSTANDING_PROFILE,iterations=p.notebook_iterations_max;
 const extra=iterations*p.notebook_output_tokens+(p.identity_output_tokens-KNOWLEDGE_V3_PROFILE.identity_output_tokens)+base.chunks.length*(p.section_output_tokens-KNOWLEDGE_V3_PROFILE.section_output_tokens);
 const output=base.plan.output_token_ceiling+extra;
 return {...base,version:'4',mode:existing.length?'incremental':'initial',existing_canon:[...existing].sort((a,b)=>a.id.localeCompare(b.id)),existing_event_count:existingEventCount,notebook:{iterations_max:iterations,output_tokens:p.notebook_output_tokens},
  plan:{...base.plan,normal_calls:base.plan.normal_calls+iterations,repair_calls_maximum:base.plan.repair_calls_maximum+iterations,output_token_ceiling:output,output_component_ceiling_usd:output*15/1_000_000,
   input_cost_note:base.plan.input_cost_note+` Astra also keeps a notebook for up to ${iterations} bounded iterations before the fresh identity emit; each iteration re-reads the exact source anchors.`}};
}
