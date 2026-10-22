import { providerArguments, routeOf } from '../execution/routes.js';

// STYLE TRANSFER (03 §7, 10 GENERATE REFERENCES): when a workspace's media style differs from the core default, its
// references are not regenerated from scratch. Code runs each core reference through an image edit (original as image 1,
// the workspace style reference sheet as image 2) and stores the result as that workspace's style variant. Deterministic;
// counted in the same APPROVE widget (route style_transfer, Nano Banana 2.1, references wave).
export const STYLE_TRANSFER_PROMPT = 'Edit image 1. Keep everything in image 1 exactly the same: the same subject, identity, layout, panels and placement. ' +
  'Change only the look, to the media style of image 2.';

// One prepare_provider_job request per core reference. A cast turnaround sheet is cut at the same lines afterwards, so the
// workspace gets its own styled crops. The wave item key is <node>:style_transfer (required_media slot style_transfer).
export function styleTransferRequests({ project_id, workspace_id, style_ref, references, wave_id = null, idempotency_key }) {
  const route = routeOf('style_transfer');
  const { tool, arguments: args } = providerArguments('style_transfer');
  return references.map(ref => ({
    project_id, workspace_id, route: 'style_transfer', provider: 'higgsfield', tool, prompt: STYLE_TRANSFER_PROMPT, prompt_field: 'params.prompt',
    arguments: args, allow_above_480p: false,
    inputs: [{ role: route.media_role, media_id: ref.media_id }, { role: route.media_role, media_id: style_ref }],
    association: { node: ref.node, role: ref.role || 'reference', slot: 'style_transfer', workspace_id, ...(ref.label ? { label: ref.label } : {}) },
    ...(ref.turnaround ? { dissect: { kind: 'turnaround' } } : {}),
    ...(wave_id ? { wave_id, item_key: ref.node + ':style_transfer' } : {}),
    idempotency_key: idempotency_key + ':' + ref.node,
  }));
}
