import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';
import { CallToolResultSchema } from '@modelcontextprotocol/sdk/types.js';
import { AjvJsonSchemaValidator } from '@modelcontextprotocol/sdk/validation/ajv';
import { createHash } from 'node:crypto';

const fail = message => Object.assign(Error(message), { status: 502 });
const validator = new AjvJsonSchemaValidator();
export const canonical = value => JSON.stringify(value, (_key, item) => item && typeof item === 'object' && !Array.isArray(item)
  ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
export const toolContractHash = tool => createHash('sha256').update(canonical({ name: tool.name, description: tool.description || '', inputSchema: tool.inputSchema })).digest('hex');

// Official transport handles JSON, SSE, sessions and negotiated protocol versions.
// Caller supplies only the provider's fixed resource and its own sealed OAuth grant.
// This routine NEVER retries a tool submission. A lost response must be reconciled.
export async function withProviderSession({ url, token, version, fetchImpl = fetch }, operation) {
  const client = new Client({ name: 'morpheus-cloud-mcp', version }, { capabilities: {} });
  const transport = new StreamableHTTPClientTransport(new URL(url), {
    requestInit: { headers: { authorization: 'Bearer ' + token }, redirect: 'error' },
    fetch: (input, init = {}) => fetchImpl(input, { ...init, redirect: 'error',
      signal: init.signal ? AbortSignal.any([init.signal, AbortSignal.timeout(25000)]) : AbortSignal.timeout(25000) }),
  });
  try {
    await client.connect(transport, { timeout: 10000 });
    return await operation({
      async tools() {
        const result = [], seen = new Set();
        let cursor;
        for (let page = 0; page < 20; page++) {
          const response = await client.listTools(cursor ? { cursor } : {}, { timeout: 10000 });
          result.push(...response.tools);
          if (result.length > 1000) throw fail('provider_catalog_too_large');
          cursor = response.nextCursor;
          if (!cursor) return result;
          if (seen.has(cursor)) throw fail('provider_catalog_invalid');
          seen.add(cursor);
        }
        throw fail('provider_catalog_too_large');
      },
      // tools/call as a plain request: the result is still checked as a tool result, but NOT against the provider's own declared
      // output schema, which client.callTool enforces. Live 2026-10-30 10:30 UTC: Higgsfield's answer carried a property its own
      // output schema does not list, the SDK threw "Structured content does not match the tool's output schema", and the job was
      // dropped. On a submission that would lose a paid job's receipt; Morpheus Wire reads the fields it needs itself.
      call: (name, args) => client.request({ method: 'tools/call', params: { name, arguments: args } }, CallToolResultSchema,
        { timeout: 20000, maxTotalTimeout: 20000, resetTimeoutOnProgress: false }),
    });
  } finally {
    await client.close().catch(() => {});
  }
}
export function validateProviderArguments(tool, args) {
  let verdict;
  try { verdict = validator.getValidator(tool.inputSchema)(args); }
  catch { throw fail('provider_schema_invalid'); }
  if (!verdict.valid) throw Object.assign(Error('provider_arguments_invalid'), { status: 400 });
}
