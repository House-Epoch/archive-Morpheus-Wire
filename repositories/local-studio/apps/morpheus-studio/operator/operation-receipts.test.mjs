import test from 'node:test';
import assert from 'node:assert/strict';
import { createSupabaseOperationReceipts, createUnavailableOperationReceipts, parseOperationScopeKey } from './operation-receipts.mjs';

const actor = 'person_7', project = 'project_story', conversation = actor + ':' + project, turn = 'turn-77', action = 'edit_prop', target = 'node_12';
const key = [project, actor, conversation, turn, action, target].join('|');
const receipt = status => ({ fingerprint: 'fp-123', project, actor_id: actor, conversation_id: conversation, turn_id: turn, action, status, node: target });

test('parses all six scope dimensions and rejects incomplete/ambiguous keys', () => {
  assert.deepEqual(parseOperationScopeKey(key), {
    projectId: project, actorId: actor, conversationId: 'conversation_legacy',
    receiptConversationId: conversation, legacyAlias: true, turnId: turn, action, targetIdentity: target,
  });
  assert.equal(parseOperationScopeKey([project,actor,conversation,turn,'create_prop','Misty Lake Hut'].join('|')).targetIdentity,'Misty Lake Hut');
  for (const bad of ['', key + '|extra', key.replace('|node_12',''), key.replace('person_7','other person'), key.replace(conversation, 'second-chat')]) assert.equal(parseOperationScopeKey(bad), null);
});

test('claim maps an atomic database winner and conflict result without changing receipt identity', async () => {
  const calls=[]; const db={ rpc: async (fn,args) => { calls.push({fn,args}); return { data: [{ claimed: true, receipt: args.p_receipt }], error: null }; } };
  const store=createSupabaseOperationReceipts({db});
  const won=await store.claim(key,receipt('submitting'));
  assert.equal(won.owner,true); assert.equal(won.receipt.operation_key,key); assert.equal(won.receipt.target_identity,target);
  db.rpc=async (_fn,args)=>({data:[{claimed:false,receipt:args.p_receipt}],error:null});
  const lost=await store.claim(key,receipt('submitting'));
  assert.equal(lost.owner,false); assert.equal(lost.receipt.actor_id,actor);
  assert.equal(calls[0].fn,'studio_claim_operation_receipt'); assert.equal(calls[0].args.p_actor_id,actor);
});

test('get reads only actor/project chat rows and requires at most one canonical typed claim', async () => {
  const db={select:async (table,where,options)=>{assert.equal(table,'studio_chat_entries');assert.deepEqual(where,{user_id:actor,project_id:project,conversation_id:'conversation_legacy'});assert.deepEqual(options,{order:[['seq',true]]});return [
    {conversation_id:'conversation_legacy',entry:{role:'system',kind:'operation_receipt',operation_key:key,actor_id:actor,project_id:project,conversation_id:conversation,turn_id:turn,action,target_identity:target,status:'submitting',receipt:receipt('submitting')}},
    {entry:{role:'system',kind:'operation_receipt',operation_key:'other',receipt:receipt('unknown')}},
  ];}};
  assert.equal((await createSupabaseOperationReceipts({db}).get(key)).status,'submitting');
});

test('put uses atomic RPC and returns the updated scoped receipt; malformed scope is rejected', async () => {
  let seen; const db={rpc:async(fn,args)=>{seen={fn,args};return {data:{receipt:args.p_receipt},error:null};}};
  const result=await createSupabaseOperationReceipts({db}).put(key,receipt('unknown'));
  assert.equal(result.status,'unknown'); assert.equal(seen.fn,'studio_put_operation_receipt');
  assert.equal(seen.args.p_receipt.target_identity,target);
  await assert.rejects(() => createSupabaseOperationReceipts({db}).put(key,receipt('made_up')),{code:'operation_receipt_atomic_unavailable'});
});

test('missing RPC and file backend fail closed instead of falling back to local memory', async () => {
  const supabase=createSupabaseOperationReceipts({db:{select:async()=>[]}});
  await assert.rejects(() => supabase.claim(key,receipt('submitting')),{code:'operation_receipt_atomic_unavailable'});
  const local=createUnavailableOperationReceipts();
  await assert.rejects(() => local.claim(key,receipt('submitting')),{code:'operation_receipt_atomic_unavailable'});
  await assert.rejects(() => local.get(key),{code:'operation_receipt_atomic_unavailable'});
  await assert.rejects(() => local.put(key,receipt('unknown')),{code:'operation_receipt_atomic_unavailable'});
});



