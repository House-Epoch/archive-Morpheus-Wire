/**
 * test-bootstrap.ts
 * Integration test for the Lucid Lines AI bootstrap pipeline.
 *
 * Flow:
 *   1. Register a test user (random email to avoid conflicts)
 *   2. Create a project
 *   3. Create a source with the Inter/Knotted S1 lore text
 *   4. Trigger bootstrap pipeline
 *   5. Poll job status until completed or failed (max 5 min)
 *   6. Fetch entities and points from the source
 *
 * Usage:
 *   npx tsx test/test-bootstrap.ts
 *   BASE_URL=http://localhost:3000 npx tsx test/test-bootstrap.ts
 *
 * Requirements: Node 18+ (native fetch), tsx or ts-node
 */

import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------
const BASE_URL = process.env.BASE_URL ?? 'http://localhost:3000';
const MAX_POLL_MS = 5 * 60 * 1000; // 5 minutes
const POLL_INTERVAL_MS = 5_000;    // 5 seconds between polls

const __dirname = dirname(fileURLToPath(import.meta.url));
const TEST_CONTENT_PATH = join(__dirname, '..', 'Test Scripts', 'scripts', 'inter-knotted-s1.txt');

// ---------------------------------------------------------------------------
// Logging helpers
// ---------------------------------------------------------------------------
const c = {
  cyan:   (s: string) => `\x1b[36m${s}\x1b[0m`,
  green:  (s: string) => `\x1b[32m${s}\x1b[0m`,
  yellow: (s: string) => `\x1b[33m${s}\x1b[0m`,
  red:    (s: string) => `\x1b[31m${s}\x1b[0m`,
};

function step(label: string) {
  console.log(`\n${c.cyan('==>')} ${label}`);
}

function ok(label: string) {
  console.log(`${c.green('✓')} ${label}`);
}

function info(label: string) {
  console.log(`  ${c.yellow(label)}`);
}

function fail(label: string): never {
  console.error(`${c.red('✗ ERROR:')} ${label}`);
  process.exit(1);
}

// ---------------------------------------------------------------------------
// API helpers
// ---------------------------------------------------------------------------
interface ApiResponse<T = unknown> {
  success: boolean;
  data?: T;
  error?: string;
}

/** POST JSON helper — throws on non-2xx or success:false */
async function post<T>(
  path: string,
  body: unknown,
  token?: string,
): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(body),
  });

  const json = (await res.json()) as ApiResponse<T>;
  if (!json.success) {
    fail(`POST ${path} failed (${res.status}): ${json.error ?? JSON.stringify(json)}`);
  }
  return json.data as T;
}

/** GET helper — throws on non-2xx or success:false */
async function get<T>(path: string, token: string): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });

  const json = (await res.json()) as ApiResponse<T>;
  if (!json.success) {
    fail(`GET ${path} failed (${res.status}): ${json.error ?? JSON.stringify(json)}`);
  }
  return json.data as T;
}

/** Sleep for ms milliseconds */
const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

// ---------------------------------------------------------------------------
// Domain types (minimal — only fields we actually use)
// ---------------------------------------------------------------------------
interface User {
  id: string;
  email: string;
  name?: string;
}

interface AuthResult {
  user: User;
  token: string;
}

interface Project {
  id: string;
  name: string;
  status: string;
}

interface Source {
  id: string;
  name: string;
  format: string;
  tokenCount: number | null;
}

interface Job {
  id: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  errorMessage?: string | null;
  completedAt?: string | null;
}

interface Entity {
  id: string;
  name: string;
  type: string;
}

interface Point {
  id: string;
  ordinal?: number | null;
  title?: string | null;
  label?: string | null;
}

// ---------------------------------------------------------------------------
// Main test flow
// ---------------------------------------------------------------------------
async function run() {
  // -------------------------------------------------------------------------
  // Preflight: verify server is reachable
  // -------------------------------------------------------------------------
  step('Checking server reachability');
  try {
    // /auth/me returns 401 without token — that confirms the server is up
    const probe = await fetch(`${BASE_URL}/auth/me`);
    if (probe.status !== 401 && !probe.ok) {
      fail(`Server responded with unexpected status ${probe.status}. Is it running at ${BASE_URL}?`);
    }
  } catch {
    fail(`Cannot reach ${BASE_URL}. Is the server running? (npm run dev)`);
  }
  ok(`Server reachable at ${BASE_URL}`);

  // -------------------------------------------------------------------------
  // Load test content
  // -------------------------------------------------------------------------
  step('Loading test content');
  let rawText: string;
  try {
    rawText = readFileSync(TEST_CONTENT_PATH, 'utf-8');
  } catch {
    fail(`Test content not found at: ${TEST_CONTENT_PATH}`);
  }
  ok(`Loaded ${rawText.length.toLocaleString()} chars (~${Math.ceil(rawText.length / 4).toLocaleString()} tokens)`);

  // -------------------------------------------------------------------------
  // Step 1: Register a test user
  // -------------------------------------------------------------------------
  step('1/6  Registering test user');
  const timestamp = Date.now();
  const testEmail = `test-bootstrap-${timestamp}@lucidlines.test`;

  const auth = await post<AuthResult>('/auth/register', {
    email: testEmail,
    password: 'testpass123',
    name: 'Bootstrap Test User',
  });

  const { token, user } = auth;
  ok(`Registered ${testEmail} (id: ${user.id})`);
  info(`Token: ${token.slice(0, 40)}...`);

  // -------------------------------------------------------------------------
  // Step 2: Create a project
  // -------------------------------------------------------------------------
  step('2/6  Creating project');
  const project = await post<Project>(
    '/projects',
    { name: 'Inter/Knotted — Test Run', description: 'Bootstrap integration test project' },
    token,
  );
  ok(`Created project "${project.name}" (id: ${project.id})`);

  // -------------------------------------------------------------------------
  // Step 3: Create a source with text content
  // -------------------------------------------------------------------------
  step('3/6  Creating source from Inter/Knotted S1 lore');
  const source = await post<Source>(
    `/projects/${project.id}/sources`,
    {
      name: 'Inter/Knotted — Season 1 Lore',
      format: 'lore',
      rawText,
    },
    token,
  );
  ok(`Created source "${source.name}" (id: ${source.id}, ~${source.tokenCount ?? '?'} tokens)`);

  // -------------------------------------------------------------------------
  // Step 4: Trigger bootstrap pipeline
  // -------------------------------------------------------------------------
  step('4/6  Triggering bootstrap pipeline');
  const job = await post<Job>(`/sources/${source.id}/bootstrap`, {}, token);
  ok(`Job enqueued (id: ${job.id}, initial status: ${job.status})`);

  // -------------------------------------------------------------------------
  // Step 5: Poll job status
  // -------------------------------------------------------------------------
  step('5/6  Polling job status');
  const deadline = Date.now() + MAX_POLL_MS;
  let currentJob: Job = job;
  let pollCount = 0;

  while (true) {
    currentJob = await get<Job>(`/jobs/${currentJob.id}`, token);
    pollCount++;
    info(`[${pollCount}] status: ${currentJob.status}`);

    if (currentJob.status === 'completed') {
      ok('Job completed successfully');
      break;
    }

    if (currentJob.status === 'failed') {
      fail(`Job failed: ${currentJob.errorMessage ?? 'unknown error'}`);
    }

    if (Date.now() >= deadline) {
      fail(`Job did not complete within ${MAX_POLL_MS / 1000}s (last status: ${currentJob.status})`);
    }

    await sleep(POLL_INTERVAL_MS);
  }

  // -------------------------------------------------------------------------
  // Step 6: Fetch entities and points
  // -------------------------------------------------------------------------
  step('6/6  Fetching entities and points');

  const entities = await get<Entity[]>(`/sources/${source.id}/entities`, token);
  ok(`Entities: ${entities.length} found`);
  if (entities.length > 0) {
    console.log('\n  Sample entities (first 5):');
    entities.slice(0, 5).forEach((e) =>
      console.log(`    • ${e.name} [${e.type}]`),
    );
  }

  const points = await get<Point[]>(`/sources/${source.id}/points`, token);
  ok(`Points: ${points.length} found`);
  if (points.length > 0) {
    console.log('\n  Sample points (first 5):');
    points.slice(0, 5).forEach((p) =>
      console.log(`    • [${p.ordinal ?? '?'}] ${p.title ?? p.label ?? '(untitled)'}`),
    );
  }

  // -------------------------------------------------------------------------
  // Summary
  // -------------------------------------------------------------------------
  console.log(`
${c.green('==================================================')}
${c.green('  Bootstrap pipeline integration test PASSED')}
${c.green('==================================================')}

  User ID   : ${user.id}
  Project   : ${project.id}
  Source    : ${source.id}
  Job       : ${currentJob.id}
  Entities  : ${entities.length}
  Points    : ${points.length}
`);
}

run().catch((err: unknown) => {
  console.error(c.red('Unhandled error:'), err);
  process.exit(1);
});
