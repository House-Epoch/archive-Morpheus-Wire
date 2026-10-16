import { asNote, validateNotes } from './envelope.js';

// Every story write on a vault project goes through here: envelopes (or graph_node shapes of a vault kind) become
// story_write nodes, the structural rules run against the stored vault, then one story_write transaction.
// v1.5 projects pass straight through, as before.
const strip = ({ _view, ...rest }) => rest;
const fail = (code, details, status = 400) => Object.assign(Error(code), { status, category: 'invalid_input', details });

export const readVault = async (ctx, project_id) => strip(await ctx.ws.gateway('vault_read', { project_id }));

export async function prepareNotes(ctx, project_id, inputs, { approved = false, update = false } = {}) {
  const vault = await readVault(ctx, project_id);
  const isEnvelope = i => i.id !== undefined || i.kind !== undefined;
  if (vault.skeleton !== 'vault-v1') {
    if (inputs.some(isEnvelope)) throw fail('VAULT_RULE', { reason: 'This project uses the v1.5 graph; write it with cid and type. New projects use the vault.' });
    return { vault, nodes: inputs };
  }
  const stored = new Map(vault.nodes.filter(n => n.scope == null).map(n => [n.cid, n]));
  const nodes = inputs.map(i => {
    // An update names a stored note by cid; it takes its kind from the store.
    const kind = i.kind || i.type || (update ? stored.get(i.cid)?.type : undefined);
    const note = asNote({ ...i, ...(kind ? { type: kind } : {}) });
    if (!note) return i;
    // An update merges fields; do not send a type the update did not name (SQL keeps the stored one).
    if (update) { delete note.fields.level; if (!i.type && !i.kind) delete note.type; }
    return note;
  });
  return { vault, nodes: validateNotes(nodes, vault, { approved, vaultProject: true }) };
}

export async function writeNotes(ctx, project_id, inputs, { idempotency_key, override_locks, approved_by_user, remove = [], require_existing = false } = {}) {
  const { nodes } = await prepareNotes(ctx, project_id, inputs, { approved: approved_by_user === true, update: require_existing });
  return strip(await ctx.ws.gateway('story_write', { project_id, idempotency_key, nodes, ...(remove.length ? { remove } : {}),
    ...(require_existing ? { require_existing: true } : {}), override_locks, approved_by_user }));
}
