const STATES = new Set(['submitting','name_conflict','unknown','readback_verified','invalid_target','already_present','version_or_kind_mismatch']);
const USER = /^[A-Za-z0-9_-]{1,80}$/;
const PROJECT = /^project_[a-z0-9_]{1,160}$/;
const CONVERSATION = /^conversation_[a-f0-9]{32}$/;
const SAFE_PART = /^[A-Za-z0-9_.:-]{1,200}$/;
const SAFE_TARGET = /^[^\u0000-\u001F\u007F|]{1,200}$/u;
const unavailable = () => Object.assign(new Error('operation_receipt_atomic_unavailable'), { code: 'operation_receipt_atomic_unavailable' });
const clone = value => structuredClone(value);

/** Parse the worker's stable key: project|actor|conversation|turn|action|target identity. */
export function parseOperationScopeKey(key) {
  if (typeof key !== 'string') return null;
  const parts = key.split('|');
  if (parts.length !== 6 || parts.some(part => !part || part.length > 200 || /[\u0000-\u001F\u007F]/u.test(part))) return null;
  const [projectId, actorId, keyConversationId, turnId, action, targetIdentity] = parts;
  const legacyAlias = keyConversationId === `${actorId}:${projectId}`;
  if (!PROJECT.test(projectId) || !USER.test(actorId) || (!legacyAlias && keyConversationId !== 'conversation_legacy' && !CONVERSATION.test(keyConversationId)) || !SAFE_TARGET.test(targetIdentity.trim()) || targetIdentity.trim() !== targetIdentity || !/^[A-Za-z][A-Za-z0-9_]{0,79}$/.test(action)) return null;
  return Object.freeze({
    projectId, actorId,
    conversationId: legacyAlias ? 'conversation_legacy' : keyConversationId,
    receiptConversationId: keyConversationId,
    legacyAlias,
    turnId, action, targetIdentity,
  });
}

function receiptFor(scope, key, receipt) {
  if (!scope || !receipt || typeof receipt !== 'object' || Array.isArray(receipt)) throw unavailable();
  if ((receipt.operation_key != null && receipt.operation_key !== key) || (receipt.project_id != null && receipt.project_id !== scope.projectId) || (receipt.target_identity != null && receipt.target_identity !== scope.targetIdentity) ||
      receipt.project !== scope.projectId || receipt.actor_id !== scope.actorId ||
      receipt.conversation_id !== scope.receiptConversationId || receipt.turn_id !== scope.turnId ||
      receipt.action !== scope.action || !STATES.has(receipt.status) ||
      typeof receipt.fingerprint !== 'string' || !receipt.fingerprint) throw unavailable();
  return {
    ...clone(receipt),
    operation_key: key,
    project_id: scope.projectId,
    target_identity: scope.targetIdentity,
  };
}

function rpcData(result) {
  if (result?.error) throw Object.assign(new Error('operation_receipt_rpc_failed'), { cause: result.error });
  let data = result?.data ?? result;
  if (Array.isArray(data)) {
    if (data.length !== 1) throw unavailable();
    data = data[0];
  }
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw unavailable();
  return data;
}

/**
 * Supabase adapter backed by a unique typed `studio_chat_entries` claim row and
 * SECURITY INVOKER RPCs. Missing RPC support fails closed; it never falls back
 * to an in-memory lock or a parallel receipt table.
 */
export function createSupabaseOperationReceipts({ db } = {}) {
  const call = async (name, args) => {
    if (typeof db?.rpc !== 'function') throw unavailable();
    return rpcData(await db.rpc(name, args));
  };
  const scopeOf = key => {
    const scope = parseOperationScopeKey(key);
    if (!scope) throw unavailable();
    return scope;
  };
  return Object.freeze({
    async claim(key, initial) {
      const scope = scopeOf(key), receipt = receiptFor(scope, key, initial);
      if (receipt.status !== 'submitting') throw unavailable();
      const row = await call('studio_claim_operation_receipt', {
        p_actor_id: scope.actorId, p_project_id: scope.projectId, p_operation_key: key, p_receipt: receipt,
      });
      if (!row || typeof row.claimed !== 'boolean') throw unavailable();
      const verified = row.receipt ? receiptFor(scope, key, row.receipt) : null;
      if (!row.claimed && !verified) throw unavailable();
      return { owner: row.claimed, ...(verified ? { receipt: verified } : {}) };
    },
    async get(key) {
      const scope = scopeOf(key);
      if (typeof db?.select !== 'function') throw unavailable();
      const rows = await db.select('studio_chat_entries', { user_id: scope.actorId, project_id: scope.projectId, conversation_id: scope.conversationId }, { order: [['seq', true]] });
      const found = rows.filter(row => row?.entry?.role === 'system' && row.entry.kind === 'operation_receipt' && row.entry.operation_key === key &&
        row.conversation_id === scope.conversationId &&
        row.entry.actor_id === scope.actorId && row.entry.project_id === scope.projectId &&
        row.entry.conversation_id === scope.receiptConversationId && row.entry.turn_id === scope.turnId &&
        row.entry.action === scope.action && row.entry.target_identity === scope.targetIdentity);
      if (found.length > 1) throw Object.assign(new Error('operation_receipt_claim_not_unique'), { code: 'operation_receipt_claim_not_unique' });
      return found.length ? receiptFor(scope, key, found[0].entry.receipt) : null;
    },
    async put(key, nextReceipt) {
      const scope = scopeOf(key), receipt = receiptFor(scope, key, nextReceipt);
      const row = await call('studio_put_operation_receipt', {
        p_actor_id: scope.actorId, p_project_id: scope.projectId, p_operation_key: key, p_receipt: receipt,
      });
      if (!row || !row.receipt) throw Object.assign(new Error('operation_receipt_scope_or_transition_rejected'), { code: 'operation_receipt_scope_or_transition_rejected' });
      return receiptFor(scope, key, row.receipt);
    },
  });
}

/** File backend has only a process-local promise chain, not a durable cross-process CAS. */
export function createUnavailableOperationReceipts() {
  const fail = async () => { throw unavailable(); };
  return Object.freeze({ claim: fail, get: fail, put: fail });
}




