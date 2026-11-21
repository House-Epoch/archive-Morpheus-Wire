import { randomUUID, createHash } from "node:crypto";
import Fastify from "fastify";
import { createClient } from "@supabase/supabase-js";
import postgres from "postgres";
import { z } from "zod";
import fastifyStatic from "@fastify/static";
import rateLimit from "@fastify/rate-limit";
import { fileURLToPath } from "node:url";
import { existsSync } from "node:fs";
import { DomainError, createMutationService } from "./core.js";
import { registerMcpRoutes } from "./mcp.js";
import { createSourceCommand, createProductionCommand } from "./project-commands.js";
import {registerStoryboardExportRoutes} from "./storyboard-export.js";
import {registerCompositionRoutes} from './composition.js';
import {registerAnimaticRoutes} from './animatic.js';
import {registerOperationControlRoutes} from './operation-controls.js';
import {registerSourceIntakeRoutes} from './source-intake.js';
import {registerComicRoutes} from './comic.js';
import {registerTrainingGovernanceRoutes} from './training-governance.js';
import {registerDeletionPlanRoutes} from './deletion-plans.js';
import { registerKnowledgeRoutes } from "./knowledge.js";
import { registerPlatformRoutes } from './platform.js';
import { registerSpatialRoutes } from './spatial.js';
import { registerStagingRoutes } from './staging.js';
import { registerCoverRoutes } from './cover.js';
import { registerPromotionRoutes } from './promotions.js';
import { signedArtifactUrl } from './media-storage.js';
import { registerAdminRoutes } from './admin.js';
import { registerCommercialRoutes, registerAuthEmailRoutes } from './commercial.js';
import { registerIntentRoutes } from './intent.js';
import { KnowledgeWorker } from "./worker.js";
import {registerReadinessRoutes} from './readiness.js';
import {safeLoggerOptions, safeLogEvent} from './observability.js';
import {
  ProjectCreateSchema as projectInput,
  ProjectUpdateSchema as projectEdit,
  SourceCreateSchema as sourceInput,
  ProductionCreateSchema as productionInput,
  AccountCreateSchema,
} from "@morpheus-wire/contracts";

const keySchema = z.string().min(8).max(200);
const uuid = z.string().uuid();
const digest = (value: string) =>
  createHash("sha256").update(value).digest("hex");

export function buildApp(config: {
  databaseUrl: string;
  supabaseUrl: string;
  publishableKey: string;
  workerEnabled?: boolean;
  publicOrigin?: string;
}) {
  const db = postgres(config.databaseUrl, {
    max: 5,
    idle_timeout: 20,
    connect_timeout: 10,
  });
  const auth = createClient(config.supabaseUrl, config.publishableKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const app = Fastify({
    bodyLimit: 8 * 1024 * 1024,
    genReqId: () => randomUUID(),
    logger: safeLoggerOptions,
    disableRequestLogging: true,
  });
  const worker = config.workerEnabled ? new KnowledgeWorker(db, event => app.log.info(safeLogEvent(event), 'worker')) : null;
  app.addHook("onReady", async () => { worker?.start(); });
  app.addHook("onClose", async () => {
    await worker?.stop();
    await db.end();
  });
  app.register(rateLimit, { max: 120, timeWindow: "1 minute" });
  app.addHook('onResponse', async (request, reply) => {
    if (request.url.startsWith('/api/')) app.log.info({request_id:request.id, method:request.method, route:request.routeOptions.url, status_code:reply.statusCode}, 'api_request');
  });
  app.addHook("onSend", async (request, reply, payload) => {
    reply
      .header("x-request-id", request.id)
      .header("cache-control", "no-store")
      .header("x-content-type-options", "nosniff");
    return payload;
  });
  app.setErrorHandler((error, req, reply) => {
    if (error instanceof z.ZodError)
      return reply
        .code(400)
        .send({
          error: "validation_failed",
          issues: error.issues.map((i) => ({
            path: i.path,
            message: i.message,
          })),
          request_id: req.id,
        });
    if (error instanceof DomainError)
      return reply
        .code(error.status)
        .send({ error: error.code, request_id: req.id });
    if (
      error &&
      typeof error === "object" &&
      "statusCode" in error &&
      error.statusCode === 429
    )
      return reply
        .code(429)
        .send({ error: "rate_limit_exceeded", request_id: req.id });
    req.log.error(
      {
        request_id: req.id,
        error_type: error instanceof Error ? error.name : "unknown",
      },
      "Request failed",
    );
    return reply
      .code(500)
      .send({ error: "internal_error", request_id: req.id });
  });
  app.get("/health", async () => ({ service: "MW2 API", status: "alive" }));
  app.get("/config", async () => ({
    supabase_url: config.supabaseUrl,
    publishable_key: config.publishableKey,
  }));
  const webRoot = fileURLToPath(new URL("../../web/dist/", import.meta.url));
  if (existsSync(webRoot)) app.register(fastifyStatic, { root: webRoot });
  registerReadinessRoutes(app,db,{service:'api',webRoot,requireWeb:process.env.NODE_ENV==='production'});
  registerAuthEmailRoutes(app,db);

  app.register(
    async (secured) => {
      secured.decorateRequest("actorId", "");
      secured.addHook("onRequest", async (req, reply) => {
        const token = req.headers.authorization?.match(/^Bearer (\S+)$/)?.[1];
        if (!token)
          return reply.code(401).send({ error: "authentication_required" });
        const { data, error } = await auth.auth.getUser(token);
        if (error || !data.user || data.user.is_anonymous)
          return reply.code(401).send({ error: "invalid_session" });
        (req as typeof req & { actorId: string }).actorId = data.user.id;
      });
      const actor = (req: unknown) => (req as { actorId: string }).actorId;
      async function account(userId: string) {
        const [row] =
          await db`select id,display_name,status from public.accounts where user_id=${userId}`;
        if (!row) throw new DomainError(404, "account_not_found");
        if (row.status !== "active")
          throw new DomainError(403, "account_unavailable");
        return { id: String(row.id), display_name: String(row.display_name), status: String(row.status) };
      }
      secured.post("/account", async (req) => {
        const input = AccountCreateSchema.parse(req.body);
        const [row] =
          await db`insert into public.accounts(user_id,display_name) values(${actor(req)},${input.display_name}) on conflict(user_id) do nothing returning id`;
        return { account: await account(actor(req)), created: !!row };
      });
      secured.get("/account", async (req) => ({
        account: await account(actor(req)),
      }));
      secured.get("/projects", async (req) => {
        const a = await account(actor(req));
        // The shelf shows each story's current cover (latest generated or uploaded), signed per request.
        const rows = await db`select p.*,(select m.storage_path from public.project_covers c join public.media_artifacts m on m.id=c.artifact_id and m.account_id=c.account_id where c.account_id=p.account_id and c.project_id=p.id order by c.created_at desc limit 1) as cover_path from public.projects p where p.account_id=${a.id} and p.status in ('active','archived') order by p.updated_at desc limit 100`;
        return {
          projects: await Promise.all(rows.map(async row => { const { cover_path, ...project } = row; return { ...project, cover_url: cover_path ? await signedArtifactUrl(cover_path).catch(() => null) : null }; })),
        };
      });
      const mutate=createMutationService(db);
      registerKnowledgeRoutes(secured, { db, actor, account, mutate });
      registerPlatformRoutes(secured, { db, actor, account, mutate });
      registerSpatialRoutes(secured, { db, actor, account, mutate });
      registerStagingRoutes(secured, { db, actor, account, mutate });
      registerCoverRoutes(secured, { db, actor, account, mutate });
      registerPromotionRoutes(secured, { db, actor, account, mutate });
      registerAdminRoutes(secured, { db, actor, account, mutate });
      registerCommercialRoutes(secured, { db, actor, account, mutate });
      registerIntentRoutes(secured, { db, actor, account, mutate });
      registerStoryboardExportRoutes(secured,{db,actor,account,mutate});
      registerCompositionRoutes(secured,{db,actor,account,mutate});
      registerSourceIntakeRoutes(secured,{db,actor,account,mutate});
      registerComicRoutes(secured,{db,actor,account,mutate});
      registerTrainingGovernanceRoutes(secured,{db,actor,account,mutate});
      registerDeletionPlanRoutes(secured,{db,actor,account,mutate});
      registerAnimaticRoutes(secured,{db,actor,account,mutate});
      registerOperationControlRoutes(secured,{db,actor,account,mutate});
    const publicOrigin = config.publicOrigin ?? process.env.PUBLIC_APP_URL ?? (process.env.PORT ? `http://127.0.0.1:${process.env.PORT}` : 'http://127.0.0.1:3000');
    registerMcpRoutes(app,secured,{db,actor,account,mutate},{publicOrigin});
      secured.post("/projects", async (req) => {
        const input = projectInput.parse(req.body);
        return mutate(
          actor(req),
          req.id,
          "project.create",
          req.headers["idempotency-key"],
          input,
          async (tx, a) => {
            const [p] =
              await tx`insert into public.projects(account_id,name,description) values(${a},${input.name},${input.description}) returning *`;
            await tx`insert into mw2_private.project_revisions(revision_id,account_id,project_id,name,description,status) values(${p!.revision_id},${a},${p!.id},${p!.name},${p!.description},${p!.status})`;
            return { targetId: p!.id, result: { project: p } };
          },
        );
      });
      secured.patch("/projects/:id", async (req) => {
        const id = uuid.parse((req.params as { id: string }).id);
        const input = projectEdit.parse(req.body);
        return mutate(
          actor(req),
          req.id,
          "project.update",
          req.headers["idempotency-key"],
          { id, ...input },
          async (tx, a) => {
            const [p] =
              await tx`update public.projects set name=${input.name},description=${input.description},status=${input.status},revision_id=gen_random_uuid(),updated_at=now()
          where id=${id} and account_id=${a} and revision_id=${input.expected_revision_id} and status in ('active','archived') returning *`;
            if (!p)
              throw new DomainError(409, "revision_conflict_or_unavailable");
            await tx`insert into mw2_private.project_revisions(revision_id,account_id,project_id,name,description,status) values(${p.revision_id},${a},${p.id},${p.name},${p.description},${p.status})`;
            return { targetId: p.id, result: { project: p } };
          },
        );
      });
      for (const kind of ["sources", "productions"] as const) {
        secured.get(`/projects/:id/${kind}`, async (req) => {
          const id = uuid.parse((req.params as { id: string }).id);
          const a = await account(actor(req));
          const [p] =
            await db`select id from public.projects where id=${id} and account_id=${a.id} and status in ('active','archived')`;
          if (!p) throw new DomainError(404, "project_not_found");
          return {
            [kind]:
              await db`select * from ${db(kind)} where account_id=${a.id} and project_id=${id} order by created_at desc limit 100`,
          };
        });
      }
      secured.post("/projects/:id/sources", async (req) => {
        const id = uuid.parse((req.params as { id: string }).id);
        const input = sourceInput.parse(req.body);
        return mutate(
          actor(req),
          req.id,
          "source.create",
          req.headers["idempotency-key"],
          { id, ...input },
          (tx,a)=>createSourceCommand(tx,a,id,input),
        );
      });
      secured.post("/projects/:id/productions", async (req) => {
        const id = uuid.parse((req.params as { id: string }).id);
        const input = productionInput.parse(req.body);
        return mutate(
          actor(req),
          req.id,
          "production.create",
          req.headers["idempotency-key"],
          { id, ...input },
          (tx,a)=>createProductionCommand(tx,a,id,input),
        );
      });
      secured.get("/wallet", async (req) => {
        const a = await account(actor(req));
        const [balance] = await db`select
        (select coalesce(sum(amount_millicredits),0)::text from public.ledger_entries where account_id=${a.id}) as balance_millicredits,
        (select coalesce(sum(amount_millicredits),0)::text from public.credit_reservations where account_id=${a.id} and status='held') as held_millicredits`;
        return {
          ...balance,
          purchase_status: "unavailable",
          reason:
            "Stripe test-mode reconciliation and commercial policy are not configured",
        };
      });
    },
    { prefix: "/api" },
  );
  return app;
}
