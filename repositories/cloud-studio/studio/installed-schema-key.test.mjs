import test from 'node:test';
import assert from 'node:assert/strict';
import {checkOwnerSchema} from './installed-release.mjs';

function runtimeCatalog(cursorKey) {
  return (statement) => {
    if (!statement.raw) return statement;
    if (statement.join('').includes('pg_catalog.pg_constraint')) return [{columns: cursorKey}];
    return [
      {table_name:'policy_snapshots', column_name:'snapshot_id', type:'text', nullable:false},
      {table_name:'outbox_delivery_cursors', column_name:'project_id', type:'text', nullable:false},
    ];
  };
}

test('Studio checks the scope of the Runtime outbox key before admitting traffic', async () => {
  await assert.rejects(checkOwnerSchema('runtime', runtimeCatalog('consumer_name,producer_domain')), /migration 0008/);
  await checkOwnerSchema('runtime', runtimeCatalog('owner_auth_id,project_id,consumer_name,producer_domain'));
});
