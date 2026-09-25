import { spawn } from 'node:child_process'
import { createRequire } from 'node:module'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const electron = require('electron')
const port = Number(process.env.STUDIO_PORT || 5173)
const url = `http://127.0.0.1:${port}/`
const viteCli = fileURLToPath(new URL('../node_modules/vite/bin/vite.js', import.meta.url))
const vite = spawn(process.execPath, [viteCli, '--configLoader', 'runner', '--host', '127.0.0.1', '--port', String(port)], { stdio: 'inherit' })
let desktop

function stop(code = 0) {
  if (desktop && !desktop.killed) desktop.kill()
  if (!vite.killed) vite.kill()
  process.exit(code)
}

process.on('SIGINT', () => stop(0))
process.on('SIGTERM', () => stop(0))
vite.on('exit', code => stop(code || 1))

try {
  let listening = false
  for (let attempt = 0; attempt < 100; attempt++) {
    if (vite.exitCode !== null) throw new Error('Vite exited before becoming ready')
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(500) })
      if (response.ok) { listening = true; break }
    } catch { /* Vite is still starting. */ }
    await delay(200)
  }
  if (!listening) throw new Error(`Vite did not become ready at ${url}`)
  desktop = spawn(electron, ['.'], {
    stdio: 'inherit',
    env: { ...process.env, MORPHEUS_DESKTOP_DEV_URL: url },
  })
  desktop.on('exit', code => stop(code || 0))
} catch (error) {
  process.stderr.write(`${error.message}\n`)
  stop(1)
}
