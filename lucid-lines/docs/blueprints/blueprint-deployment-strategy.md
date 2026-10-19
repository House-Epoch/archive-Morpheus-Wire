# Blueprint: Deployment Strategy
**Agent:** 0kode | **Arch ID:** arch-005 | **Phase:** Blueprint | **Date:** 2026-03-16

---

## 1. Overview

Lucid Lines AI deploys on **Railway** using the Nixpacks builder and a declarative `railway.json`. The service is a Node.js 20 TypeScript application containerized via a multi-stage Dockerfile. PostgreSQL and Redis are Railway-managed plugins. Supabase handles file storage externally.

---

## 2. Containerization

### Dockerfile (multi-stage)

```dockerfile
# Stage 1: Builder
FROM node:20-alpine AS builder
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci
COPY tsconfig.json ./
COPY src ./src
RUN npm run build           # tsc → compiles src/ to dist/

# Stage 2: Runtime
FROM node:20-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production
COPY package.json package-lock.json* ./
RUN npm ci --omit=dev && npm cache clean --force
COPY --from=builder /app/dist ./dist
RUN addgroup -g 1001 -S appgroup && adduser -S appuser -u 1001 -G appgroup
USER appuser
EXPOSE 3000
CMD ["node", "dist/index.js"]
```

**Key decisions:**
- Dev dependencies excluded from runtime image (`--omit=dev`)
- Non-root user (`appuser:appgroup`) for container security
- Alpine base minimizes image size
- Builder stage discarded — only compiled `dist/` copied to runtime

### Image Size Estimate

| Layer | Size |
|-------|------|
| node:20-alpine base | ~55 MB |
| Production node_modules | ~120 MB |
| Compiled dist/ | ~2 MB |
| **Total** | **~177 MB** |

---

## 3. Railway Configuration

### `railway.json`

```json
{
  "$schema": "https://railway.com/railway.schema.json",
  "build": {
    "builder": "NIXPACKS",
    "buildCommand": "npm run build"
  },
  "deploy": {
    "startCommand": "npm run start",
    "healthcheckPath": "/health",
    "restartPolicyType": "ON_FAILURE",
    "restartPolicyMaxRetries": 3
  }
}
```

The `NIXPACKS` builder is used for Railway's native CI/CD pipeline. The `Dockerfile` is for local dev/alternative deployment. Either path produces an equivalent runtime.

### Health Check

`GET /health` returns `{ status: "ok", timestamp: "..." }`. Railway uses this for liveness checks. No auth required.

### Service Topology on Railway

```
Railway Project: lucid-lines-ai
├── lucid-lines-api    (Node.js service — this Dockerfile)
│    ├── PORT=3000
│    ├── NODE_ENV=production
│    ├── DATABASE_URL=postgresql://...   (Railway Postgres plugin)
│    ├── REDIS_URL=redis://...           (Railway Redis plugin)
│    ├── JWT_SECRET=...
│    ├── XAI_API_KEY=...
│    ├── SUPABASE_URL=...
│    ├── SUPABASE_SERVICE_ROLE_KEY=...
│    └── REPLICATE_API_TOKEN=...
├── PostgreSQL plugin   (managed, auto-provisioned DATABASE_URL)
└── Redis plugin        (managed, auto-provisioned REDIS_URL — for BullMQ)
```

---

## 4. Environment Configuration

### Variable Tiers

**Infrastructure (Railway-provided):**
- `DATABASE_URL` — injected by Railway Postgres plugin
- `REDIS_URL` — injected by Railway Redis plugin
- `PORT` — injected by Railway (default 3000)

**Secrets (user-provided in Railway dashboard):**
- `JWT_SECRET` — min 32 chars, generate with `openssl rand -hex 32`
- `XAI_API_KEY` — xAI Grok API key
- `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` — Supabase project credentials
- `REPLICATE_API_TOKEN` — Replicate API token for image generation

**Optional:**
- `LOG_LEVEL` — default `info` (production), `debug` (dev)
- `HOST` — default `0.0.0.0`

### Local Development

```bash
# .env (gitignored)
DATABASE_URL=postgresql://localhost:5432/lucidlines_dev
REDIS_URL=redis://localhost:6379
JWT_SECRET=dev-secret-change-me-in-production
XAI_API_KEY=xai-...
SUPABASE_URL=https://...supabase.co
SUPABASE_SERVICE_ROLE_KEY=...
REPLICATE_API_TOKEN=r8_...
NODE_ENV=development
```

```bash
npm run dev     # tsx watch (hot reload)
npm run build   # tsc compile
npm run start   # node dist/index.js (production mode)
```

---

## 5. Database Migrations

### Tooling

- **Drizzle Kit** manages migrations (`drizzle-kit generate`, `drizzle-kit push`)
- Migration SQL files in `drizzle/` (currently 4 migrations: `0000` through `0003`)
- Migration runner at `src/db/migrate.ts` (run via `npm run db:migrate`)

### Migration Strategy

```
drizzle/
├── 0000_chilly_talkback.sql            (initial schema)
├── 0001_add_awaiting_confirmation.sql  (job status enum extension)
├── 0001_grey_synch.sql
├── 0002_melted_roland_deschain.sql
├── 0003_friendly_lady_ursula.sql       (latest)
└── meta/
    ├── _journal.json
    ├── 0000_snapshot.json
    ├── 0001_snapshot.json
    ├── 0002_snapshot.json
    └── 0003_snapshot.json
```

### Deployment Sequence

```
1. Build: npm run build          (tsc compile)
2. Migrate: npm run db:migrate   (run pending migrations against DATABASE_URL)
3. Start: npm run start          (node dist/index.js)
```

**On Railway:** migrations should run as a pre-deploy command or as a Railway job before the main service starts. Recommended `railway.json` addition:

```json
"deploy": {
  "startCommand": "npm run db:migrate && npm run start"
}
```

Drizzle's `migrate()` is idempotent — safe to run on every deploy.

### Rollback

Drizzle does not auto-generate rollback migrations. For rollbacks:
1. Write a reverse migration SQL file manually
2. Run via `src/db/migrate.ts`

Production rollback should be rare — schema changes are additive (new columns nullable, new tables, new enum values).

---

## 6. Scaling Considerations

### v1 Constraints

Railway Hobby/Pro tier is single-instance. This is acceptable for v1 because:
- All bootstrap jobs are background (BullMQ), not blocking HTTP
- PostgreSQL and Redis are managed — no single-server bottleneck there
- PDF extraction is CPU-bound for ~2–3s per file, then done

### Horizontal Scaling (v2)

When multi-instance is needed:

| Concern | Solution |
|---------|---------|
| BullMQ workers | Scale worker instances independently from API instances (separate Railway service or workers:api ratio) |
| Sessions/JWT | Already stateless — JWT is self-contained, no server-side session state |
| File uploads | Uploads write to Supabase storage (not local disk) — safe to scale API horizontally |
| WebSocket progress | Tie WebSocket connections to job IDs polled from Redis/DB — stateless design works |

### Job Queue Scaling

BullMQ concurrency config in `src/jobs/queue.ts`:
- **v1**: `concurrency: 1` per worker — single job at a time per instance
- **v2**: Increase concurrency or add dedicated worker service with higher `concurrency` value (e.g. 4)

For a 10-episode TV package (~600 pages), bootstrap takes ~15–20s. This is acceptable as a background job with progress streaming. No need for queue scaling in v1.

---

## 7. Monitoring

### Logging

Fastify uses **Pino** for structured JSON logging:
- `NODE_ENV=production` → raw JSON to stdout (Railway log drain parses it)
- `NODE_ENV=development` → pino-pretty colored output

Log levels: `info` (default), `debug`, `warn`, `error`. Set via `LOG_LEVEL` env var.

Key log events to watch:
- `BullMQ worker started` / `stopped`
- `Bootstrap job failed: { projectId, stage, error }`
- `LLM call failed: { entityId, stage }` (non-fatal but important to track)
- `Image generation failed: { entityId }` (non-fatal)
- Fastify request logs include method, url, statusCode, responseTime

### Health Check

`GET /health` — returns 200 with timestamp. Railway auto-checks this. Alert on non-200.

### Metrics (v2)

For production monitoring, add:
- **Railway metrics**: CPU, memory, request count built-in
- **PostgreSQL slow query log**: Enable `log_min_duration_statement = 500ms` on Railway Postgres
- **BullMQ metrics**: Monitor queue depth, failed jobs, stalled jobs via BullMQ Board or a custom `/admin/queue-stats` endpoint

### Error Tracking (v2)

Integrate Sentry (`@sentry/node`) for:
- Unhandled exceptions
- LLM call failures with full context
- Bootstrap job failures with stage attribution

---

## 8. Backup & Recovery

### PostgreSQL

Railway Postgres provides:
- **Automatic daily backups** (7-day retention on Hobby, 30-day on Pro)
- **Point-in-time recovery** (Pro tier)

For production: upgrade to Pro tier and verify backup restoration before launch.

### Data Loss Risk Assessment

| Data | Recovery | Risk |
|------|---------|------|
| `users` + `projects` | DB backup | Low — small table, backed up |
| `sources.rawText` | DB backup | Low — source text in DB |
| `points` + `entities` | DB backup + re-bootstrap | Low — regenerable from rawText |
| Entity/cover images | Supabase storage | Medium — Supabase has its own backup policy; confirm retention |
| BullMQ job queue | Redis RDB/AOF | Low — in-flight jobs only; completed jobs logged to `jobs` table |

### Disaster Recovery

Full recovery sequence:
1. Restore PostgreSQL from Railway backup
2. Re-run `npm run db:migrate` (idempotent)
3. Restart service — BullMQ workers reconnect automatically
4. In-flight bootstrap jobs at time of failure: user re-triggers from project dashboard

---

## 9. Security

- All routes (except `/health`, `/auth/*`) require `Authorization: Bearer <JWT>`
- JWT signed with `JWT_SECRET` (env, never in code)
- File uploads limited to 50 MB
- Non-root container user (`appuser`)
- CORS: `origin: true, credentials: true` — tighten to specific frontend origin in production
- `NODE_ENV=production` disables dev/debug routes (`/agent-test/*`)
- No raw SQL — all queries via Drizzle ORM (parameterized, no injection risk)
- Service role key (`SUPABASE_SERVICE_ROLE_KEY`) used only server-side, never exposed to client
