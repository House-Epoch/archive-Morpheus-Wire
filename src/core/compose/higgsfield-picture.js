import { providerById } from '../providers.js';
import { assertConnected, chosenProvider } from '../execution/native.js';
import { HIGGSFIELD_IMAGE, higgsfieldGap } from '../execution/routes.js';
import { validateProviderArguments } from '../execution/provider-session.js';
import { PROVIDER_IO, importedId, payloadOf, pollStatuses, receiptJobIds } from '../execution/provider-io.js';

// The direct pictures (generate_style_reference, explore_image and the first pictures fill_rest makes through it) on the person's own
// Higgsfield (owner ruling 2026-11-11: "if Higgsfield is available then that should be used for Nano Banana. And Z-Image."). The provider is
// chosen as for a job (native.js chosenProvider: named, else the account's selection); a chosen Higgsfield that is not connected is refused,
// never swapped. A shape Higgsfield cannot take (routes.js higgsfieldGap) stays on the hosted route (Replicate) and the result says so.
// Inputs go in through media_import_url (a five-minute signed URL), the picture through generate_image, and it is waited for with jobs_wait
// (reads only). Higgsfield's own reason for a refusal or a failed job is passed on in the error's details.reason.
const IO = PROVIDER_IO.higgsfield;
export const PICTURE_POLLS = 30; // jobs_wait waits up to IO.maxWaitSeconds per read: about five minutes in all
const fail = (message, status, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });
const KEPT_HOSTED = ' This picture is made on the hosted route (Replicate, Morpheus Wallet key) instead.';

// { engine: 'higgsfield' | 'replicate', warnings } for one direct picture on a model (NANO or ZIMAGE).
export async function pictureRoute(ctx, { provider, model, aspect_ratio, inputs = 0 }) {
  const chosen = await chosenProvider(ctx, provider);
  if (!chosen) return { engine: 'replicate', warnings: [] };
  if (chosen !== 'higgsfield') return { engine: 'replicate', warnings: [{ code: 'provider_not_supported_kept_hosted', message: 'Morpheus Wire cannot make pictures on ' + chosen + '.' + KEPT_HOSTED }] };
  await assertConnected(ctx, 'higgsfield');
  const gap = higgsfieldGap(model, { aspect_ratio, inputs });
  return gap ? { engine: 'replicate', warnings: [{ code: 'higgsfield_unsupported_kept_hosted', message: gap + KEPT_HOSTED }] } : { engine: 'higgsfield', warnings: [] };
}

const reasonOf = response => {
  const d = payloadOf(response) ?? {};
  const text = (response?.content ?? []).map(c => (c?.type === 'text' ? String(c.text ?? '') : '')).join(' ').trim();
  return ([d.error, d.detail ?? d.message].filter(v => typeof v === 'string' && v).join(': ') || text).slice(0, 200) || null;
};

// ONE picture on the person's Higgsfield: { url, job_id, model, params }. inputUrls: short-lived signed URLs of the input pictures.
export async function higgsfieldPicture(ctx, { model, prompt, aspect_ratio, inputUrls = [] }, { polls = PICTURE_POLLS } = {}) {
  const caps = HIGGSFIELD_IMAGE[model];
  if (!caps) throw fail('native_route_unavailable', 409, { model, reason: higgsfieldGap(model) });
  return ctx.providers.session(providerById('higgsfield'), ctx.owner, async session => {
    const tools = await session.tools();
    const tool = name => tools.find(t => t.name === name) ?? (() => { throw fail('provider_tool_not_found', 404, { tool: name }); })();
    const medias = [];
    for (const url of inputUrls) {
      const args = { url, type: 'image' };
      validateProviderArguments(tool(IO.importTool), args);
      medias.push({ role: 'image_references', value: importedId(await session.call(IO.importTool, args)) });
    }
    const params = { model: caps.id, prompt, ...(aspect_ratio ? { aspect_ratio } : {}), ...(medias.length ? { medias } : {}) };
    validateProviderArguments(tool('generate_image'), { params });
    const receipt = await session.call('generate_image', { params });
    if (receipt?.isError) throw fail('higgsfield_generation_refused', 502, { reason: reasonOf(receipt) });
    const [job_id] = receiptJobIds(receipt);
    if (!job_id) throw fail('provider_receipt_unrecognized', 502);
    tool(IO.pollTool);
    for (let i = 0; i < polls; i++) {
      const [s] = pollStatuses(await session.call(IO.pollTool, { jobs: [{ index: 0, job_id }], timeout_seconds: IO.maxWaitSeconds }), [job_id]);
      if (s.state === 'done' && s.urls.length) return { url: s.urls[0], job_id, model: caps.id, params: { ...params, ...(medias.length ? { medias: medias.length } : {}) } };
      if (s.state === 'done') throw fail('provider_output_missing', 502, { job_id });
      if (s.state === 'failed') throw fail('higgsfield_generation_failed', 502, { job_id, status: s.status, reason: s.error ?? null });
    }
    throw fail('higgsfield_generation_timeout', 504, { job_id });
  });
}
