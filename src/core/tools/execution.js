import { z } from 'zod';
import { cancelProviderJob, compileProjectPrompt, executeProviderJob, executionUpdates, prepareProviderJob, providerTools, readProviderJob, recoverProviderJob } from '../execution/jobs.js';
import { EXECUTION_SOURCE } from '../execution/media-style.js';
import { toolContractHash } from '../execution/provider-session.js';

const project = { project_id: z.uuid() };
const job = { ...project, job_id: z.uuid() };
const version = { expected_version: z.number().int().positive() };
const prompt = { ...project, preset: z.string().max(12000).default(''), details: z.string().min(1).max(32000) };
const provider = z.enum(['higgsfield', 'runway']);
const read = { bucket: 'media_drive', scope: ['projects:read', 'media:read'], readOnly: true, render: 'json' };
const write = { bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, render: 'json' };
export const executionTools = [
  { ...read, name: 'compile_media_prompt', title: 'Compile canonical media prompt',
    description: 'Build a prompt from the persisted project style, lane preset and authored details using the Electron resolver. Does not call a generator.',
    input: z.object(prompt).strict(),
    run: async (ctx, p) => { const c = await compileProjectPrompt(ctx, p); return { data: { project_id: p.project_id, path: 'compiled-media-prompt.txt', content: c.prompt, style_prefix: c.style, source: EXECUTION_SOURCE }, render: 'document', summary: 'Compiled the project style, preset and subject in canonical order.' }; } },
  { ...read, name: 'list_provider_tools', title: 'Read connected provider tools', openWorld: true,
    description: 'Read the connected Higgsfield or Runway MCP tool catalog without executing provider tools. Tool schemas are available by exact name.',
    input: z.object({ provider, offset: z.number().int().min(0).default(0), limit: z.number().int().min(1).max(50).default(20) }).strict(),
    run: async (ctx, p) => { const all = await providerTools(ctx, p.provider); const tools = all.slice(p.offset, p.offset + p.limit).map(t => ({ name: t.name, description: t.description, schema_hash: toolContractHash(t) })); return { data: { provider: p.provider, tools, total: all.length, next_offset: p.offset + tools.length < all.length ? p.offset + tools.length : null }, summary: `Read ${tools.length} tools from ${p.provider}; none executed.` }; } },
  { ...read, name: 'get_provider_tool_schema', title: 'Read exact provider input schema', openWorld: true,
    description: 'Read the live input schema for one connected provider tool, in paged text. Use the actual schema, not guessed arguments.',
    input: z.object({ provider, tool: z.string().min(1).max(128), offset: z.number().int().min(0).default(0), length: z.number().int().min(1).max(12000).default(12000) }).strict(),
    run: async (ctx, p) => { const t = (await providerTools(ctx, p.provider)).find(t => t.name === p.tool); if (!t) throw Object.assign(Error('provider_tool_not_found'), { status: 404 });
      const json = JSON.stringify(t.inputSchema); return { data: { path: p.provider + '/' + t.name + '.schema.json', mime_type: 'application/json', provider: p.provider, tool: t.name,
        schema_hash: toolContractHash(t), offset: p.offset, content: json.slice(p.offset, p.offset + p.length), total_characters: json.length,
        next_offset: p.offset + p.length < json.length ? p.offset + p.length : null }, render: 'document', summary: 'Read the live provider schema; no generation submitted.' }; } },
  { ...write, name: 'prepare_provider_job', title: 'Prepare a provider execution request', openWorld: true,
    description: 'Freeze a schema-validated, source-revision-bound media request for review. Resolves the project style (not for speech tools), writes it at prompt_field (dotted for nested fields, params.prompt on Higgsfield) ' +
      'and sets video to 480p standard bitrate when no resolution is given; a higher resolution or high bitrate is refused unless allow_above_480p records that the person asked for it. Does not approve or submit paid work. Approval must arrive through the confirmed browser-session API.',
    input: z.object({ ...prompt, provider, stage: z.enum(['moodboard','references','frames','video']), tool: z.string().min(1).max(128),
      prompt_field: z.string().regex(/^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*){0,3}$/).default('prompt'), arguments: z.record(z.string(), z.unknown()).default({}),
      allow_above_480p: z.boolean().default(false), idempotency_key: z.string().min(8).max(100) }).strict(), run: prepareProviderJob },
  { ...read, name: 'read_provider_job', title: 'Read an execution receipt', widget: true,
    description: 'Read the durable job state. The inspector receives the frozen manifest and raw provider receipt privately in metadata. response_received does not mean an asset is ready.',
    input: z.object(job).strict(), run: readProviderJob },
  { ...write, name: 'execute_provider_job', title: 'Submit an approved provider job once', openWorld: true,
    description: 'Submit one unexpired, creator-approved frozen request. Rechecks source and provider schema. Never resubmits a claimed job; timeout/crash outcomes require reconciliation. Does not complete a production stage.',
    input: z.object({ ...job, ...version }).strict(), run: executeProviderJob },
  { ...write, name: 'cancel_provider_job', title: 'Cancel an unsubmitted request',
    description: 'Cancel only a prepared or approved request. Cannot cancel a provider job already submitted.',
    input: z.object({ ...job, ...version }).strict(), run: cancelProviderJob },
  { ...write, name: 'recover_provider_job', title: 'Recover an expired execution lease',
    description: 'Mark an abandoned dispatch as needing reconciliation after its lease expires. Never reruns it or assumes the provider failed.',
    input: z.object(job).strict(), run: recoverProviderJob },
  { ...read, name: 'get_execution_updates', title: 'Read committed execution updates', widget: true,
    description: 'Owner-scoped replayable events for SDK hydration. Poll with the last applied next_seq; follow has_more. No public stream and no provider submission.',
    input: z.object({ ...project, after_seq: z.number().int().min(0).max(Number.MAX_SAFE_INTEGER).default(0), limit: z.number().int().min(1).max(100).default(50) }).strict(), run: executionUpdates },
];
