import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {verifyReferenceGit} from '../scripts/verify-reference-git.mjs';
test('every pinned reference snapshot retains exact bytes through Git filters with autocrlf forced',async()=>{const {files}=JSON.parse(await readFile('reference/manifest.json','utf8'));assert.equal((await verifyReferenceGit()).verified,files.length);});
