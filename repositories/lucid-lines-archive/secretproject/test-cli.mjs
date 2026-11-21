/**
 * Quick test: can we spawn `claude --print` with a clean env?
 */
import { spawn } from 'child_process';

// Build clean env (same logic as engine's claude-cli.ts)
const clean = {};
for (const [k, v] of Object.entries(process.env)) {
  if (k === 'CLAUDECODE') continue;
  if (k.startsWith('CLAUDE_')) continue;
  if (k === 'CLAUDE') continue;
  clean[k] = v;
}

console.log('CLAUDECODE in clean env:', 'CLAUDECODE' in clean);
console.log('CLAUDE_ keys remaining:', Object.keys(clean).filter(k => k.startsWith('CLAUDE')));
console.log('Spawning: claude --print --model claude-sonnet-4-6');
console.log('---');

const child = spawn('claude', ['--print', '--model', 'claude-sonnet-4-6'], {
  stdio: ['pipe', 'pipe', 'pipe'],
  shell: true,
  env: clean,
});

let stdout = '';
let stderr = '';

child.stdout.on('data', (d) => {
  stdout += d.toString();
  console.log('[STDOUT]', d.toString().slice(0, 200));
});

child.stderr.on('data', (d) => {
  stderr += d.toString();
  console.log('[STDERR]', d.toString().slice(0, 200));
});

child.on('error', (e) => console.log('[SPAWN ERROR]', e.message));

child.on('close', (code, signal) => {
  console.log('---');
  console.log('Exit code:', code);
  console.log('Signal:', signal);
  console.log('Stdout length:', stdout.length);
  console.log('Stderr length:', stderr.length);
  if (stderr && !stdout) console.log('Full stderr:', stderr);
  process.exit(0);
});

child.stdin.write('Say hello and nothing else');
child.stdin.end();

// Safety timeout
setTimeout(() => {
  console.log('TIMEOUT after 20s');
  child.kill();
  process.exit(1);
}, 20000);
