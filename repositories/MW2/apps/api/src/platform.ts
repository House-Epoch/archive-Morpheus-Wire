import { randomUUID } from 'node:crypto';
import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import {
  AccountSettingsUpdateSchema, ConsentDecisionSchema, LegalAcceptanceInputSchema,
  LibraryImportSchema, LibrarySaveSchema, hasPlatformPermission,
  type PlatformRole,
} from '@morpheus-wire/contracts';
import { DomainError, type ApiContext } from './core.js';
import {mailTransportAvailable,mailTransportStatus} from './notifications.js';

const uuid = z.string().uuid();
const paramId = (params: unknown) => uuid.parse((params as { id: string }).id);
const money = (value: unknown) => String(value ?? '0');

export function registerPlatformRoutes(app: FastifyInstance, context: ApiContext) {
  const { db, actor, account, mutate } = context;
  async function roles(accountId: string): Promise<PlatformRole[]> {
    const rows = await db`select role from public.account_roles where account_id=${accountId}`;
    return [...new Set<PlatformRole>(['member', ...rows.map(r => r.role as PlatformRole)])];
  }
  app.get('/account/settings', async req => {
    const a = await account(actor(req));
    const [settings] = await db`select id,display_name,status,revision_id,preferences,created_at,updated_at from public.accounts where id=${a.id}`;
    const r = await roles(a.id);
    return { settings, roles: r, permissions: { admin: hasPlatformPermission(r,'admin'), operations: hasPlatformPermission(r,'operations'), promotions: hasPlatformPermission(r,'promotions'), super_admin: r.includes('super_admin') }, mail_transport: mailTransportStatus() };
  });
  app.patch('/account/settings', async req => {
    const input = AccountSettingsUpdateSchema.parse(req.body);
    return mutate(actor(req),req.id,'account.settings.update',req.headers['idempotency-key'],input,async(tx,a) => {
      const notifications={...input.preferences.notifications,email_enabled:mailTransportAvailable()?input.preferences.notifications.email_enabled:false};
      const preferences={...input.preferences,notifications};
      const [settings] = await tx`update public.accounts set display_name=${input.display_name},preferences=${tx.json(preferences)},revision_id=gen_random_uuid(),updated_at=now() where id=${a} and revision_id=${input.expected_revision_id} returning id,display_name,status,revision_id,preferences,created_at,updated_at`;
      if (!settings) throw new DomainError(409,'revision_conflict');
      return { targetId:a,result:{settings} };
    });
  });
  app.get('/account/legal', async req => {
    const a = await account(actor(req));
    const documents = await db`select d.*,exists(select 1 from public.legal_acceptances a where a.document_id=d.id and a.account_id=${a.id} and a.content_hash=d.content_hash) as accepted from (select distinct on(kind) * from public.legal_documents where status='published' and effective_at<=now() order by kind,effective_at desc,created_at desc,id desc) d order by d.effective_at desc`;
    const consents = await db`select distinct on(purpose) id,purpose,decision,document_id,created_at from public.consent_events where account_id=${a.id} order by purpose,created_at desc,id desc`;
    return { documents, consents, required_acceptance: documents.filter(d => d.required && !d.accepted).map(d => d.id), policy_status: documents.length ? 'published' : 'awaiting_approved_documents' };
  });
  app.post('/account/legal/accept', async req => {
    const input = LegalAcceptanceInputSchema.parse(req.body);
    return mutate(actor(req),req.id,'legal.accept',req.headers['idempotency-key'],input,async(tx,a) => {
      const [document] = await tx`select id,content_hash from public.legal_documents where id=${input.document_id} and status='published' and effective_at<=now() for share`;
      if (!document) throw new DomainError(404,'published_document_not_found');
      if (document.content_hash !== input.content_hash) throw new DomainError(409,'legal_document_changed');
      await tx`insert into public.legal_acceptances(account_id,document_id,content_hash,actor_user_id,request_id) values(${a},${document.id},${document.content_hash},${actor(req)},${req.id}) on conflict(account_id,document_id) do nothing`;
      return { targetId:document.id,result:{accepted:true,document_id:document.id} };
    });
  });
  app.post('/account/consents', async req => {
    const input = ConsentDecisionSchema.parse(req.body);
    return mutate(actor(req),req.id,'consent.decide',req.headers['idempotency-key'],input,async(tx,a) => {
      if (input.decision === 'granted') {
        const [document] = await tx`select id from public.legal_documents where id=${input.document_id!} and id=(select id from public.legal_documents where kind=${input.purpose} and required=false and status='published' and effective_at<=now() order by effective_at desc,created_at desc,id desc limit 1) for share`;
        if (!document) throw new DomainError(409,'purpose_notice_unavailable');
      }
      const [consent] = await tx`insert into public.consent_events(account_id,purpose,decision,document_id,actor_user_id,request_id) values(${a},${input.purpose},${input.decision},${input.document_id??null},${actor(req)},${req.id}) returning *`;
      return { targetId:consent!.id,result:{consent} };
    });
  });
  app.get('/library', async req => {
    const a = await account(actor(req));
    return { resources:await db`select * from public.library_resources where account_id=${a.id} order by created_at desc limit 200` };
  });
  app.post('/library', async req => {
    const input = LibrarySaveSchema.parse(req.body);
    return mutate(actor(req),req.id,'library.save',req.headers['idempotency-key'],input,async(tx,a) => {
      const [entity] = await tx`select e.* from public.entities e join public.projects p on p.id=e.project_id and p.account_id=e.account_id where e.id=${input.entity_id} and e.project_id=${input.project_id} and e.account_id=${a} and p.status in('active','archived') for share of e`;
      if (!entity) throw new DomainError(404,'entity_not_found');
      if (entity.revision_id !== input.expected_revision_id) throw new DomainError(409,'revision_conflict');
      const descriptive = {aliases:entity.aliases,summary:entity.summary,appearance:entity.appearance,voice:entity.voice};
      const [resource] = await tx`insert into public.library_resources(account_id,entity_kind,display_name,descriptive_fields,rights_note,source_project_id,source_entity_id,source_revision_id) values(${a},${entity.entity_kind},${entity.display_name},${tx.json(descriptive)},${input.rights_note},${input.project_id},${entity.id},${entity.revision_id}) returning *`;
      return { targetId:resource!.id,result:{resource} };
    });
  });
  app.post('/projects/:id/library-imports', async req => {
    const projectId = paramId(req.params);
    const input = LibraryImportSchema.parse(req.body);
    return mutate(actor(req),req.id,'library.import',req.headers['idempotency-key'],{project_id:projectId,...input},async(tx,a) => {
      const [project] = await tx`select id from public.projects where account_id=${a} and id=${projectId} and status='active' for update`;
      if (!project) throw new DomainError(404,'project_not_found');
      const [resource] = await tx`select * from public.library_resources where account_id=${a} and id=${input.resource_id} and revision_id=${input.expected_revision_id}`;
      if (!resource) throw new DomainError(409,'library_revision_unavailable');
      const fields = resource.descriptive_fields as Record<string,unknown>;
      const copy = (key:'summary'|'appearance'|'voice') => input.fields.includes(key) ? String(fields[key]??'') : '';
      const aliases = input.fields.includes('aliases') && Array.isArray(fields.aliases) ? fields.aliases.map(String) : [];
      const entityId = randomUUID();
      const [entity] = await tx`insert into public.entities(id,account_id,project_id,entity_kind,tag,display_name,aliases,summary,appearance,voice,psychology,evidence,knowledge_run_id,library_resource_id,library_revision_id) values(${entityId},${a},${projectId},${resource.entity_kind},${`library_${entityId.replaceAll('-','')}`},${input.display_name},${aliases},${copy('summary')},${copy('appearance')},${copy('voice')},'','[]',null,${resource.id},${resource.revision_id}) returning *`;
      await tx`insert into public.library_imports(account_id,resource_id,resource_revision_id,project_id,entity_id,selected_fields,mode) values(${a},${resource.id},${resource.revision_id},${projectId},${entityId},${input.fields},${input.mode??'fork'})`;
      await tx`insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content) values(${entity!.revision_id},${a},${projectId},'Entity',${entityId},${tx.json(entity as postgres.JSONValue)})`;
      return { targetId:entityId,result:{entity} };
    });
  });
  app.get('/wallet/activity', async req => {
    const a = await account(actor(req));
    const [balance] = await db`select (select coalesce(sum(amount_millicredits),0)::text from public.ledger_entries where account_id=${a.id}) as balance,(select coalesce(sum(amount_millicredits),0)::text from public.credit_reservations where account_id=${a.id} and status='held') as held`;
    const entries = await db`select id,amount_millicredits::text,basis,business_event_id,created_at from public.ledger_entries where account_id=${a.id} order by created_at desc limit 100`;
    const reservations = await db`select r.id,r.operation_id,r.amount_millicredits::text,r.status,r.created_at,o.operation_type from public.credit_reservations r join public.operations o on o.id=r.operation_id where r.account_id=${a.id} order by r.created_at desc limit 100`;
    const usage = await db`select c.id,c.operation_id,c.provider,c.model,c.stage,c.status,c.actual_cost_usd::text,c.estimated_cost_usd::text,c.usage,c.created_at from mw2_private.provider_calls c where c.account_id=${a.id} order by c.created_at desc limit 100`;
    return { balance_millicredits:money(balance?.balance),held_millicredits:money(balance?.held),available_millicredits:(BigInt(money(balance?.balance))-BigInt(money(balance?.held))).toString(),entries,reservations,usage,billing:{status:'unavailable',reason:'Stripe reconciliation and commercial policies require configuration. No subscription or credit allocation is inferred.'} };
  });
  app.get('/updates', async req => {
    const a=await account(actor(req));
    return { updates:await db`select u.id,u.title,u.body,u.published_at,u.audience,r.read_at from public.product_updates u left join public.product_update_reads r on r.update_id=u.id and r.account_id=${a.id} where u.status='published' and u.published_at<=now() and (
      coalesce(u.audience,'all') in('all','members')
      or (u.audience='promoters' and exists(select 1 from public.account_roles ar where ar.account_id=${a.id} and ar.role in('promoter','admin','super_admin')))
      or (u.audience='staff' and exists(select 1 from public.account_roles ar where ar.account_id=${a.id} and ar.role in('admin','super_admin','it')))
    ) order by u.published_at desc limit 50` };
  });
  app.post('/updates/:id/read',async req=>{
    const id=paramId(req.params);
    return mutate(actor(req),req.id,'notification.update.read',req.headers['idempotency-key'],{update_id:id},async(tx,a)=>{
      const [update]=await tx`select id from public.product_updates where id=${id} and status='published' and published_at<=now()`;
      if(!update)throw new DomainError(404,'published_update_not_found');
      const [receipt]=await tx`insert into public.product_update_reads(account_id,update_id) values(${a},${id}) on conflict(account_id,update_id) do update set read_at=public.product_update_reads.read_at returning *`;
      await tx`update public.notifications set read_at=coalesce(read_at,now()) where account_id=${a} and update_id=${id}`;
      return {targetId:id,result:{receipt}};
    });
  });
  app.get('/admin/overview', async req => {
    const a = await account(actor(req));
    if (!hasPlatformPermission(await roles(a.id),'admin')) throw new DomainError(403,'admin_permission_required');
    const [summary] = await db`select (select count(*)::int from public.accounts) as accounts,(select count(*)::int from public.projects where status='active') as active_projects,(select coalesce(sum(amount_millicredits),0)::text from public.ledger_entries) as ledger_balance_millicredits,(select coalesce(sum(actual_cost_usd),0)::text from mw2_private.provider_calls) as recorded_provider_cost_usd`;
    const operations = await db`select status,count(*)::int as count from public.operations group by status order by status`;
    const workers = await db`select worker_id,seen_at,current_job_id,(seen_at>now()-interval '90 seconds') as recently_seen from mw2_private.worker_heartbeats order by seen_at desc`;
    const costs = await db`select date_trunc('day',created_at)::date as day,provider,sum(actual_cost_usd)::text as recorded_cost_usd,count(*)::int as calls,count(*) filter(where actual_cost_usd is null)::int as unsettled_calls from mw2_private.provider_calls where created_at>now()-interval '30 days' group by 1,2 order by 1,2`;
    return {summary,operations,workers,costs,financial_scope:'Recorded provider costs and internal ledger only; infrastructure costs and Stripe revenue are not reconciled.'};
  });
}
