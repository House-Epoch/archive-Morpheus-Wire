import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readdir, readFile, rm } from 'node:fs/promises';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createMediaStore, extensionFor, localMediaRoot, MEDIA_KINDS, sanitizeFolderName, slugify } from './media-store.mjs';

// fn(root): a fresh temp dir and a root inside it that does not exist yet. Never the real %USERPROFILE%.
const tmp = async fn => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'studio-media-'));
  try { await fn(path.join(dir, 'Morpheus Studio')); } finally { await rm(dir, { recursive: true, force: true }); }
};

test('sanitizeFolderName: separators, reserved characters, dot runs, trailing dots and spaces, control characters, Windows device names, cap', () => {
  assert.equal(sanitizeFolderName('Julie: Opening/Act 1\\x'), 'Julie- Opening-Act 1-x');
  assert.equal(sanitizeFolderName('..\\..\\evil'), 'evil');
  assert.equal(sanitizeFolderName('Name...  '), 'Name');
  assert.equal(sanitizeFolderName('  .hidden'), 'hidden');
  assert.equal(sanitizeFolderName('a<b>c|d?e*f"g'), 'a-b-c-d-e-f-g');
  assert.equal(sanitizeFolderName('x\u0007y'), 'x-y');
  assert.equal(sanitizeFolderName('CON'), '_CON');
  assert.equal(sanitizeFolderName('com1.txt'), '_com1.txt');
  assert.equal(sanitizeFolderName('console'), 'console');
  assert.equal(sanitizeFolderName('a'.repeat(120)).length, 80);
  assert.equal(sanitizeFolderName('Julie Opening'), 'Julie Opening');
  assert.equal(sanitizeFolderName(''), '');
  assert.equal(sanitizeFolderName('...'), '');
  assert.equal(sanitizeFolderName(null), '');
});

test('slugify: readable stems, Latin accents folded, other scripts kept, own extension dropped, empty becomes file', () => {
  assert.equal(slugify("There's something about Julie.docx"), 'there-s-something-about-julie');
  assert.equal(slugify('Julie age 30!'), 'julie-age-30');
  assert.equal(slugify('Júlie — Ages'), 'julie-ages');
  assert.equal(slugify('主役 ジュリー'), '主役-ジュリー');
  assert.equal(slugify('!!!'), 'file');
  assert.equal(slugify(''), 'file');
  assert.equal(slugify('a'.repeat(100)).length, 60);
});

test('extensionFor: the content type wins, then the label extension, then .bin', () => {
  assert.equal(extensionFor('image/png', 'x.jpg'), '.png');
  assert.equal(extensionFor('application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'a.pdf'), '.docx');
  assert.equal(extensionFor('text/plain; charset=utf-8', 'a'), '.txt');
  assert.equal(extensionFor('application/octet-stream', 'clip.MP4'), '.mp4');
  assert.equal(extensionFor(null, 'noext'), '.bin');
  assert.equal(extensionFor(null, ''), '.bin');
});

test('default root is %USERPROFILE%\\Morpheus Studio unless MORPHEUS_STUDIO_MEDIA is set; constructing creates nothing', async () => {
  assert.equal(localMediaRoot({}), path.join(os.homedir(), 'Morpheus Studio'));
  assert.equal(localMediaRoot({ MORPHEUS_STUDIO_MEDIA: 'X:/media' }), 'X:/media');
  await tmp(root => {
    createMediaStore({ root });
    assert.equal(fs.existsSync(root), false);
  });
});

test('write: file lands in <root>\\<project name>\\<kind>\\<readable name>.<ext>, returns rel_path and size', async () => {
  await tmp(async root => {
    const store = createMediaStore({ root, projectName: async id => (id === 'p1' ? 'Julie Opening' : null) });
    const out = await store.write({ projectId: 'p1', kind: 'cast', name: 'Julie age 30', contentType: 'image/png', bytes: Buffer.from([1, 2, 3]) });
    assert.deepEqual(out, { rel_path: 'Julie Opening/cast/julie-age-30.png', size: 3 });
    assert.deepEqual([...await readFile(path.join(root, 'Julie Opening', 'cast', 'julie-age-30.png'))], [1, 2, 3]);
  });
});

test('project folder: an unknown name falls back to the project id, and so does a name that sanitizes to nothing', async () => {
  await tmp(async root => {
    const store = createMediaStore({ root, projectName: async () => null });
    assert.equal((await store.write({ projectId: 'proj_abc', name: 'x', contentType: 'text/plain', bytes: Buffer.from('x') })).rel_path, 'proj_abc/sources/x.txt');
    const blank = createMediaStore({ root, projectName: async () => '...' });
    assert.equal((await blank.write({ projectId: 'proj_def', name: 'y', contentType: 'text/plain', bytes: Buffer.from('y') })).rel_path, 'proj_def/sources/y.txt');
    await assert.rejects(store.write({ projectId: '...', name: 'z', bytes: Buffer.from('z') }), e => e.code === 'bad_project');
  });
});

test('kind folders: all eight kinds, sources by default, any other kind is refused before a folder is made', async () => {
  assert.deepEqual([...MEDIA_KINDS], ['sources', 'cover', 'cast', 'locations', 'props', 'storyboard', 'video', 'exports']);
  await tmp(async root => {
    const store = createMediaStore({ root, projectName: async () => 'Julie' });
    for (const kind of MEDIA_KINDS) {
      const out = await store.write({ projectId: 'p', kind, name: 'item', contentType: 'text/plain', bytes: Buffer.from(kind) });
      assert.equal(out.rel_path, `Julie/${kind}/item.txt`);
    }
    assert.equal((await store.write({ projectId: 'p', name: 'default', contentType: 'text/plain', bytes: Buffer.from('d') })).rel_path, 'Julie/sources/default.txt');
    await assert.rejects(store.write({ projectId: 'p', kind: 'other', name: 'x', bytes: Buffer.from('x') }), e => e.code === 'bad_kind' && e.status === 400);
    await assert.rejects(store.write({ projectId: 'p', kind: '../sources', name: 'x', bytes: Buffer.from('x') }), e => e.code === 'bad_kind');
    assert.deepEqual((await readdir(path.join(root, 'Julie'))).sort(), [...MEDIA_KINDS].sort());
  });
});

test('collision naming: taken names get -2 and -3; a freed name is reused; concurrent writes of one name never share a file', async () => {
  await tmp(async root => {
    const store = createMediaStore({ root, projectName: async () => 'Julie' });
    const write = name => store.write({ projectId: 'p', kind: 'cover', name, contentType: 'image/png', bytes: Buffer.from(name) });
    assert.equal((await write('Hero')).rel_path, 'Julie/cover/hero.png');
    assert.equal((await write('Hero')).rel_path, 'Julie/cover/hero-2.png');
    assert.equal((await write('Hero')).rel_path, 'Julie/cover/hero-3.png');
    await store.remove('Julie/cover/hero.png');
    assert.equal((await write('Hero')).rel_path, 'Julie/cover/hero.png');
    const many = await Promise.all(Array.from({ length: 8 }, () => write('Race')));
    assert.equal(new Set(many.map(m => m.rel_path)).size, 8);
    assert.equal((await readdir(path.join(root, 'Julie', 'cover'))).filter(f => f.startsWith('race')).length, 8);
  });
});

test('traversal guard: absolute, drive-qualified, NUL, empty, dot and dot-dot paths are refused by read, remove and resolve', async () => {
  await tmp(async root => {
    const store = createMediaStore({ root, projectName: async () => 'Julie' });
    const bad = [
      '../outside.txt', 'Julie/../../outside.txt', '..\\outside.txt', 'Julie/..', path.join(os.tmpdir(), 'elsewhere.txt'),
      'C:\\Windows\\win.ini', 'D:outside', 'Julie/sources/a\0b.txt', '', 'Julie//x', 'Julie/./x',
    ];
    for (const rel of bad) {
      await assert.rejects(store.read(rel), e => e.code === 'bad_path' && e.status === 400, rel);
      await assert.rejects(store.remove(rel), e => e.code === 'bad_path', rel);
      assert.throws(() => store.resolve(rel), e => e.code === 'bad_path', rel);
    }
    await assert.rejects(store.read(undefined), e => e.code === 'bad_path');
    assert.ok(store.resolve('Julie/sources/x.png').startsWith(store.root + path.sep));
  });
});

test('traversal guard: a project name of ..\\..\\escape lands inside the root, not beside it', async () => {
  await tmp(async root => {
    const store = createMediaStore({ root, projectName: async () => '..\\..\\escape' });
    const out = await store.write({ projectId: 'p', kind: 'exports', name: 'final', contentType: 'video/mp4', bytes: Buffer.from('mp4') });
    assert.equal(out.rel_path, 'escape/exports/final.mp4');
    assert.ok(fs.existsSync(path.join(root, 'escape', 'exports', 'final.mp4')));
    assert.equal(fs.existsSync(path.join(path.dirname(root), 'escape')), false);
  });
});

test('atomic write: the final file is complete, no temp file is left in its folder, and a bad input writes nothing', async () => {
  await tmp(async root => {
    const store = createMediaStore({ root, projectName: async () => 'Julie' });
    const big = Buffer.alloc(1024 * 1024, 7);
    const out = await store.write({ projectId: 'p', kind: 'video', name: 'big clip', contentType: 'video/mp4', bytes: big });
    assert.deepEqual(await readdir(path.join(root, 'Julie', 'video')), ['big-clip.mp4']);
    assert.equal(out.size, big.length);
    assert.ok((await readFile(store.resolve(out.rel_path))).equals(big));
    assert.ok((await store.read(out.rel_path)).equals(big));
    await assert.rejects(store.write({ projectId: 'p', name: 'str', bytes: 'not bytes' }), e => e.code === 'bad_bytes');
    assert.equal(fs.existsSync(path.join(root, 'Julie', 'sources')), false);
  });
});

test('read and remove: round trip; a missing file is media_missing on read and a no-op on remove', async () => {
  await tmp(async root => {
    const store = createMediaStore({ root, projectName: async () => 'Julie' });
    const { rel_path } = await store.write({ projectId: 'p', kind: 'props', name: 'Sword', contentType: 'image/png', bytes: Buffer.from([9, 8]) });
    assert.deepEqual([...await store.read(rel_path)], [9, 8]);
    await store.remove(rel_path);
    await assert.rejects(store.read(rel_path), e => e.code === 'missing');
    await store.remove(rel_path);
    await store.remove('Julie/props/never.png');
  });
});
