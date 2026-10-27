// Sends one chat message to a project; prints the tools used, their results, the reply and the time.
// node --env-file=.env handoff/scripts/try-chat.mjs <project> "<message>"
import { chat, signIn } from './_studio.mjs';

const [project, text] = process.argv.slice(2);
if (!project || !text) { console.error('usage: try-chat.mjs <project> "<message>"'); process.exit(1); }
const token = await signIn();
const r = await chat(token, { project, text });
console.log('status', r.status, 'ms', r.ms);
console.log(r.events.join('\n'));
console.log('--- reply\n' + r.reply);
