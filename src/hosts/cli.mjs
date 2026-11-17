#!/usr/bin/env node
import crypto from 'node:crypto';
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';
import postgres from 'postgres';
import { sanitizeTelemetryPayload } from '../observability/trace-and-report.mjs';
import { createRuntimeDispatcher } from './dispatcher.mjs';

function parseArgv(argv) {
  const positionals = [];
  const flags = {};
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token.startsWith('--')) {
      const key = token.slice(2);
      const next = argv[i + 1];
      if (next !== undefined && !next.startsWith('--')) {
        flags[key] = next;
        i += 1;
      } else {
        flags[key] = true;
      }
    } else {
      positionals.push(token);
    }
  }
  return { positionals, flags };
}

function exitCodeForOutcome(outcome) {
  if (outcome === 'applied' || outcome === 'prepared' || outcome === 'unchanged') return 0;
  if (outcome === 'conflict') return 4;
  if (outcome === 'blocked') return 3;
  return 1;
}

function readSecretFromInputs(flags, env = process.env, stdinText = null) {
  if (typeof flags['secret-env'] === 'string') {
    return env[flags['secret-env']] ?? null;
  }
  if (flags['secret-stdin'] && typeof stdinText === 'string') {
    return stdinText.trim();
  }
  if (typeof flags.secret === 'string') {
    return flags.secret;
  }
  if (typeof env.MORPHEUS_BYO_SECRET === 'string') {
    return env.MORPHEUS_BYO_SECRET;
  }
  return null;
}

/**
 * Executes the `morpheus` CLI against the single command dispatcher.
 * Supports `--json` (strict JSON on stdout, diagnostics on stderr).
 */
export async function runCli(argv, {
  dispatcher = null,
  sql = null,
  env = process.env,
  stdinText = null,
  stdout = (line) => process.stdout.write(`${line}\n`),
  stderr = (line) => process.stderr.write(`${line}\n`),
} = {}) {
  const { positionals, flags } = parseArgv(argv);
  const asJson = Boolean(flags.json);
  const ownerAuthId = typeof flags.owner === 'string'
    ? flags.owner
    : (env.MORPHEUS_OWNER_AUTH_ID ?? null);
  const projectId = typeof flags.project === 'string'
    ? flags.project
    : (env.MORPHEUS_PROJECT_ID ?? 'proj_cli_default');
  const requestId = typeof flags['request-id'] === 'string'
    ? flags['request-id']
    : `req_cli_${crypto.randomUUID()}`;

  const activeDispatcher = dispatcher ?? createRuntimeDispatcher({ sql });
  const authContext = {
    ownerAuthId,
    principalId: ownerAuthId,
    ...(typeof flags.project === 'string' ? { projectId } : {}),
  };

  function emit(result, codeOverride = null) {
    const safe = sanitizeTelemetryPayload(result);
    if (asJson) {
      stdout(JSON.stringify(safe));
    } else {
      stdout(JSON.stringify(safe, null, 2));
    }
    return codeOverride ?? exitCodeForOutcome(safe?.outcome ?? 'failed');
  }

  try {
    const [cmd, sub] = positionals;
    if (!cmd) {
      stderr('Usage: morpheus <capabilities|catalog|connections|runs|agent|hooks|command> [options] [--json]');
      return 2;
    }

    let operation = null;
    let payload = {};

    if (cmd === 'capabilities') {
      operation = 'runtime.capabilities';
    } else if (cmd === 'catalog') {
      operation = 'catalog.list';
      payload = { kind: sub ?? 'tools' };
    } else if (cmd === 'connections') {
      if (sub === 'set') {
        operation = 'connections.set';
        const provider = flags.provider;
        const authMode = typeof flags['auth-mode'] === 'string' ? flags['auth-mode'] : null;
        const cliCommandRef = typeof flags['cli-ref'] === 'string' ? flags['cli-ref'] : null;
        const plaintextSecret = readSecretFromInputs(flags, env, stdinText);
        const masterKey = typeof flags['master-key'] === 'string' ? flags['master-key'] : (env.MORPHEUS_VAULT_MASTER_KEY ?? null);
        payload = { provider, authMode, plaintextSecret, cliCommandRef, masterKey };
      } else if (sub === 'list') {
        operation = 'connections.list';
      } else if (sub === 'verify') {
        operation = 'connections.verify';
        const masterKey = typeof flags['master-key'] === 'string' ? flags['master-key'] : (env.MORPHEUS_VAULT_MASTER_KEY ?? null);
        payload = { provider: flags.provider, masterKey };
      } else if (sub === 'remove') {
        operation = 'connections.remove';
        payload = { provider: flags.provider };
      } else {
        stderr('Usage: morpheus connections <set|list|verify|remove> --provider <p> [--owner <uuid>] [--json]');
        return 2;
      }
    } else if (cmd === 'runs') {
      if (sub === 'start') {
        operation = 'run.start';
        payload = { objective: flags.objective ?? 'CLI run', mode: flags.mode ?? 'offline' };
      } else if (sub === 'read') {
        operation = 'run.read';
        payload = { runId: flags.run };
      } else if (sub === 'events') {
        operation = 'run.readEvents';
        payload = { runId: flags.run ?? null, after: Number(flags.after ?? 0), limit: Number(flags.limit ?? 50) };
      } else if (sub === 'resume') {
        operation = 'run.resume';
        payload = { runId: flags.run, role: flags.role ?? 'worker' };
      } else if (sub === 'cancel') {
        operation = 'run.requestCancel';
        payload = { runId: flags.run, reason: flags.reason ?? 'cli_cancel' };
      } else if (sub === 'evaluate') {
        operation = 'run.evaluateCompletion';
        payload = { runId: flags.run };
      } else {
        stderr('Usage: morpheus runs <start|read|events|resume|cancel|evaluate> --project <id> [--run <id>] [--json]');
        return 2;
      }
    } else if (cmd === 'agent') {
      if (sub === 'describe-host') {
        operation = 'agent.describeHost';
      } else if (sub === 'prepare-turn') {
        operation = 'agent.prepareTurn';
        payload = {
          runId: flags.run,
          role: flags.role ?? 'worker',
          objective: flags.objective ?? 'CLI turn',
        };
      } else if (sub === 'checkpoint') {
        operation = 'agent.checkpoint';
        payload = {
          runId: flags.run,
          stepId: flags.step,
          sessionId: flags.session ?? null,
          expectedGeneration: flags.generation ? Number(flags.generation) : null,
        };
      } else {
        stderr('Usage: morpheus agent <describe-host|prepare-turn|checkpoint> [--json]');
        return 2;
      }
    } else if (cmd === 'hooks') {
      if (sub === 'list') {
        operation = 'hooks.list';
      } else if (sub === 'receipt') {
        operation = 'hooks.readReceipt';
        payload = { receiptId: flags.receipt };
      } else {
        stderr('Usage: morpheus hooks <list|receipt> [--json]');
        return 2;
      }
    } else if (cmd === 'command') {
      operation = flags.operation;
      if (typeof flags.input === 'string') {
        payload = JSON.parse(fs.readFileSync(flags.input, 'utf8'));
      } else if (typeof flags.payload === 'string') {
        payload = JSON.parse(flags.payload);
      }
    } else {
      stderr(`Unknown CLI command "${cmd}"`);
      return 2;
    }

    const result = await activeDispatcher.dispatch(
      {
        contract: 'runtime.command/1',
        projectId,
        requestId,
        operation,
        contractVersion: '1.0.0',
        payload,
      },
      authContext,
    );

    if (result.error) {
      stderr(`[morpheus] ${result.error.code}: ${result.error.message}`);
    }
    return emit(result);
  } catch (err) {
    stderr(`[morpheus] cli_error: ${err?.message ?? 'Unexpected error'}`);
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const usePg = Boolean(process.env.MORPHEUS_PG_HOST || process.env.MORPHEUS_PG_PORT);
  const sql = usePg
    ? postgres({
        host: process.env.MORPHEUS_PG_HOST || '127.0.0.1',
        port: Number(process.env.MORPHEUS_PG_PORT || 56322),
        database: process.env.MORPHEUS_PG_DATABASE || 'postgres',
        username: process.env.MORPHEUS_PG_USER || 'postgres',
        password: process.env.PGPASSWORD || 'postgres',
      })
    : null;

  runCli(process.argv.slice(2), { sql })
    .then(async (code) => {
      if (sql) await sql.end();
      process.exitCode = code;
    })
    .catch(async (err) => {
      process.stderr.write(`${err?.message ?? err}\n`);
      if (sql) await sql.end();
      process.exitCode = 1;
    });
}
