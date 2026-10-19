import {describe,it,expect} from 'vitest';
import {EntityReviewSchema,FindingReviewSchema,DialogueReviewSchema,dialogueNeedsReview} from './canon-review.js';
import {KnowledgeEmitSchema} from './knowledge-workflow.js';
const id='00000000-0000-4000-8000-000000000001';
describe('canon review contracts (isolated unit fixtures)',()=>{
 it('does not promote an unresolved or legacy identity just because an ID exists',()=>{
  for(const identity_status of ['unresolved','unreviewed',undefined])expect(dialogueNeedsReview({speaker_kind:'cast',event_id:id,...(identity_status?{identity_status}:{})})).toBe(true);
  expect(dialogueNeedsReview({speaker_kind:'cast',event_id:id,identity_status:'established'})).toBe(false);
 });
 it('treats an unresolved cast binding as review-only, never canonical',()=>{
  expect(dialogueNeedsReview({speaker_kind:'cast',event_id:id,identity_status:'unresolved'})).toBe(true);
 });
 it('preserves unknown speakers and unresolved events as candidates',()=>{
  expect(dialogueNeedsReview({speaker_kind:'unknown',event_id:id})).toBe(true);
  expect(dialogueNeedsReview({speaker_kind:'narrator',event_id:null})).toBe(true);
  expect(dialogueNeedsReview({speaker_kind:'narrator',event_id:id})).toBe(false);
 });
 it('requires review provenance and an explicit identity decision',()=>{
  const edit={expected_revision_id:id,reason:'The source identifies this person.',display_name:'Ada',identity_status:'established',summary:'',appearance:'',psychology:'',voice:''};
  expect(EntityReviewSchema.safeParse(edit).success).toBe(true);
  expect(EntityReviewSchema.safeParse({...edit,reason:'   '}).success).toBe(false);
  expect(EntityReviewSchema.safeParse({...edit,identity_status:'unreviewed'}).success).toBe(false);
 });
 it('keeps open questions separate from contradictory claims and requires a resolution to close either',()=>{
  const edit={expected_revision_id:id,reason:'The source leaves this unanswered.',kind:'uncertainty',status:'unresolved',resolution:''};
  expect(FindingReviewSchema.safeParse(edit).success).toBe(true);
  expect(FindingReviewSchema.safeParse({...edit,status:'resolved'}).success).toBe(false);
  expect(FindingReviewSchema.safeParse({...edit,resolution:'Invented answer'}).success).toBe(false);
 });
 it('rejects non-cast discriminators carrying cast IDs',()=>{
  const edit={expected_revision_id:id,reason:'Speaker is not identified.',speaker_kind:'unknown',speaker_entity_id:null,speaker_revision_id:null,event_id:id,event_revision_id:id,text:'Wait.',language:'en',delivery_intent:''};
  expect(DialogueReviewSchema.safeParse(edit).success).toBe(true);
  expect(DialogueReviewSchema.safeParse({...edit,speaker_entity_id:id}).success).toBe(false);
  expect(DialogueReviewSchema.safeParse({...edit,speaker_kind:'cast'}).success).toBe(false);
 });
 it('requires explicit interpretation certainty and finding classification',()=>{
  const finding={description:'Who is speaking remains unknown.',entity_keys:[],evidence:[{source_id:id,source_revision_id:id,quote:'A voice spoke.'}]};
  const input={entities:[],events:[],claims:[],relationships:[],conflicts:[finding]};
  expect(KnowledgeEmitSchema.safeParse(input).success).toBe(false);
  expect(KnowledgeEmitSchema.safeParse({...input,conflicts:[{...finding,kind:'uncertainty'}]}).success).toBe(true);
 });
});
