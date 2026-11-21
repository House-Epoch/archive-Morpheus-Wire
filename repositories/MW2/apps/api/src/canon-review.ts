import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import { EntityReviewSchema, ClaimReviewSchema, FindingReviewSchema, DialogueReviewSchema, dialogueNeedsReview, validateDossier } from '@morpheus-wire/contracts';
import { DomainError, type ApiContext } from './core.js';

const paramsSchema = z.object({id:z.string().uuid(),recordId:z.string().uuid()});
export function registerCanonReviewRoutes(app:FastifyInstance, {db,actor,account,mutate}:ApiContext) {
  for(const [table,type] of [['events','Event'],['relationships','Relationship']] as const)app.get(`/projects/:id/${table}/:recordId/history`,async req=>{
    const {id,recordId}=paramsSchema.parse(req.params),a=await account(actor(req));
    const [row]=await db`select id from ${db(table)} where id=${recordId} and account_id=${a.id} and project_id=${id}`;
    if(!row)throw new DomainError(404,'record_not_found');
    return {revisions:await db`select revision_id,content,created_at from mw2_private.canon_revisions where account_id=${a.id} and project_id=${id} and record_type=${type} and record_id=${recordId} order by created_at desc limit 100`,reviews:await db`select * from canon_reviews where account_id=${a.id} and project_id=${id} and record_type=${type} and record_id=${recordId} order by created_at desc limit 100`};
  });
  const configuration = {
    entities: {type:'Entity',schema:EntityReviewSchema},
    claims: {type:'Claim',schema:ClaimReviewSchema},
    conflicts: {type:'Conflict',schema:FindingReviewSchema},
    dialogues: {type:'Dialogue',schema:DialogueReviewSchema},
  } as const;
  async function preserve(tx:postgres.TransactionSql,type:string,row:postgres.Row) {
    await tx`insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content)
      values(${row.revision_id},${row.account_id},${row.project_id},${type},${row.id},${tx.json(row)}) on conflict(revision_id) do nothing`;
  }
  for (const [table, config] of Object.entries(configuration)) {
    app.get(`/projects/:id/${table}/:recordId/history`,async req => {
      const {id,recordId}=paramsSchema.parse(req.params),a=await account(actor(req));
      const [row]=await db`select id from ${db(table)} where id=${recordId} and account_id=${a.id} and project_id=${id}`;
      if(!row)throw new DomainError(404,'record_not_found');
      return {revisions:await db`select revision_id,content,created_at from mw2_private.canon_revisions where account_id=${a.id} and project_id=${id} and record_type=${config.type} and record_id=${recordId} order by created_at desc limit 100`,
        reviews:await db`select * from canon_reviews where account_id=${a.id} and project_id=${id} and record_type=${config.type} and record_id=${recordId} order by created_at desc limit 100`};
    });
    app.post(`/projects/:id/${table}/:recordId/review`,async req => {
      const {id,recordId}=paramsSchema.parse(req.params),input=config.schema.parse(req.body),userId=actor(req);
      return mutate(userId,req.id,`${config.type.toLowerCase()}.review`,req.headers['idempotency-key'],{id,recordId,...input},async(tx,a)=>{
        const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;
        if(!project)throw new DomainError(404,'project_not_found');
        const [active]=await tx`select id from operations where project_id=${id} and account_id=${a} and operation_type='knowledge.analyze' and status in ('queued','running','recovering','publishing') limit 1`;
        if(active)throw new DomainError(409,'canon_analysis_in_progress');
        const [prior]=await tx`select * from ${tx(table)} where id=${recordId} and project_id=${id} and account_id=${a} and revision_id=${input.expected_revision_id} for update`;
        if(!prior)throw new DomainError(409,'revision_conflict_or_unavailable');
        await preserve(tx,config.type,prior);
        let row:postgres.Row|undefined; let affectedDialogueCount=0;
        if(table==='entities') {
          const edit=EntityReviewSchema.parse(input);
          if(edit.dossier){const errors=validateDossier(prior.entity_kind,edit.dossier);if(errors.length)throw new DomainError(422,errors[0]!);}
          [row]=edit.dossier
            ?await tx`update entities set display_name=${edit.display_name},identity_status=${edit.identity_status},summary=${edit.summary},appearance=${edit.appearance},psychology=${edit.psychology},voice=${edit.voice},dossier=${tx.json(edit.dossier as postgres.JSONValue)},canon_origin='review',revision_id=gen_random_uuid() where id=${recordId} returning *`
            :await tx`update entities set display_name=${edit.display_name},identity_status=${edit.identity_status},summary=${edit.summary},appearance=${edit.appearance},psychology=${edit.psychology},voice=${edit.voice},canon_origin='review',revision_id=gen_random_uuid() where id=${recordId} returning *`;
          // Preserve bindings and their old revisions, but require review against the revised identity.
          const dependent=await tx`select * from dialogues where account_id=${a} and project_id=${id} and speaker_entity_id=${recordId} and not candidate for update`;
          for(const line of dependent) {
            await preserve(tx,'Dialogue',line);
            const [updated]=await tx`update dialogues set candidate=true,revision_id=gen_random_uuid() where id=${line.id} returning *`;
            await preserve(tx,'Dialogue',updated!);
            await tx`insert into canon_reviews(account_id,project_id,record_type,record_id,previous_revision_id,revision_id,actor_user_id,reason,changes)
              values(${a},${id},'Dialogue',${line.id},${line.revision_id},${updated!.revision_id},${userId},${'Speaker identity revised: '+edit.reason},${tx.json({candidate:true,speaker_entity_id:recordId})})`;
          }
          affectedDialogueCount=dependent.length;
        } else if(table==='claims') {
          const edit=ClaimReviewSchema.parse(input);
          [row]=await tx`update claims set value=${edit.value},certainty=${edit.certainty},revision_id=gen_random_uuid() where id=${recordId} returning *`;
        } else if(table==='conflicts') {
          const edit=FindingReviewSchema.parse(input),closed=edit.status==='resolved';
          [row]=await tx`update conflicts set kind=${edit.kind},status=${edit.status},resolution=${closed?edit.resolution:null},resolved_by=${closed?userId:null},resolved_at=${closed?new Date():null},revision_id=gen_random_uuid() where id=${recordId} returning *`;
        } else {
          const edit=DialogueReviewSchema.parse(input);
          const [speaker]=edit.speaker_entity_id?await tx`select id,revision_id,identity_status from entities where account_id=${a} and project_id=${id} and id=${edit.speaker_entity_id} and revision_id=${edit.speaker_revision_id} and entity_kind='cast'`:[];
          if(edit.speaker_entity_id&&!speaker)throw new DomainError(422,'dialogue_speaker_invalid');
          if(edit.speaker_kind==='cast'&&speaker?.identity_status!=='established')throw new DomainError(422,'dialogue_speaker_unresolved');
          const [event]=edit.event_id?await tx`select id,revision_id from events where account_id=${a} and project_id=${id} and id=${edit.event_id} and revision_id=${edit.event_revision_id}`:[];
          if(edit.event_id&&!event)throw new DomainError(422,'dialogue_event_invalid');
          const candidate=dialogueNeedsReview({...edit,identity_status:speaker?.identity_status});
          [row]=await tx`update dialogues set speaker_kind=${edit.speaker_kind},speaker_entity_id=${edit.speaker_entity_id},speaker_revision_id=${speaker?.revision_id??null},event_id=${edit.event_id},event_revision_id=${event?.revision_id??null},candidate=${candidate},text=${edit.text},language=${edit.language},delivery_intent=${edit.delivery_intent},origin=${edit.text===prior.text?prior.origin:'authored'},revision_id=gen_random_uuid() where id=${recordId} returning *`;
        }
        await preserve(tx,config.type,row!);
        const {expected_revision_id,reason,...changes}=input;
        await tx`insert into canon_reviews(account_id,project_id,record_type,record_id,previous_revision_id,revision_id,actor_user_id,reason,changes)
          values(${a},${id},${config.type},${recordId},${expected_revision_id},${row!.revision_id},${userId},${reason},${tx.json(changes)})`;
        return {targetId:recordId,result:{record:row,affected_dialogue_count:affectedDialogueCount}};
      });
    });
  }
}
