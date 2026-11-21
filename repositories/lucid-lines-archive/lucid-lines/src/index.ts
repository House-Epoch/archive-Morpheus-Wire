import 'dotenv/config';
import Fastify from 'fastify';
import cors from '@fastify/cors';
import multipart from '@fastify/multipart';
import websocket from '@fastify/websocket';
import fastifyStatic from '@fastify/static';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import postgres from 'postgres';
import { drizzle } from 'drizzle-orm/postgres-js';
import { migrate } from 'drizzle-orm/postgres-js/migrator';

import { authRoutes } from './routes/auth.js';
import { projectRoutes } from './routes/projects.js';
import { sourceRoutes } from './routes/sources.js';
import { pipelineRoutes, pipelineDebugRoutes } from './routes/pipeline.js';
import { entityRoutes } from './routes/entities.js';
import { pointRoutes } from './routes/points.js';
import { chronographRoutes } from './routes/chronograph.js';
import { worldRoutes } from './routes/world.js';
import { imageRoutes } from './routes/images.js';
import { imageStorageRoutes } from './routes/image-storage.js';
import { imageGenRoutes } from './routes/image-gen.js';
import { referenceImageRoutes } from './routes/reference-images.js';
import { beatShotRoutes } from './routes/beat-shots.js';
import { frameCutRoutes } from './routes/frame-cuts.js';
import { actionVideoRoutes } from './routes/action-videos.js';
import { coverageStatsRoutes } from './routes/coverage-stats.js';
import { newsRoutes } from './routes/news.js';
import { dialogueRoutes } from './routes/dialogue.js';
import { chatRoutes } from './routes/chat.js';
import { boardRoutes } from './routes/boards.js';
import { agentContextRoutes } from './routes/agent-context.js';
import { morpheusRoutes } from './routes/morpheus.js';
import { beatRoutes } from './routes/beats.js';
import { entitySubEntryRoutes } from './routes/entity-sub-entries.js';
import { sceneRoutes } from './routes/scenes.js';
import { taggerRoutes } from './routes/tagger.js';
import { threadRoutes } from './routes/threads.js';
import { outlineBlockRoutes } from './routes/outline-blocks.js';
import { contextChainRoutes } from './routes/context-chain.js';
import { projectionRoutes } from './routes/projection.js';
import { startWorkers, shutdownWorkers } from './jobs/queue.js';
import { startBoardWorker, shutdownBoardWorker } from './jobs/board-worker.js';
import { ensureBuckets } from './services/image-storage.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

async function runMigrations() {
  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) {
    console.warn('DATABASE_URL not set, skipping migrations');
    return;
  }
  const migrationClient = postgres(connectionString, { max: 1 });
  const migrationDb = drizzle(migrationClient);
  console.log('Running migrations...');
  await migrate(migrationDb, { migrationsFolder: './drizzle' });
  console.log('Migrations complete.');
  await migrationClient.end();
}

async function main() {
  // await runMigrations(); // Skipping - schema handled by drizzle-kit push

  const app = Fastify({
    bodyLimit: 50 * 1024 * 1024, // 50 MB — large scripts sent as JSON
    logger: {
      level: process.env.LOG_LEVEL || 'info',
      transport:
        process.env.NODE_ENV !== 'production'
          ? { target: 'pino-pretty', options: { colorize: true } }
          : undefined,
    },
  });

  // --- Plugins ---

  const isProduction = process.env.NODE_ENV === 'production';
  let allowedOrigins: string[] | boolean;

  if (process.env.FRONTEND_URL) {
    allowedOrigins = process.env.FRONTEND_URL.split(',').map((u) => u.trim());
  } else if (isProduction) {
    app.log.warn('FRONTEND_URL is not set in production — CORS will block all cross-origin requests');
    allowedOrigins = false;
  } else {
    allowedOrigins = true; // allow all origins in development
  }

  await app.register(cors, {
    origin: allowedOrigins,
    credentials: true,
  });

  await app.register(multipart, {
    limits: {
      fileSize: 50 * 1024 * 1024, // 50 MB
    },
  });

  await app.register(websocket);

  // Optional static assets — tolerate missing dir in slim images
  try {
    const { existsSync } = await import('node:fs');
    const publicRoot = join(__dirname, '..', 'public');
    if (existsSync(publicRoot)) {
      await app.register(fastifyStatic, {
        root: publicRoot,
        prefix: '/public/',
        decorateReply: false,
      });
    } else {
      app.log.warn('Static public directory missing — skipping /public/ mount');
    }
  } catch (err) {
    app.log.warn('Could not mount static public directory: %s', err);
  }

  // --- Health check ---

  app.get('/health', async () => {
    return { status: 'ok', timestamp: new Date().toISOString() };
  });

  // --- Routes ---

  await app.register(authRoutes);
  await app.register(projectRoutes);
  await app.register(sourceRoutes);
  await app.register(pipelineRoutes);
  await app.register(pipelineDebugRoutes);
  await app.register(entityRoutes);
  await app.register(pointRoutes);
  await app.register(chronographRoutes);
  await app.register(worldRoutes);
  await app.register(imageRoutes);
  await app.register(imageStorageRoutes);
  await app.register(imageGenRoutes);
  await app.register(referenceImageRoutes);
  await app.register(beatShotRoutes);
  await app.register(frameCutRoutes);
  await app.register(actionVideoRoutes);
  await app.register(coverageStatsRoutes);
  await app.register(newsRoutes);
  await app.register(dialogueRoutes);
await app.register(chatRoutes);
  await app.register(boardRoutes);
  await app.register(agentContextRoutes);
  await app.register(morpheusRoutes);
  await app.register(beatRoutes);
  await app.register(entitySubEntryRoutes);
  await app.register(sceneRoutes);
  await app.register(taggerRoutes);
  await app.register(threadRoutes);
  await app.register(outlineBlockRoutes);
  await app.register(contextChainRoutes);
  await app.register(projectionRoutes);

  // --- Agent test routes (dev/test only) ---
  if (process.env.NODE_ENV !== 'production') {
    const { agentTestRoutes } = await import('./routes/agent-test.js');
    await app.register(agentTestRoutes);

    const { agentOpsRoutes } = await import('./routes/agent-ops.js');
    await app.register(agentOpsRoutes);
    app.log.info('Agent test routes registered at /agent-test/*');
  }

  // --- Ensure Supabase storage buckets ---

  try {
    await ensureBuckets();
  } catch (err) {
    app.log.warn('Could not initialize Supabase storage buckets: %s', err);
  }

  // --- Start BullMQ workers ---

  try {
    startWorkers();
    startBoardWorker();
  } catch (err) {
    app.log.warn('Could not start BullMQ workers (Redis may be unavailable): %s', err);
  }

  // --- Graceful shutdown ---

  const shutdown = async (signal: string) => {
    app.log.info(`Received ${signal}, shutting down...`);
    await shutdownWorkers();
    await shutdownBoardWorker();
    await app.close();
    process.exit(0);
  };

  process.on('SIGTERM', () => shutdown('SIGTERM'));
  process.on('SIGINT', () => shutdown('SIGINT'));

  // --- Start server ---

  const port = parseInt(process.env.PORT || '3000', 10);
  const host = process.env.HOST || '0.0.0.0';

  try {
    await app.listen({ port, host });
    app.log.info(`Lucid Lines AI backend running on ${host}:${port}`);
  } catch (err) {
    app.log.error(err);
    process.exit(1);
  }
}

main();
