import {describe,it,expect} from 'vitest';
import {KnowledgeEmitSchema,validateKnowledgeEvidence,type KnowledgeEmit} from './knowledge-workflow.js';
const source={id:'00000000-0000-4000-8000-000000000001',revision_id:'00000000-0000-4000-8000-000000000002',authored_text:'Ada waits at the dock.'};
const anchor={source_id:source.id,source_revision_id:source.revision_id,quote:source.authored_text};
function payload():KnowledgeEmit{return {entities:[{key:'ada',entity_kind:'cast',identity_status:'established',display_name:'Ada',aliases:[],summary:'',appearance:'',psychology:'',voice:'',evidence:[anchor]}],events:[],claims:[],relationships:[],conflicts:[]};}
describe('knowledge evidence validation (isolated unit data)',()=>{
 it('accepts only source-backed pinned evidence',()=>expect(validateKnowledgeEvidence(KnowledgeEmitSchema.parse(payload()),[source])).toEqual([]));
 it('rejects fabricated quotation',()=>{const p=payload();p.entities[0]!.evidence=[{...anchor,quote:'Ada flies away.'}];expect(validateKnowledgeEvidence(p,[source])).toContain('invalid_source_quote');});
 it('rejects a quote from a different revision',()=>expect(validateKnowledgeEvidence(payload(),[{...source,revision_id:'00000000-0000-4000-8000-000000000003'}])).toContain('invalid_source_quote'));
 it('rejects duplicate identities and unresolved endpoints',()=>{const p=payload();p.entities.push({...p.entities[0]!});p.relationships.push({from_key:'ada',to_key:'unknown',relationship_type:'knows',description:'',evidence:[anchor]});expect(validateKnowledgeEvidence(p,[source])).toEqual(['duplicate_entity_key','unresolved_relationship']);});
 it('allows unknown time without inventing a calendar date',()=>{const p=payload();p.events.push({key:'wait',title:'Waiting',description:'',participant_keys:['ada'],location_key:null,time_description:'',time_certainty:'unknown',evidence:[anchor]});expect(validateKnowledgeEvidence(p,[source])).toEqual([]);});
});
