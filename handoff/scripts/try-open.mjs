// Sends the opening message (the notice a project gets when it opens) and prints the reply.
// node --env-file=.env handoff/scripts/try-open.mjs <project>
import { chat, signIn } from './_studio.mjs';

const project = process.argv[2];
if (!project) { console.error('usage: try-open.mjs <project>'); process.exit(1); }
const token = await signIn();
const r = await chat(token, { project, text: '', notice: { run: 'open-try-' + Date.now().toString(36), step: 'open' } });
console.log('status', r.status, 'ms', r.ms);
console.log(r.events.join('\n'));
console.log('--- reply\n' + r.reply);
