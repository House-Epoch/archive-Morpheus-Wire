const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');
const { runJsonProcess, stopAllProcesses, verifiedWorkspace, registerVerifiedProject, containedProjectFile, localMediaFile } = require('./local-projects.cjs');

function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-local-preservation-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return root;
}
function inspected(root, id = 'existing-project-id') {
  return { outcome: 'ok', path: root, identity: { projectId: id, legacyProjectId: 'sw_lg_' + id },
    display: { name: 'Existing title' } };
}

test('canonical identity and separate URL aliases survive reopen', t => {
  const root = fixture(t);
  const registry = new Map();
  const record = inspected(root);
  registerVerifiedProject(registry, record);
  registerVerifiedProject(registry, record);
  assert.equal(registry.get(record.identity.projectId), fs.realpathSync(root));
  assert.equal(registry.get(record.identity.legacyProjectId), fs.realpathSync(root));
  assert.equal(registry.get(path.basename(root)), fs.realpathSync(root));
  const result = verifiedWorkspace(record, { project: { id: record.identity.projectId, progress: 17, status: 'draft' } });
  assert.equal(result.project.id, record.identity.projectId);
  assert.equal(result.project.progress, 17);
  assert.equal(result.project.name, 'Existing title');
});

test('colliding IDs or media aliases reject before any registry mutation', t => {
  const base = fixture(t);
  const a = path.join(base, 'a', 'same-name'), b = path.join(base, 'b', 'same-name');
  fs.mkdirSync(a, { recursive: true }); fs.mkdirSync(b, { recursive: true });
  const registry = new Map();
  registerVerifiedProject(registry, inspected(a, 'project-a'));
  const before = [...registry];
  assert.throws(() => registerVerifiedProject(registry, inspected(b, 'project-b')), /already uses/);
  assert.deepEqual([...registry], before);
  assert.equal(registry.has('project-b'), false);
  assert.throws(() => registerVerifiedProject(registry, { outcome: 'invalid', path: b }));
});

test('workspace identity disagreement cannot replace an inspected identity', t => {
  const root = fixture(t);
  assert.throws(() => verifiedWorkspace(inspected(root), { project: { id: 'another-project' } }), /identity/);
  assert.throws(() => verifiedWorkspace(inspected(root), null), /identity/);
});

test('media requests resolve only regular contained files', t => {
  const root = fixture(t);
  fs.mkdirSync(path.join(root, 'media'));
  const image = path.join(root, 'media', 'frame one.png');
  fs.writeFileSync(image, 'fixture');
  const registry = new Map();
  registerVerifiedProject(registry, inspected(root));
  assert.equal(localMediaFile(registry, 'https://app.morpheuswire.io/api/projects/existing-project-id/file/media/frame%20one.png'), fs.realpathSync(image));
  for (const input of ['../outside', '/absolute', 'C:/outside', 'media\\outside', 'media/../frame one.png', 'media//frame one.png', 'media', 'media/\u0000']) {
    assert.equal(containedProjectFile(root, input), null, input);
  }
  for (const suffix of ['%2e%2e/outside', 'media/%2e%2e/frame.png', 'media/%5coutside', '%zz']) {
    assert.equal(localMediaFile(registry, 'https://app.morpheuswire.io/api/projects/existing-project-id/file/' + suffix), null, suffix);
  }
});

test('junction or symlink outside a project is not a media file', t => {
  const base = fixture(t);
  const root = path.join(base, 'project'), outside = path.join(base, 'outside');
  fs.mkdirSync(root); fs.mkdirSync(outside);
  fs.writeFileSync(path.join(outside, 'secret.png'), 'outside fixture');
  fs.symlinkSync(outside, path.join(root, 'linked'), process.platform === 'win32' ? 'junction' : 'dir');
  assert.equal(containedProjectFile(root, 'linked/secret.png'), null);
});

function child() {
  const process = new EventEmitter();
  process.stdout = new PassThrough(); process.stderr = new PassThrough();
  process.killed = false; process.kill = () => { process.killed = true; };
  return process;
}

test('bounded reader uses argument arrays and handles a successful JSON process', async () => {
  const process = child();
  const result = runJsonProcess('python', ['-B', '-m', 'core.project_identity', '--', 'folder with spaces'], {
    cwd: 'fixture', spawnProcess: (exe, args, options) => {
      assert.equal(exe, 'python'); assert.equal(args.at(-1), 'folder with spaces');
      assert.equal(options.shell, false);
      queueMicrotask(() => { process.stdout.write('{"outcome":"ok"}'); process.emit('close', 0); });
      return process;
    },
  });
  assert.deepEqual(await result, { outcome: 'ok' });
});

test('spawn error and malformed responses fail visibly', async () => {
  for (const scenario of ['spawn', 'json', 'exit']) {
    const process = child();
    const result = runJsonProcess('python', [], { spawnProcess: () => {
      queueMicrotask(() => {
        if (scenario === 'spawn') process.emit('error', new Error('private diagnostic'));
        else { process.stdout.write('private invalid data'); process.emit('close', scenario === 'exit' ? 1 : 0); }
      });
      return process;
    } });
    await assert.rejects(result, error => !error.message.includes('private'));
  }
});

test('output bounds and timeouts terminate only the spawned read process', async () => {
  for (const scenario of ['stdout', 'stderr', 'timeout']) {
    const process = child();
    const result = runJsonProcess('python', [], { timeoutMs: 10, maxStdoutBytes: 8, maxStderrBytes: 8,
      spawnProcess: () => {
        queueMicrotask(() => {
          if (scenario !== 'timeout') process[scenario].write('0123456789');
        });
        return process;
      },
    });
    await assert.rejects(result);
    assert.equal(process.killed, true);
  }
});

test('a restart stops engine processes that are still running', async () => {
  // A real child that would otherwise run for a minute.
  const pending = runJsonProcess(process.execPath, ['-e', 'setTimeout(() => {}, 60000)'], { timeoutMs: 120000 });
  await new Promise(resolve => setTimeout(resolve, 300));
  // Watch for the rejection first: the child can close before taskkill does.
  const rejected = assert.rejects(pending);
  const started = Date.now();
  await stopAllProcesses();
  await rejected;
  assert.ok(Date.now() - started < 15000, 'the process tree should stop at once');
});
