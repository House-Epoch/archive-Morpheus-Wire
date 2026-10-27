// Downloads one sketch image (an ex_ id from a fill_fields explore result) so it can be checked.
// node --env-file=.env handoff/scripts/get-explore.mjs <ex_id> <out.png>
import { writeFileSync } from 'node:fs';
import { API, signIn } from './_studio.mjs';

const [id, out = id + '.png'] = process.argv.slice(2);
if (!id) { console.error('usage: get-explore.mjs <ex_id> [out.png]'); process.exit(1); }
const token = await signIn();
const res = await fetch(API + '/explore/' + encodeURIComponent(id), { headers: { Authorization: 'Bearer ' + token } });
const buf = Buffer.from(await res.arrayBuffer());
if (!res.ok) { console.error('HTTP', res.status, buf.toString('utf8').slice(0, 200)); process.exit(1); }
writeFileSync(out, buf);
console.log(res.status, res.headers.get('content-type'), buf.length, 'bytes ->', out);
