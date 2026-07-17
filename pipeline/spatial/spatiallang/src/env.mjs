import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

function decodeValue(raw) {
  const value = raw.trim();
  if (value.length >= 2 && value[0] === '"' && value.at(-1) === '"') {
    try {
      return JSON.parse(value);
    } catch {
      return value.slice(1, -1);
    }
  }
  if (value.length >= 2 && value[0] === "'" && value.at(-1) === "'") {
    return value.slice(1, -1);
  }
  return value;
}

export function loadPrivateEnv(rootDir) {
  const loadedKeys = new Set();
  for (const name of ['.env', '.env.txt']) {
    const filePath = resolve(rootDir, name);
    if (!existsSync(filePath)) continue;

    const lines = readFileSync(filePath, 'utf8').split(/\r?\n/u);
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith('#')) continue;
      const match = /^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$/u.exec(trimmed);
      if (!match) continue;
      const [, key, rawValue] = match;
      if (process.env[key] === undefined) {
        process.env[key] = decodeValue(rawValue);
      }
      loadedKeys.add(key);
    }
  }
  return loadedKeys;
}

