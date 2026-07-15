/**
 * Staged compile pipeline contracts (Phase 1).
 * compileSpatialLang() is the orchestrator; each stage has typed I/O documented here.
 *
 * Stages (in order):
 *   decode → parse → expand → timeline → cameras → queries → resources → emit
 */

export const PIPELINE_STAGES = Object.freeze([
  {
    id: 'decode',
    input: ['source:string'],
    output: ['sourceBytes:number', 'sourceText:string'],
    description: 'UTF-8 byte count and NFC source string; reject oversize source.',
  },
  {
    id: 'parse',
    input: ['sourceText'],
    output: ['ast:SpatialLangAst'],
    description: 'Line-oriented parse into AST; syntax errors become MCG1xx.',
  },
  {
    id: 'expand',
    input: ['ast', 'registry', 'profile'],
    output: ['entities', 'primitives', 'labels', 'aliases', 'tombstones', 'ruleManifests', 'worldState'],
    description: 'PCG rules, placements, cast, extras, materials, deltas → live world.',
  },
  {
    id: 'timeline',
    input: ['entities', 'actStatements'],
    output: ['frames'],
    description: 'Frozen act frames with poses and relations.',
  },
  {
    id: 'cameras',
    input: ['entities', 'cameraStatements'],
    output: ['cameras:Shot[]'],
    description: 'K ops + auto macros → eye/look/fov shots.',
  },
  {
    id: 'queries',
    input: ['entities', 'primitives', 'queryStatements'],
    output: ['queryResults'],
    description: 'dist/vis/clr from geometry proxies (ND-009).',
  },
  {
    id: 'resources',
    input: ['sceneArtifacts', 'profile'],
    output: ['resourcePlan'],
    description: 'Low-RAM budget plan; hard-fail MCG401/402 before emit.',
  },
  {
    id: 'emit',
    input: ['all prior'],
    output: ['canonicalSource', 'scene', 'resolutionManifest', 'worldHash', 'diagnostics'],
    description: 'Serialize canonical SpatialLang + Scene IR + manifests.',
  },
]);

/**
 * Run named stages with optional tracing for tests / diagnostics.
 * @param {Array<{id:string, run:(ctx:object)=>void|object}>} stages
 * @param {object} ctx
 * @param {{trace?:boolean}} options
 */
export function runPipeline(stages, ctx, options = {}) {
  const trace = [];
  for (const stage of stages) {
    const t0 = Date.now();
    const result = stage.run(ctx);
    if (result && typeof result === 'object') Object.assign(ctx, result);
    if (options.trace) {
      trace.push({ id: stage.id, ms: Date.now() - t0 });
    }
  }
  if (options.trace) ctx.pipelineTrace = trace;
  return ctx;
}

export function stageIds() {
  return PIPELINE_STAGES.map((s) => s.id);
}
