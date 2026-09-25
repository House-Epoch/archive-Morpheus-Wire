const { app, BrowserWindow, dialog, ipcMain, safeStorage, shell, session } = require('electron')
const { spawn, spawnSync } = require('node:child_process')
const { createHash } = require('node:crypto')
const { existsSync, mkdirSync, statSync } = require('node:fs')
const path = require('node:path')
const readline = require('node:readline')
const { pathToFileURL } = require('node:url')
const { createAccountAuth } = require('./account_auth.cjs')

const SERVICE_TIMEOUT_MS = 30_000
const ARCHIVE_TIMEOUT_MS = 15 * 60_000
const MAX_PENDING = 32
const DEV_URL = app.isPackaged ? undefined : process.env.MORPHEUS_DESKTOP_DEV_URL
const dataRootOption = process.argv.find(value => value.startsWith('--desktop-data-root='))
if (dataRootOption) {
  const dataRoot = dataRootOption.slice('--desktop-data-root='.length)
  if (!path.isAbsolute(dataRoot) || !existsSync(dataRoot)) {
    throw new Error('The desktop data root must be an existing absolute folder')
  }
  app.setPath('userData', path.resolve(dataRoot))
}
const projectRootOption = process.argv.find(value => value.startsWith('--desktop-project-root='))
if (projectRootOption && !path.isAbsolute(projectRootOption.slice('--desktop-project-root='.length))) {
  throw new Error('The desktop project root must be an absolute folder')
}
const devUserData = process.env.MORPHEUS_DESKTOP_USER_DATA
if (!app.isPackaged && devUserData) {
  if (!existsSync(devUserData) || !statSync(devUserData).isDirectory()) {
    throw new Error('MORPHEUS_DESKTOP_USER_DATA must name an existing directory')
  }
  app.setPath('userData', path.resolve(devUserData))
}
let mainWindow
let service
let ready = false
let nextId = 0
const pending = new Map()
const chosenDirectories = new Set()
const chosenFiles = new Set()
const ownsInstance = app.requestSingleInstanceLock()
if (ownsInstance) {
  app.on('second-instance', () => {
    if (!mainWindow) return
    if (mainWindow.isMinimized()) mainWindow.restore()
    mainWindow.focus()
  })
}
let accountAuth
let verifiedAccountId = null
let verifiedWorkPaths = null

function workPathsForAccount(accountId) {
  const accountScope = createHash('sha256').update(accountId).digest('hex').slice(0, 24)
  const configuredRoot = projectRootOption?.slice('--desktop-project-root='.length)
  const projects = configuredRoot
    ? path.resolve(configuredRoot)
    : path.join(app.getPath('documents'), 'Media', 'Morpheus Wire', 'Projects', accountScope)
  const root = configuredRoot ? path.dirname(projects) : path.join(app.getPath('documents'), 'Media', 'Morpheus Wire')
  return {
    root,
    projects,
    assets: path.join(root, 'Assets', accountScope),
    backups: path.join(root, 'Backups', accountScope),
  }
}

function stopService(reason) {
  ready = false
  for (const request of pending.values()) {
    clearTimeout(request.timer)
    request.reject(new Error(reason))
  }
  pending.clear()
  const current = service
  service = undefined
  if (current && !current.killed) current.kill()
}

function serviceRequest(action, fields = {}, timeoutMs = SERVICE_TIMEOUT_MS) {
  if (!ready || !service || !service.stdin.writable) {
    return Promise.reject(new Error('The local project service is unavailable'))
  }
  if (pending.size >= MAX_PENDING) {
    return Promise.reject(new Error('Too many pending local project requests'))
  }
  const id = String(++nextId)
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id)
      reject(new Error(`Local project ${action} timed out`))
    }, timeoutMs)
    pending.set(id, { resolve, reject, timer })
    service.stdin.write(JSON.stringify({ id, action, ...fields }) + '\n', error => {
      if (!error) return
      const request = pending.get(id)
      if (!request) return
      pending.delete(id)
      clearTimeout(timer)
      reject(error)
    })
  })
}

function startService(accountId) {
  const accountFolder = createHash('sha256').update(accountId).digest('hex')
  const dataPath = path.join(app.getPath('userData'), 'projects', accountFolder)
  verifiedWorkPaths = workPathsForAccount(accountId)
  for (const folder of Object.values(verifiedWorkPaths)) mkdirSync(folder, { recursive: true })
  let executable
  let args
  if (app.isPackaged) {
    executable = path.join(process.resourcesPath, 'service', 'morpheus-local-service.exe')
    args = [dataPath, verifiedWorkPaths.projects]
  } else {
    const script = path.join(app.getAppPath(), 'desktop', 'local_service.py')
    executable = process.env.MORPHEUS_DESKTOP_PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
    args = [script, dataPath, verifiedWorkPaths.projects]
    if (!existsSync(script)) throw new Error(`Local project service is missing: ${script}`)
    const version = spawnSync(executable, ['--version'], { encoding: 'utf8', windowsHide: true, timeout: 5_000 })
    const versionText = `${version.stdout || ''}${version.stderr || ''}`.trim()
    if (version.error || version.status !== 0 || !/^Python 3\.12\.\d+/.test(versionText)) {
      throw new Error('Desktop development requires Python 3.12. Set MORPHEUS_DESKTOP_PYTHON to its executable path.')
    }
  }
  if (app.isPackaged && !existsSync(executable)) {
    throw new Error(`Bundled local project service is missing: ${executable}`)
  }
  const child = spawn(executable, args, { stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true })
  service = child
  child.stderr.on('data', chunk => process.stderr.write(`[desktop-project-service] ${chunk}`))
  child.on('error', error => {
    if (service === child) stopService(`Could not start Python: ${error.message}`)
  })
  child.on('exit', (code, signal) => {
    if (service === child) stopService(`Local project service exited (${signal || code})`)
  })

  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Local project service did not become ready')), SERVICE_TIMEOUT_MS)
    const lines = readline.createInterface({ input: child.stdout, crlfDelay: Infinity })
    lines.on('line', line => {
      let message
      try { message = JSON.parse(line) } catch { return }
      if (!ready && message.kind === 'ready' && message.version === 1) {
        clearTimeout(timer)
        ready = true
        process.stdout.write('[desktop] local project service ready\n')
        resolve()
        return
      }
      if (typeof message.id !== 'string') return
      const request = pending.get(message.id)
      if (!request) return
      pending.delete(message.id)
      clearTimeout(request.timer)
      if (message.ok === true) request.resolve(message.result)
      else request.reject(new Error(typeof message.error === 'string' ? message.error : 'Local project request failed'))
    })
    service.once('error', error => {
      clearTimeout(timer)
      reject(error)
    })
    service.once('exit', (code, signal) => {
      clearTimeout(timer)
      reject(new Error(`Local project service exited (${signal || code}) before ready`))
    })
  })
}

function assertRenderer(event) {
  if (!mainWindow || event.sender !== mainWindow.webContents ||
      event.senderFrame !== mainWindow.webContents.mainFrame) {
    throw new Error('Unrecognized desktop renderer')
  }
}

function assertProjectCaller(event) {
  assertRenderer(event)
  if (!verifiedAccountId) throw new Error('Sign in and verify this desktop session before opening projects')
}

async function establishSession(operation) {
  verifiedAccountId = null
  verifiedWorkPaths = null
  stopService('The desktop account is changing')
  chosenDirectories.clear()
  chosenFiles.clear()
  const result = await operation()
  if (result?.online === true && typeof result.user?.id === 'string') {
    await startService(result.user.id)
    verifiedAccountId = result.user.id
  }
  return result
}

function registerIpc() {
  ipcMain.handle('desktop:auth-sign-in', (event, input) => {
    assertRenderer(event)
    return establishSession(() => accountAuth.signIn(input))
  })
  ipcMain.handle('desktop:auth-restore', event => {
    assertRenderer(event)
    return establishSession(() => accountAuth.restore())
  })
  ipcMain.handle('desktop:auth-sign-out', event => {
    assertRenderer(event)
    verifiedAccountId = null
    verifiedWorkPaths = null
    stopService('The desktop account signed out')
    chosenDirectories.clear()
    chosenFiles.clear()
    return accountAuth.signOut()
  })
  ipcMain.handle('desktop:choose-directory', async event => {
    assertProjectCaller(event)
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Choose where to save the project',
      defaultPath: verifiedWorkPaths.projects,
      properties: ['openDirectory', 'createDirectory'],
    })
    if (result.canceled) return null
    const chosen = result.filePaths[0]
    chosenDirectories.add(chosen)
    return chosen
  })
  ipcMain.handle('desktop:choose-file', async event => {
    assertProjectCaller(event)
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Choose a local project asset',
      defaultPath: verifiedWorkPaths.assets,
      properties: ['openFile'],
    })
    if (result.canceled) return null
    const chosen = result.filePaths[0]
    chosenFiles.add(chosen)
    return chosen
  })
  ipcMain.handle('desktop:list-projects', event => {
    assertProjectCaller(event)
    return serviceRequest('list')
  })
  ipcMain.handle('desktop:work-paths', event => {
    assertProjectCaller(event)
    return { ...verifiedWorkPaths }
  })
  ipcMain.handle('desktop:create-project', (event, input) => {
    assertProjectCaller(event)
    if (!input || typeof input.name !== 'string' || typeof input.parent !== 'string') {
      throw new TypeError('A project name and parent folder are required')
    }
    if (!chosenDirectories.has(input.parent)) throw new Error('Choose the parent folder in the desktop picker')
    return serviceRequest('create', { name: input.name, parent: input.parent })
  })
  ipcMain.handle('desktop:open-project', (event, projectId) => {
    assertProjectCaller(event)
    if (typeof projectId !== 'string') throw new TypeError('A project ID is required')
    return serviceRequest('open', { projectId })
  })
  ipcMain.handle('desktop:register-existing', (event, projectPath) => {
    assertProjectCaller(event)
    if (typeof projectPath !== 'string') throw new TypeError('A project folder is required')
    if (!chosenDirectories.has(projectPath)) throw new Error('Choose the project folder in the desktop picker')
    return serviceRequest('register', { path: projectPath })
  })
  ipcMain.handle('desktop:project-diagnostics', (event, projectId) => {
    assertProjectCaller(event)
    if (typeof projectId !== 'string') throw new TypeError('A project ID is required')
    return serviceRequest('diagnostics', { projectId })
  })
  ipcMain.handle('desktop:import-asset', (event, input) => {
    assertProjectCaller(event)
    if (!input || typeof input.projectId !== 'string' ||
        typeof input.importId !== 'string' || typeof input.path !== 'string') {
      throw new TypeError('A project, import ID, and selected file are required')
    }
    if (!chosenFiles.has(input.path)) throw new Error('Choose the asset in the desktop picker')
    return serviceRequest('importAsset', input)
  })
  ipcMain.handle('desktop:backup-project', async (event, projectId) => {
    assertProjectCaller(event)
    if (typeof projectId !== 'string') throw new TypeError('A project ID is required')
    const choice = await dialog.showOpenDialog(mainWindow, {
      title: 'Choose a folder for the project backup',
      defaultPath: verifiedWorkPaths.backups,
      properties: ['openDirectory', 'createDirectory'],
    })
    if (choice.canceled) return null
    return serviceRequest('backup', { projectId, parent: choice.filePaths[0] }, ARCHIVE_TIMEOUT_MS)
  })
  ipcMain.handle('desktop:restore-project', async event => {
    assertProjectCaller(event)
    const archiveChoice = await dialog.showOpenDialog(mainWindow, {
      title: 'Choose a Morpheus project backup',
      defaultPath: verifiedWorkPaths.backups,
      filters: [{ name: 'Morpheus project backup', extensions: ['mwb'] }],
      properties: ['openFile'],
    })
    if (archiveChoice.canceled) return null
    const parentChoice = await dialog.showOpenDialog(mainWindow, {
      title: 'Choose a folder for the restored project',
      defaultPath: verifiedWorkPaths.projects,
      properties: ['openDirectory', 'createDirectory'],
    })
    if (parentChoice.canceled) return null
    return serviceRequest('restore', {
      archive: archiveChoice.filePaths[0], parent: parentChoice.filePaths[0],
    }, ARCHIVE_TIMEOUT_MS)
  })
}

function createWindow() {
  const indexPath = path.join(app.getAppPath(), 'dist', 'index.html')
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 900,
    minHeight: 650,
    icon: path.join(app.getAppPath(), 'dist', 'favicon.ico'),
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  })
  mainWindow.once('ready-to-show', () => mainWindow.show())
  mainWindow.webContents.once('did-finish-load', () => process.stdout.write('[desktop] Studio window loaded\n'))
  mainWindow.webContents.on('did-fail-load', (_event, code, description) => {
    process.stderr.write(`[desktop] Studio window failed to load (${code}): ${description}\n`)
  })
  const allowedOrigin = DEV_URL ? new URL(DEV_URL).origin : undefined
  const indexUrl = pathToFileURL(indexPath)
  mainWindow.webContents.on('will-navigate', (event, url) => {
    let allowed = false
    try {
      const destination = new URL(url)
      allowed = DEV_URL
        ? destination.origin === allowedOrigin
        : destination.protocol === 'file:' && destination.pathname === indexUrl.pathname && destination.search === ''
    } catch { /* Invalid navigation is denied. */ }
    if (allowed) return
    event.preventDefault()
    if (url.startsWith('https://')) shell.openExternal(url)
  })
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) shell.openExternal(url)
    return { action: 'deny' }
  })
  if (DEV_URL) mainWindow.loadURL(DEV_URL)
  else mainWindow.loadFile(indexPath)
}

if (ownsInstance) app.whenReady().then(async () => {
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false))
  accountAuth = createAccountAuth({
    safeStorage,
    userData: app.getPath('userData'),
    accountUrl: process.env.MORPHEUS_DESKTOP_ACCOUNT_URL,
  })
  registerIpc()
  try {
    createWindow()
  } catch (error) {
    stopService('Local project service startup failed')
    dialog.showErrorBox('Morpheus Studio could not start', error.message)
    app.quit()
  }
})
else app.quit()

app.on('before-quit', () => stopService('Morpheus Studio is closing'))
app.on('window-all-closed', () => app.quit())
