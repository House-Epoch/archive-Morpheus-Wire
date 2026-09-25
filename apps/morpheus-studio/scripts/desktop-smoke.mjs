// Real Electron/SQLite smoke. Uses a task-owned folder and a native picker stub
// only to select that folder; project creation still crosses renderer -> IPC ->
// frozen or Python service -> SQLite.
import { _electron } from '@playwright/test'
import electronPath from 'electron'
import assert from 'node:assert/strict'
import { createHash, randomUUID } from 'node:crypto'
import { access, mkdir, readdir, rm, writeFile } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const appDir = fileURLToPath(new URL('..', import.meta.url))
const root = path.join(os.tmpdir(), `mw-desktop-smoke-${Date.now()}`)
const account = path.join(root, 'account')
const parent = path.join(root, 'projects')
const archives = path.join(root, 'archives')
const restoredParent = path.join(root, 'restored-projects')
const packaged = process.env.MW_DESKTOP_EXE || null
await mkdir(account, { recursive: true })
await mkdir(parent, { recursive: true })
await mkdir(archives, { recursive: true })
await mkdir(restoredParent, { recursive: true })
if (!packaged && !process.env.MORPHEUS_DESKTOP_PYTHON) {
  throw new Error('Set MORPHEUS_DESKTOP_PYTHON to a CPython 3.12 executable')
}
if (!process.env.TEST_ACCOUNT_USER || !process.env.TEST_USER_PASSWORD) {
  throw new Error('Set TEST_ACCOUNT_USER and TEST_USER_PASSWORD for real account verification')
}

async function assertProjectAccessDenied(page) {
  for (const operation of ['listProjects', 'workPaths']) {
    let denied = false
    try { await page.evaluate(name => window.morpheusDesktop[name](), operation) }
    catch { denied = true }
    assert.equal(denied, true, `${operation} must be denied without a verified session`)
  }
}

async function signIn(page, expectedProjectRoot = parent) {
  await page.getByLabel('Email address').fill(process.env.TEST_ACCOUNT_USER)
  await page.getByLabel('Password').fill(process.env.TEST_USER_PASSWORD)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByTestId('home-start-creating').waitFor({ timeout: 30_000 })
  const online = page.getByRole('navigation', { name: 'Studio navigation' }).getByText(/Online ·/)
  await online.waitFor()
  const identity = await online.textContent()
  assert.ok(identity?.toLowerCase().includes(process.env.TEST_ACCOUNT_USER.toLowerCase()), 'Verified account email must be visible')
  await page.evaluate(() => window.morpheusDesktop.listProjects())
  const paths = await page.evaluate(() => window.morpheusDesktop.workPaths())
  if (expectedProjectRoot) {
    assert.equal(paths.projects, expectedProjectRoot, 'Desktop should use the configured deterministic project folder')
    await page.getByTestId('desktop-project-root').getByText(expectedProjectRoot, { exact: true }).waitFor()
  }
  return identity
}

async function launch(accountRoot = account, projectRoot = parent) {
  await mkdir(accountRoot, { recursive: true })
  const app = await _electron.launch({
    executablePath: packaged || electronPath,
    args: [
      ...(packaged ? [] : ['.']),
      `--desktop-data-root=${accountRoot}`,
      ...(projectRoot ? [`--desktop-project-root=${projectRoot}`] : []),
    ],
    cwd: appDir,
    env: {
      ...process.env,
      MORPHEUS_DESKTOP_USER_DATA: accountRoot,
    },
  })
  const page = await app.firstWindow()
  try {
    await page.getByRole('navigation', { name: 'Studio navigation' }).waitFor({ timeout: 30_000 })
  } catch (error) {
    process.stderr.write(`Desktop window URL: ${page.url()}\n`)
    process.stderr.write(`Desktop window text: ${(await page.locator('body').innerText().catch(() => '')).slice(0, 700)}\n`)
    throw error
  }
  return { app, page }
}

const first = await launch()
const errors = []
let project
let verifiedIdentity
first.page.on('pageerror', error => errors.push(error.message))
try {
  await assertProjectAccessDenied(first.page)
  await first.page.screenshot({ path: path.join(root, 'desktop-sign-in.png'), fullPage: true })
  verifiedIdentity = await signIn(first.page)
  await first.app.evaluate(({ dialog }, selected) => {
    dialog.showOpenDialog = async (_window, options) => {
      globalThis.__morpheusPickerDefault = options.defaultPath
      return { canceled: false, filePaths: [selected] }
    }
  }, parent)
  await first.page.getByTestId('home-start-creating').click()
  await first.page.getByLabel('Project name *').fill('Desktop Smoke Kite')
  await first.page.screenshot({ path: path.join(root, 'desktop-create-dialog.png'), fullPage: true })
  await first.page.getByRole('button', { name: 'Choose folder and create' }).click()
  assert.equal(await first.app.evaluate(() => globalThis.__morpheusPickerDefault), parent,
    'The native create picker should open in the configured Morpheus Wire project folder')
  await first.page.getByRole('heading', { name: 'Desktop Smoke Kite', level: 2 }).waitFor({ timeout: 30_000 })
  await first.page.screenshot({ path: path.join(root, 'desktop-directory.png'), fullPage: true })
  project = await first.page.evaluate(async () => (await window.morpheusDesktop.listProjects())[0])
  const assetPath = path.join(root, 'frame.bin')
  const assetBytes = Buffer.from('desktop media persists through the local IPC boundary')
  await writeFile(assetPath, assetBytes)
  await first.app.evaluate(({ dialog }, selected) => {
    dialog.showOpenDialog = async (_window, options) => {
      globalThis.__morpheusPickerDefault = options.defaultPath
      return { canceled: false, filePaths: [selected] }
    }
  }, assetPath)
  const importId = randomUUID()
  const chosenFile = await first.page.evaluate(() => window.morpheusDesktop.chooseFile())
  if (chosenFile !== assetPath) throw new Error('Native file selection did not reach the renderer')
  const assetsRoot = await first.page.evaluate(async () => (await window.morpheusDesktop.workPaths()).assets)
  assert.equal(await first.app.evaluate(() => globalThis.__morpheusPickerDefault), assetsRoot,
    'The asset picker should open in the configured Morpheus Wire asset folder')
  const imported = await first.page.evaluate(input => window.morpheusDesktop.importAsset(input),
    { projectId: project.id, importId, path: chosenFile })
  const expectedHash = createHash('sha256').update(assetBytes).digest('hex')
  if (imported.sha256 !== expectedHash || imported.byteCount !== assetBytes.length) {
    throw new Error('Local asset import receipt did not match the bytes')
  }
  await rm(assetPath)
  await first.page.getByRole('button', { name: 'Run local diagnostics' }).click()
  await first.page.getByText('Local data checks passed').waitFor()
  await first.page.getByText('Media checked: 1', { exact: false }).waitFor()
  await first.app.evaluate(({ dialog }, selected) => {
    dialog.showOpenDialog = async (_window, options) => {
      globalThis.__morpheusPickerDefault = options.defaultPath
      return { canceled: false, filePaths: [selected] }
    }
  }, archives)
  const backupsRoot = await first.page.evaluate(async () => (await window.morpheusDesktop.workPaths()).backups)
  const unsupported = path.join(project.path, 'untracked.bin')
  await writeFile(unsupported, Buffer.from('backup must not silently omit this project file'))
  await first.page.getByRole('button', { name: 'Back up project' }).click()
  assert.equal(await first.app.evaluate(() => globalThis.__morpheusPickerDefault), backupsRoot,
    'The backup picker should open in the configured Morpheus Wire backup folder')
  await first.page.getByRole('alert').getByText(/Unsupported project content/).waitFor()
  assert.equal((await readdir(archives)).filter(name => name.endsWith('.mwb')).length, 0)
  await rm(unsupported)
  await first.page.getByRole('button', { name: 'Back up project' }).click()
  await first.page.getByText(/Backup saved to .*1 media objects included/).waitFor({ timeout: 30_000 })
  const savedArchives = (await readdir(archives)).filter(name => name.endsWith('.mwb'))
  assert.equal(savedArchives.length, 1, 'Project backup should publish exactly one archive')
  await first.page.screenshot({ path: path.join(root, 'desktop.png'), fullPage: true })
  if (errors.length) throw new Error(`Renderer errors: ${errors.join('; ')}`)
} finally {
  await first.app.close()
}

const second = await launch()
try {
  await second.page.getByTestId('home-start-creating').waitFor({ timeout: 30_000 })
  const restoredIdentity = await second.page.getByRole('navigation', { name: 'Studio navigation' }).getByText(/Online ·/).textContent()
  assert.equal(restoredIdentity, verifiedIdentity, 'Restored account must be the same verified user')
  await second.page.evaluate(() => window.morpheusDesktop.listProjects())
  await second.page.getByTestId(`project-card-${project.id}`).click()
  await second.page.getByRole('heading', { name: 'Desktop Smoke Kite', level: 2 }).waitFor()
  await second.page.getByRole('button', { name: 'Run local diagnostics' }).click()
  await second.page.getByText('Local data checks passed').waitFor()
  await second.page.getByText('Media checked: 1', { exact: false }).waitFor()
  await second.page.getByRole('button', { name: 'Sign out' }).click()
  await second.page.getByRole('heading', { name: 'Sign in to Studio' }).waitFor()
  await assertProjectAccessDenied(second.page)
  process.stdout.write(JSON.stringify({ ok: true, projectRoot: parent, accountRoot: account }) + '\n')
} finally {
  await second.app.close()
}

const projectFolder = path.join(parent, (await readdir(parent)).find(name => name.startsWith('morpheus-')))
const brokenProject = path.join(parent, 'morpheus-broken')
await mkdir(brokenProject)
await writeFile(path.join(brokenProject, 'project.json'), 'not a project manifest')
const third = await launch(path.join(root, 'new-account'))
try {
  await assertProjectAccessDenied(third.page)
  assert.equal(await signIn(third.page), verifiedIdentity, 'New device account must verify the same test user')
  await third.page.getByTestId('home-project-page-grid').getByText('morpheus-broken', { exact: true }).waitFor()
  const discoveryErrors = await third.page.getByTestId('home-project-page-grid').getByTestId('project-discovery-error').allTextContents()
  if (!discoveryErrors.length || !discoveryErrors[0]) {
    throw new Error(`Project UI did not show its discovery diagnostic: ${JSON.stringify(
      await third.page.evaluate(() => window.morpheusDesktop.listProjects()))}`)
  }
  await third.app.evaluate(({ dialog }, selected) => {
    dialog.showOpenDialog = async (_window, options) => {
      globalThis.__morpheusPickerDefault = options.defaultPath
      return { canceled: false, filePaths: [selected] }
    }
  }, projectFolder)
  await third.page.getByRole('button', { name: 'Open existing project folder' }).click()
  assert.equal(await third.app.evaluate(() => globalThis.__morpheusPickerDefault), parent,
    'The existing project picker should open in the configured project folder')
  await third.page.getByRole('heading', { name: 'Desktop Smoke Kite', level: 2 }).waitFor()
  await third.page.getByRole('button', { name: 'Sign out' }).click()
  await third.page.getByRole('heading', { name: 'Sign in to Studio' }).waitFor()
  await assertProjectAccessDenied(third.page)
} finally {
  await third.app.close()
}

const scopes = await readdir(path.join(account, 'projects'))
assert.equal(scopes.length, 1, 'Project catalog must be scoped to one account hash')
await access(path.join(account, 'projects', scopes[0], 'catalog.sqlite'))
const otherScopes = await readdir(path.join(root, 'new-account', 'projects'))
assert.deepEqual(otherScopes, scopes, 'The same verified account must select the same catalog scope')

const archivePath = path.join(archives, (await readdir(archives)).find(name => name.endsWith('.mwb')))
const restoredLibrary = path.join(root, 'restored-library')
const fourth = await launch(path.join(root, 'restored-account'), restoredLibrary)
try {
  await assertProjectAccessDenied(fourth.page)
  assert.equal(await signIn(fourth.page, restoredLibrary), verifiedIdentity)
  await fourth.app.evaluate(({ dialog }, selections) => {
    globalThis.__morpheusPickerDefaults = []
    dialog.showOpenDialog = async (_window, options) => {
      globalThis.__morpheusPickerDefaults.push(options.defaultPath)
      return { canceled: false, filePaths: [selections.shift()] }
    }
  }, [archivePath, restoredParent])
  await fourth.page.getByRole('button', { name: 'Restore backup' }).click()
  const fourthPaths = await fourth.page.evaluate(() => window.morpheusDesktop.workPaths())
  assert.deepEqual(await fourth.app.evaluate(() => globalThis.__morpheusPickerDefaults),
    [fourthPaths.backups, fourthPaths.projects], 'Restore pickers should use their matching deterministic folders')
  await fourth.page.getByText('Restored Desktop Smoke Kite to a local project folder.').waitFor({ timeout: 30_000 })
  const restored = await fourth.page.evaluate(async () => (await window.morpheusDesktop.listProjects())[0])
  assert.equal(restored.id, project.id)
  assert.equal(restored.path, path.join(restoredParent, `morpheus-${project.id}`))
  await fourth.page.getByRole('button', { name: 'Run local diagnostics' }).click()
  await fourth.page.getByText('Local data checks passed').waitFor()
  await fourth.page.getByText('Media checked: 1', { exact: false }).waitFor()
  await fourth.page.getByRole('button', { name: 'Sign out' }).click()
  await fourth.page.getByRole('heading', { name: 'Sign in to Studio' }).waitFor()
  await assertProjectAccessDenied(fourth.page)
} finally {
  await fourth.app.close()
}

const fifth = await launch(path.join(root, 'default-path-account'), null)
try {
  await assertProjectAccessDenied(fifth.page)
  await signIn(fifth.page, null)
  const paths = await fifth.page.evaluate(() => window.morpheusDesktop.workPaths())
  const documents = await fifth.app.evaluate(({ app }) => app.getPath('documents'))
  const brandedRoot = path.join(documents, 'Media', 'Morpheus Wire')
  assert.equal(paths.root, brandedRoot)
  const scope = path.basename(paths.projects)
  assert.match(scope, /^[0-9a-f]{24}$/)
  assert.equal(paths.projects, path.join(brandedRoot, 'Projects', scope))
  assert.equal(paths.assets, path.join(brandedRoot, 'Assets', scope))
  assert.equal(paths.backups, path.join(brandedRoot, 'Backups', scope))
  await fifth.page.getByTestId('desktop-project-root').getByText(paths.projects, { exact: true }).waitFor()
  await fifth.page.screenshot({ path: path.join(root, 'desktop-default-path.png'), fullPage: true })
  for (const directory of Object.values(paths).slice(1)) await access(directory)
  await fifth.page.getByRole('button', { name: 'Sign out' }).click()
  await fifth.page.getByRole('heading', { name: 'Sign in to Studio' }).waitFor()
  await assertProjectAccessDenied(fifth.page)
} finally {
  await fifth.app.close()
}
