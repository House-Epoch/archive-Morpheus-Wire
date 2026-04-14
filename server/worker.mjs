import http from 'node:http';
import { env, assertServerEnv } from './env.mjs';
import { syncBootstrapSuperAdmins } from './access.mjs';
import {
  claimJobs,
  JOB_TYPES,
  markJobCompleted,
  markJobFailed,
  pruneOperationalData,
  requeueStaleJobs,
} from './jobs.mjs';
import { supabaseAdmin } from './supabase.mjs';

assertServerEnv();

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function processContactRequestJob(job) {
  const requestId = job.payload?.contactRequestId;
  if (!requestId) {
    throw new Error('contactRequestId missing from contact request job payload.');
  }

  const { error } = await supabaseAdmin
    .from('contact_requests')
    .update({ status: 'queued_for_review' })
    .eq('id', requestId)
    .eq('status', 'new');

  if (error) {
    throw new Error(error.message);
  }

  return { contactRequestId: requestId, status: 'queued_for_review' };
}

async function processBetaSignupJob(job) {
  const signupId = job.payload?.betaSignupId;
  if (!signupId) {
    throw new Error('betaSignupId missing from beta signup job payload.');
  }

  const { error } = await supabaseAdmin
    .from('beta_signups')
    .update({ status: 'queued_for_review' })
    .eq('id', signupId)
    .eq('status', 'new');

  if (error) {
    throw new Error(error.message);
  }

  return { betaSignupId: signupId, status: 'queued_for_review' };
}

async function processJob(job) {
  switch (job.jobType) {
    case JOB_TYPES.contactRequestCreated:
      return processContactRequestJob(job);
    case JOB_TYPES.betaSignupCreated:
      return processBetaSignupJob(job);
    default:
      throw new Error(`Unsupported job type: ${job.jobType}`);
  }
}

export async function runWorkerCycle() {
  await requeueStaleJobs();
  const jobs = await claimJobs();

  for (const job of jobs) {
    try {
      const result = await processJob(job);
      await markJobCompleted(job.id, result);
      console.log(`[worker] completed ${job.jobType} ${job.id}`);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      await markJobFailed(job, message);
      console.error(`[worker] failed ${job.jobType} ${job.id}: ${message}`);
    }
  }

  return jobs.length;
}

function startHealthServer() {
  const server = http.createServer((request, response) => {
    if (request.url === '/api/health') {
      response.writeHead(200, { 'Content-Type': 'application/json' });
      response.end(JSON.stringify({ ok: true, mode: 'worker', worker: env.workerName }));
      return;
    }

    response.writeHead(404, { 'Content-Type': 'application/json' });
    response.end(JSON.stringify({ error: 'Not found' }));
  });

  server.listen(env.port, () => {
    console.log(`Morpheuse Wire worker health endpoint listening on port ${env.port}`);
  });

  return server;
}

export async function startWorkerLoop() {
  let shouldStop = false;
  let cycleCount = 0;

  const handleSignal = () => {
    shouldStop = true;
  };

  process.on('SIGTERM', handleSignal);
  process.on('SIGINT', handleSignal);

  while (!shouldStop) {
    const claimedCount = await runWorkerCycle();
    cycleCount += 1;

    if (cycleCount % Math.max(1, env.workerPruneEveryCycles) === 0) {
      try {
        await pruneOperationalData();
      } catch (error) {
        console.error('[worker] prune failed:', error);
      }
    }

    await sleep(claimedCount > 0 ? 250 : env.workerPollIntervalMs);
  }
}

export async function startWorker() {
  await syncBootstrapSuperAdmins();
  const healthServer = startHealthServer();
  try {
    await startWorkerLoop();
  } finally {
    healthServer.close();
  }
}

if (process.argv.includes('--once')) {
  await syncBootstrapSuperAdmins();
  await runWorkerCycle();
} else if (process.argv[1]?.endsWith('worker.mjs')) {
  await startWorker();
}
