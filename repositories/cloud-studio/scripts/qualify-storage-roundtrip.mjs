import assert from 'node:assert/strict';
import {createHash, randomUUID} from 'node:crypto';
import {writeFile} from 'node:fs/promises';
import {createClient} from '@supabase/supabase-js';
import {createSupabaseStorageAssetStore} from '@morpheus/media/v2';

const [projectRef, receiptPath] = process.argv.slice(2);
if (!/^[a-z0-9]{20}$/.test(projectRef ?? '') || !receiptPath) {
  throw new Error('Provide the explicitly approved project reference and a new receipt path.');
}
const origin = new URL(process.env.SUPABASE_URL).origin;
assert.equal(origin, 'https://' + projectRef + '.supabase.co', 'Configured project must match the rehearsal target');
const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
const anonKey = process.env.SUPABASE_ANON_KEY;
assert.ok(serviceKey && anonKey, 'Storage owner and browser role credentials are required');
const store = createSupabaseStorageAssetStore({supabaseUrl: origin, serviceKey});
const client = key => createClient(origin, key, {auth:{persistSession:false, autoRefreshToken:false}});
const bucket = 'morpheus-sources';
const admin = client(serviceKey).storage.from(bucket);
const browser = client(anonKey).storage.from(bucket);
const objectPath = 'plan022-rehearsal/' + randomUUID() + '/restore.txt';
const expected = Buffer.from('Story House restore rehearsal ' + randomUUID(), 'utf8');
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const report = {projectRef, bucket, objectPath, bytes: expected.length, digest: digest(expected), checks: {}, startedAt: new Date().toISOString()};
await writeFile(receiptPath, JSON.stringify(report), {flag:'wx'});
let created = false;
async function appendNew(bytes) {
  const {error} = await admin.upload(objectPath, bytes, {contentType:'text/plain', upsert:false, cacheControl:'0'});
  assert.equal(error?.message, undefined, 'Unable to add the isolated text fixture');
  created = true;
}
async function removeFixture() {
  const {data,error} = await admin.remove([objectPath]);
  assert.equal(error?.message, undefined, 'Fixture removal failed');
  assert.ok(Array.isArray(data) && data.some(row=>row.name===objectPath), 'No removal receipt for the fixture');
  created = false;
}
try {
  await appendNew(expected);
  const backup = (await store.getObject({bucket, objectPath})).bytes;
  report.checks.backup = digest(backup) === report.digest;
  const denied = await browser.download(objectPath);
  report.checks.anonymousReadDenied = Boolean(denied.error && !denied.data);
  await removeFixture();
  const absent = await admin.download(objectPath);
  report.checks.removalObserved = Boolean(absent.error && !absent.data);
  await appendNew(backup);
  const signed = await store.createSignedUrl({bucket, objectPath, expiresInSeconds:60});
  const recovered = await store.fetchSignedObject(signed.signedUrl ?? signed.url ?? signed);
  report.checks.signedRestore = digest(recovered.bytes ?? recovered) === report.digest;
  assert.ok(Object.values(report.checks).every(Boolean), 'Storage rehearsal check failed');
  report.result = 'passed';
} catch(error) {
  report.result = 'failed';
  report.failure = error.code ?? error.name;
  process.exitCode = 1;
} finally {
  try {
    if (created) await removeFixture();
    const missing = await admin.download(objectPath);
    report.cleaned = Boolean(missing.error && !missing.data);
  } catch { report.cleaned = false; }
  if (!report.cleaned) { report.result = 'failed'; process.exitCode = 1; }
  report.finishedAt = new Date().toISOString();
  await writeFile(receiptPath, JSON.stringify(report, null, 2));
  console.log(JSON.stringify({result:report.result, checks:report.checks, cleaned:report.cleaned, failure:report.failure}));
}
