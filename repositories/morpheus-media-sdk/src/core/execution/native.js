import { NANO, routeOf, tablePrice } from './routes.js';
import { providerById } from '../providers.js';
import { NATIVE_VIDEO_TOOLS } from './native-higgsfield.js';
import { providerReportedAmount } from './provider-io.js';
import { coded, NATIVE_UNIT, UNIT } from './waves.js';

// NATIVE ROUTES (Nik D-20261031-122). If the person connected a provider, the agent MAY name it; otherwise Morpheus Wire makes the media on
// its OWN routes, server side, with its own keys:
//   images  Replicate (REPLICATE_API_TOKEN): google/nano-banana-2.1 with Google web and image search grounding (replicate-images.js);
//   video   Higgsfield with the server key (HIGGSFIELD_API_KEY, native-higgsfield.js), Seedance.
// Replicate is internal and never a person's connector. ONE function chooses the route (selectRoute), keyed by the route's tool; nothing else
// branches on who pays. A native job is stored as provider 'higgsfield' (the stored provider is a closed set in SQL) and says so in spec.native.

// Replicate takes the Higgsfield-shaped params the pipeline already freezes; this is that tool's contract for a native image job.
export const NATIVE_IMAGE_TOOL = Object.freeze({ name: 'generate_image',
  description: 'Image generation on the Morpheus Wire native route (Nano Banana 2.1 on Replicate, Google web and image search grounding).',
  inputSchema: { type: 'object', required: ['params'], properties: { params: { anyOf: [{ type: 'object', additionalProperties: {}, required: ['model'], properties: {
    model: { type: 'string' }, prompt: { type: 'string' }, aspect_ratio: { type: 'string' }, resolution: { type: 'string' }, thinking_level: { type: 'string' },
    medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } }, { type: 'string' }] } } } });

// engine: which native engine makes this tool; ready(ctx): is its key set; code: the loud error when it is not.
const ENGINES = Object.freeze({
  generate_image: { engine: 'replicate', ready: ctx => Boolean(ctx.replicate), code: 'replicate_not_configured', tools: [NATIVE_IMAGE_TOOL] },
  generate_video: { engine: 'higgsfield', ready: ctx => Boolean(ctx.higgsfield), code: 'higgsfield_key_not_configured', tools: NATIVE_VIDEO_TOOLS },
});
// The stored provider name of every native job: the SQL set is higgsfield | runway, and a native job is never a Runway job.
export const NATIVE_STORED_PROVIDER = 'higgsfield';

export async function isConnected(ctx, provider) {
  const { connections } = await ctx.providers.list(ctx.owner);
  return connections.some(c => c.provider === provider);
}

// THE route choice. provider (optional) is honoured only when the person connected it; otherwise the route's native engine is used.
// Returns { source: 'connected', provider } | { source: 'native', provider, engine, tools }.
export async function selectRoute(ctx, { route, provider }) {
  const r = routeOf(route);
  if (provider) {
    if (!providerById(provider)) throw coded('invalid_request', 400);
    if (await isConnected(ctx, provider)) return { source: 'connected', provider };
  }
  const native = ENGINES[r?.tool];
  if (!native) throw coded('native_route_unavailable', 409, { route, tool: r?.tool ?? null, reason: 'No native engine makes this route; connect a provider that does.' });
  if (!native.ready(ctx)) throw coded(native.code, 503, { route, engine: native.engine });
  // A route that is not a Nano Banana 2.1 image has no Replicate model here: fail early, not at submit.
  if (native.engine === 'replicate' && r.model !== NANO) throw coded('native_route_unavailable', 409, { route, model: r.model, reason: 'The native image route makes Nano Banana 2.1 images only.' });
  return { source: 'native', provider: NATIVE_STORED_PROVIDER, engine: native.engine, tools: native.tools };
}

// The tools a job is prepared and dispatched against: the person's connected catalog, or the native engine's own contract.
export async function toolsOf(ctx, selection, connectedTools) {
  return selection.source === 'native' ? selection.tools : connectedTools(ctx, selection.provider);
}

// What a native job freezes in its spec: who it is made for, on which route and model, and the route-table estimate.
export function nativeSpec(ctx, selection, { route, params, seconds = null }) {
  if (selection.source !== 'native') return null;
  const credits = tablePrice(params, seconds);
  return { engine: selection.engine, credential: 'server', owner: ctx.owner, route, model: params.model ?? null,
    estimate: { credits, unit: selection.engine === 'replicate' ? NATIVE_UNIT : UNIT, source: 'route_table' } };
}

// One engine session shape (tools(), call()) for a job: the person's own provider session, or the native engine. Replicate has no session
// (its submit and polling are replicate-images.js); its tools() is the contract only.
export function withSession(ctx, spec, operation) {
  if (!spec.native) {
    const provider = providerById(spec.provider);
    if (!provider) throw coded('invalid_request', 400);
    return ctx.providers.session(provider, ctx.owner, operation);
  }
  const engine = Object.values(ENGINES).find(e => e.engine === spec.native.engine);
  if (!engine) throw coded('native_route_unavailable', 409, { engine: spec.native.engine });
  if (!engine.ready(ctx)) throw coded(engine.code, 503, { engine: engine.engine });
  if (engine.engine === 'higgsfield') return operation(ctx.higgsfield.session());
  return operation({ tools: async () => engine.tools, call: async () => { throw coded('replicate_has_no_session', 500); } });
}

// The usage record of a native job (no migration): spec.native at prepare; at submit it is also written onto the job's stored response
// (mwcp_execution_jobs.response._meta['mw/usage']) with the provider's own amount when it sent one. Read back by usageOf.
export function usageAtSubmit(ctx, job, response) {
  if (!job.spec.native) return response;
  const usage = { ...job.spec.native, native: true, provider_reported_amount: providerReportedAmount(response), submitted_at: new Date().toISOString() };
  return { ...response, _meta: { ...(response?._meta ?? {}), 'mw/usage': usage } };
}
export const usageOf = job => (job.spec?.native
  ? { ...job.spec.native, native: true, provider_reported_amount: job.response?._meta?.['mw/usage']?.provider_reported_amount ?? providerReportedAmount(job.response), submitted_at: job.response?._meta?.['mw/usage']?.submitted_at ?? null }
  : null);
