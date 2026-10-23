import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';
import { AjvJsonSchemaValidator } from '@modelcontextprotocol/sdk/validation/ajv';
import { CallToolResultSchema } from '@modelcontextprotocol/sdk/types.js';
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
      // tools/call without the SDK's client-side output-schema check: the provider's reply is the receipt of a submitted
      // generation even when its structuredContent carries fields its own outputSchema does not list (Higgsfield
      // generate_video did: "data must NOT have additional properties"); throwing there lost a job the provider had accepted.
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
