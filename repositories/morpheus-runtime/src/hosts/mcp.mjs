import crypto from 'node:crypto';
import { CONTRACT_DEFINITIONS } from '@morpheus/contracts';
import { STORY_OWNER_PAYLOAD_SCHEMAS } from './story-owner-port.mjs';
import { SKILLS_PAYLOAD_SCHEMAS } from './skills-foundry-port.mjs';
import { sanitizeTelemetryPayload } from '../observability/trace-and-report.mjs';
import { OPERATION_CATALOG, OPERATION_BY_NAME, buildToolDescriptors } from './catalog.mjs';

/**
 * Creates an MCP protocol host backed strictly by the single command dispatcher.
 * Exposes `tools/list`, `tools/call`, `resources/list`, `resources/read`, and `prompts/list`.
 */
export function createMcpHost({
  dispatcher,
  authContext = {},
  contextResources = new Map(),
} = {}) {
  const allowed=Array.isArray(authContext.jobScopedTools) ? new Set(authContext.jobScopedTools) : null;
  const toolDescriptors=buildToolDescriptors().filter(tool=>!allowed || allowed.has(tool.toolName));

  function listTools() {
    return toolDescriptors.map((td) => {
      const spec = OPERATION_BY_NAME[td.toolName];
      return {
        name: td.toolName,
        description: td.description ?? `Morpheus operation ${td.toolName} (${spec?.owner ?? 'morpheus-runtime'})`,
        inputSchema: {
          type: 'object',
          properties: {
            projectId: { type: 'string' },
            requestId: { type: 'string' },
            payload: SKILLS_PAYLOAD_SCHEMAS[td.toolName] ?? STORY_OWNER_PAYLOAD_SCHEMAS[td.toolName] ?? (td.toolName.startsWith('media.') ? CONTRACT_DEFINITIONS.find(def => def.contractId === td.inputSchemaRef)?.schema : null) ?? { type: 'object' },
            expectedRevision: { type: 'integer', minimum: 0 },
            readSet: { type: 'array', items: { type: 'object' } },
            limits: { type: 'object' },
          },
          required: ['projectId', 'payload'],
        },
        annotations: {
          readOnlyHint: td.effectClass === 'read',
          destructiveHint: td.toolName === 'connections.remove' || td.toolName === 'run.requestCancel',
          idempotentHint: spec?.idempotencyScope !== 'non_idempotent',
        },
      };
    });
  }

  function listResources() {
    const out = [
      {
        uri: 'morpheus://catalog/operations',
        name: 'Morpheus Operation Catalog',
        mimeType: 'application/json',
      },
    ];
    for (const [uri, entry] of contextResources.entries()) {
      if (!authContext.projectId || entry.projectId === authContext.projectId) {
        out.push({
          uri,
          name: entry.name ?? uri,
          mimeType: 'application/json',
        });
      }
    }
    return out;
  }

  async function readResource(uri, callerAuth = authContext) {
    if (uri === 'morpheus://catalog/operations') {
      return {
        contents: [{ uri, mimeType: 'application/json', text: JSON.stringify(OPERATION_CATALOG) }],
      };
    }
    const entry = contextResources.get(uri);
    if (!entry) {
      throw Object.assign(new Error(`Resource not found: ${uri}`), { code: -32002 });
    }
    if (callerAuth.projectId && entry.projectId && callerAuth.projectId !== entry.projectId) {
      throw Object.assign(new Error('Cross-project resource access denied'), { code: -32003 });
    }
    return {
      contents: [
        {
          uri,
          mimeType: 'application/json',
          text: JSON.stringify(sanitizeTelemetryPayload(entry.data)),
        },
      ],
    };
  }

  async function handleRpcMessage(rpcRequest, callerAuth = authContext) {
    const id = rpcRequest?.id ?? null;
    const method = rpcRequest?.method;
    const params = rpcRequest?.params ?? {};

    try {
      if (method === 'initialize') {
        return {
          jsonrpc: '2.0',
          id,
          result: {
            protocolVersion: '2025-03-26',
            serverInfo: { name: 'morpheus-runtime-mcp', version: '1.0.0' },
            capabilities: {
              tools: { listChanged: false },
              resources: { subscribe: false, listChanged: false },
              prompts: { listChanged: false },
            },
          },
        };
      }

      if (method === 'tools/list') {
        return { jsonrpc: '2.0', id, result: { tools: listTools() } };
      }

      if (method === 'tools/call') {
        const toolName = params.name;
        if (allowed && !allowed.has(toolName)) return {jsonrpc:'2.0',id,error:{code:-32602,message:'Tool is outside this session'}};

        const args = params.arguments ?? {};
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId: args.projectId ?? callerAuth.projectId ?? 'proj_mcp',
            requestId: args.requestId ?? `req_mcp_${crypto.randomUUID()}`,
            operation: toolName,
            contractVersion: '1.0.0',
            payload: args.payload ?? {},
            ...(args.expectedRevision !== undefined ? { expectedRevision: args.expectedRevision } : {}),
            ...(args.readSet !== undefined ? { readSet: args.readSet } : {}),
            ...(args.limits !== undefined ? { limits: args.limits } : {}),
          },
          callerAuth,
        );

        const isError = ['blocked', 'conflict', 'failed', 'uncertain'].includes(result.outcome);
        return {
          jsonrpc: '2.0',
          id,
          result: {
            isError,
            content: [
              {
                type: 'text',
                text: JSON.stringify(sanitizeTelemetryPayload(result)),
              },
            ],
            structuredContent: sanitizeTelemetryPayload(result),
          },
        };
      }

      if (method === 'resources/list') {
        return { jsonrpc: '2.0', id, result: { resources: listResources() } };
      }

      if (method === 'resources/read') {
        const readOut = await readResource(params.uri, callerAuth);
        return { jsonrpc: '2.0', id, result: readOut };
      }

      if (method === 'prompts/list') {
        return { jsonrpc: '2.0', id, result: { prompts: [] } };
      }

      return {
        jsonrpc: '2.0',
        id,
        error: { code: -32601, message: `Method not found: ${method}` },
      };
    } catch (err) {
      return {
        jsonrpc: '2.0',
        id,
        error: { code: err?.code ?? -32603, message: err?.message ?? 'Internal MCP error' },
      };
    }
  }

  return {
    listTools,
    listResources,
    readResource,
    handleRpcMessage,
  };
}
