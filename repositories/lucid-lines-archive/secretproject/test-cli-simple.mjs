import { execSync } from 'child_process';

// Targeted fix: ONLY strip CLAUDECODE, keep everything else (including OAuth token)
const clean = {};
for (const [k, v] of Object.entries(process.env)) {
  if (k === 'CLAUDECODE') continue;  // Only strip the nesting detection flag
  clean[k] = v;
}

console.log('CLAUDECODE stripped:', !('CLAUDECODE' in clean));
console.log('OAUTH token kept:', 'CLAUDE_CODE_OAUTH_TOKEN' in clean);

console.log('\nTest: claude --print with CLAUDECODE stripped, OAuth kept');
try {
  const out = execSync('echo Say hello | claude --print --model claude-sonnet-4-6', {
    encoding: 'utf-8',
    timeout: 30000,
    env: clean,
    shell: true,
  });
  console.log('SUCCESS:', out.trim().slice(0, 300));
} catch (e) {
  console.log('FAIL code:', e.status);
  console.log('STDERR:', (e.stderr || '').slice(0, 300));
  console.log('STDOUT:', (e.stdout || '').slice(0, 300));
}

console.log('DONE');
