import { toolStoryAtomContract } from './tool_contract.js';
import { toolStoryAtomPack } from './tool_pack.js';
import { toolStoryAtomUnpackCommit } from './tool_unpack_commit.js';
import { toolStoryAtomAdvanceTime } from './tool_advance_time.js';

/**
 * Story Atom Stage 3: Canonical 4-Tool MCP Server
 * Exposes the living epistemic harness to any LLM agent (CLI, Claude, OpenAI, Local).
 */
export class StoryAtomMcpServer {
  constructor(graphContext) {
    this.graphContext = graphContext;
  }

  /**
   * Returns list of available MCP tool definitions with JSON schemas
   */
  listTools() {
    return [
      {
        name: 'storyatom_contract',
        description: 'Orientation tool: Loads warm L1-L3 World Trunk (Time spine, Genre, Theme, Principles) + compact L4 Signposts in ~300 tokens and active alignment status.',
        inputSchema: {
          type: 'object',
          properties: {}
        }
      },
      {
        name: 'storyatom_pack',
        description: 'Focus & Context Delivery tool: Delivers context for target temporal point with 1,000-token touch diameter + natural overlap, epistemic masking (unknowing vs knowing vs subjective), and active entity nodes.',
        inputSchema: {
          type: 'object',
          properties: {
            time_ref: { type: 'string', description: 'Target Temporal Point ID (e.g. "TP_0001")' },
            epistemic_mode: { type: 'string', enum: ['knowing', 'unknowing', 'subjective'], default: 'knowing' },
            pov_character: { type: 'string', description: 'Optional POV character canonical ID for subjective mode' },
            include_cold_source: { type: 'boolean', default: false, description: 'True to peek at cold storage source pointers' }
          },
          required: ['time_ref']
        }
      },
      {
        name: 'storyatom_unpack_commit',
        description: 'Consolidation & Self-Healing tool: Ingests Channel 2 structured mutations, enforces L2 Invariant Gates, resolves Disjoint-Set Coalescence, and marks beats aligned.',
        inputSchema: {
          type: 'object',
          properties: {
            time_ref: { type: 'string', description: 'Active Temporal Point ID' },
            mutations: {
              type: 'array',
              items: {
                type: 'object',
                properties: {
                  op: { type: 'string', enum: ['mint_or_update', 'deprecate'] },
                  canonical_id: { type: 'string' },
                  category: { type: 'string' },
                  level: { type: 'number' },
                  specificity_rank: { type: 'number' },
                  attributes: { type: 'object' },
                  sub_notes: { type: 'object' }
                },
                required: ['op', 'canonical_id']
              }
            },
            mark_aligned: { type: 'boolean', default: false },
            coalesce_pairs: {
              type: 'array',
              items: {
                type: 'object',
                properties: {
                  source_id: { type: 'string' },
                  target_id: { type: 'string' }
                },
                required: ['source_id', 'target_id']
              }
            }
          },
          required: ['time_ref']
        }
      },
      {
        name: 'storyatom_advance_time',
        description: 'Playhead Progression & Working Memory Pruner: Advances L1 Time cursor, rolls completed beats into L3 Events, and frees active working memory.',
        inputSchema: {
          type: 'object',
          properties: {
            advance_to_tp: { type: 'string', description: 'Target Temporal Point ID to advance cursor to' },
            event_summary: { type: 'string', description: 'Optional narrative summary of completed scene' }
          },
          required: ['advance_to_tp']
        }
      }
    ];
  }

  /**
   * Dispatches tool invocation to internal implementation
   */
  async callTool(name, args = {}) {
    const startTime = Date.now();
    let result;

    switch (name) {
      case 'storyatom_contract':
        result = toolStoryAtomContract(this.graphContext);
        break;
      case 'storyatom_pack':
        result = toolStoryAtomPack(this.graphContext, args);
        break;
      case 'storyatom_unpack_commit':
        result = toolStoryAtomUnpackCommit(this.graphContext, args);
        break;
      case 'storyatom_advance_time':
        result = toolStoryAtomAdvanceTime(this.graphContext, args);
        break;
      default:
        throw new Error(`UNKNOWN_MCP_TOOL: Tool '${name}' is not registered on StoryAtomMcpServer.`);
    }

    const duration = Date.now() - startTime;
    return {
      tool: name,
      latency_ms: duration,
      output: result
    };
  }
}
