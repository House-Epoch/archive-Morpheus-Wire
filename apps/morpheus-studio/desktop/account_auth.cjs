const { createClient } = require('@supabase/supabase-js')
const { promises: fs } = require('node:fs')
const path = require('node:path')

const DEFAULT_ACCOUNT_URL = 'https://app.morpheuswire.io'
const REQUEST_TIMEOUT_MS = 15_000

function accountOrigin(value) {
  const url = new URL(value || DEFAULT_ACCOUNT_URL)
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash ||
      (url.pathname !== '/' && url.pathname !== '')) {
    throw new Error('The account server must be an HTTPS origin')
  }
  return url.origin
}

function publicKey(value) {
  if (typeof value !== 'string' || !value || value.startsWith('sb_secret_')) return false
  if (value.startsWith('sb_publishable_')) return true
  try {
    const payload = JSON.parse(Buffer.from(value.split('.')[1], 'base64url').toString('utf8'))
    return payload.role === 'anon'
  } catch { return false }
}

function encryptionAvailable(safeStorage) {
  if (!safeStorage.isEncryptionAvailable()) return false
  // Linux's basic_text backend is not encrypted. Windows/macOS use the OS store.
  if (process.platform === 'linux' && safeStorage.getSelectedStorageBackend?.() === 'basic_text') return false
  return true
}

function createAccountAuth({ safeStorage, userData, accountUrl = DEFAULT_ACCOUNT_URL, fetchImpl = fetch }) {
  const origin = accountOrigin(accountUrl)
  const credentialPath = path.join(userData, 'account-session.bin')
  let client
  let configUrl
  let accessToken
  let queue = Promise.resolve()

  function serialized(operation) {
    const result = queue.then(operation)
    queue = result.catch(() => {})
    return result
  }

  async function configuredClient() {
    if (client) return client
    const response = await fetchImpl(`${origin}/auth/config`, {
      headers: { accept: 'application/json' },
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    })
    if (!response.ok) throw new Error('The account server is unavailable')
    const config = await response.json()
    const url = new URL(config.supabaseUrl)
    if (!config.authEnabled || url.protocol !== 'https:' || url.username || url.password ||
        url.search || url.hash || url.pathname !== '/' || !publicKey(config.supabaseAnonKey)) {
      throw new Error('The account server returned an invalid public authentication configuration')
    }
    configUrl = url.origin
    client = createClient(configUrl, config.supabaseAnonKey, {
      auth: { autoRefreshToken: false, persistSession: false, detectSessionInUrl: false },
    })
    return client
  }

  async function persist(refreshToken) {
    if (!encryptionAvailable(safeStorage)) throw new Error('Secure OS credential storage is unavailable')
    const ciphertext = safeStorage.encryptString(JSON.stringify({ issuer: configUrl, refreshToken }))
    await fs.mkdir(userData, { recursive: true })
    const temporary = `${credentialPath}.${process.pid}.tmp`
    try {
      await fs.writeFile(temporary, ciphertext, { mode: 0o600, flag: 'wx' })
      await fs.rename(temporary, credentialPath)
    } finally {
      await fs.rm(temporary, { force: true }).catch(() => {})
    }
  }

  async function clear() {
    accessToken = undefined
    await fs.rm(credentialPath, { force: true })
  }

  async function verifiedSession(supabase, session) {
    if (!session?.access_token || !session.refresh_token) throw new Error('The account session is incomplete')
    const { data, error } = await supabase.auth.getUser(session.access_token)
    if (error || !data?.user?.id) throw new Error('The account session could not be verified')
    await persist(session.refresh_token)
    accessToken = session.access_token
    return { user: { id: data.user.id, email: data.user.email || null }, verifiedAt: new Date().toISOString(), online: true }
  }

  return {
    signIn(input) {
      return serialized(async () => {
        if (!input || typeof input.email !== 'string' || typeof input.password !== 'string' ||
            input.email.length > 320 || input.password.length > 4096 || !input.email.trim() || !input.password) {
          throw new TypeError('A valid email and password are required')
        }
        if (!encryptionAvailable(safeStorage)) throw new Error('Secure OS credential storage is unavailable')
        const supabase = await configuredClient()
        await clear()
        const { data, error } = await supabase.auth.signInWithPassword({ email: input.email.trim(), password: input.password })
        if (error) throw new Error('Sign-in failed. Check the account credentials and try again.')
        try { return await verifiedSession(supabase, data.session) }
        catch (error) { await clear(); throw error }
      })
    },
    restore() {
      return serialized(async () => {
        if (!encryptionAvailable(safeStorage)) throw new Error('Secure OS credential storage is unavailable')
        let ciphertext
        try { ciphertext = await fs.readFile(credentialPath) }
        catch (error) {
          if (error.code === 'ENOENT') return null
          throw error
        }
        const supabase = await configuredClient()
        let stored
        try { stored = JSON.parse(safeStorage.decryptString(ciphertext)) }
        catch { await clear(); throw new Error('Saved account credentials could not be decrypted') }
        if (stored.issuer !== configUrl || typeof stored.refreshToken !== 'string') {
          await clear()
          throw new Error('Saved account credentials do not match the account server')
        }
        const { data, error } = await supabase.auth.refreshSession({ refresh_token: stored.refreshToken })
        if (error) {
          throw new Error('The saved account session could not be refreshed. Check the connection or sign in again.')
        }
        // Refresh tokens rotate on use. Save the replacement even if getUser is
        // temporarily unreachable, so an offline verification attempt can retry.
        if (!data.session?.refresh_token) throw new Error('The account server returned an incomplete session')
        await persist(data.session.refresh_token)
        return verifiedSession(supabase, data.session)
      })
    },
    signOut() {
      return serialized(async () => {
        try {
          if (client && accessToken) {
            const { error } = await client.auth.signOut({ scope: 'local' })
            if (error) throw new Error('The account server could not confirm session revocation')
          }
        } finally { await clear() }
        return { signedOut: true }
      })
    },
  }
}

module.exports = { createAccountAuth }
