import {test} from 'node:test';
import assert from 'node:assert/strict';
import {verifyReferenceGit} from '../scripts/verify-reference-git.mjs';
test('all 323 reference snapshots retain exact bytes through Git filters with autocrlf forced',async()=>{assert.equal((await verifyReferenceGit()).verified,323);});
