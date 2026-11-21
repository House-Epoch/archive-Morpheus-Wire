import crypto from 'node:crypto';
import { isEntityUlid } from '@morpheus/contracts';

const CROCKFORD = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

/**
 * Generates a monotonic-time + CSPRNG 26-character Crockford Base32 ULID.
 * @param {number} [nowMs=Date.now()]
 * @returns {string}
 */
export function generateUlid(nowMs = Date.now()) {
  let time = Math.max(0, Math.floor(nowMs));
  const timeChars = new Array(10);
  for (let i = 9; i >= 0; i -= 1) {
    timeChars[i] = CROCKFORD[time % 32];
    time = Math.floor(time / 32);
  }
  const bytes = crypto.randomBytes(16);
  let randChars = '';
  for (let i = 0; i < 16; i += 1) {
    randChars += CROCKFORD[bytes[i] & 31];
  }
  return `${timeChars.join('')}${randChars}`;
}

/**
 * Generates a rename-proof Class Lexicon entity ID (`ent_<26-char-ULID>`).
 * @returns {string}
 */
export function generateEntityId() {
  return `ent_${generateUlid()}`;
}

/**
 * Generates an opaque non-entity card ID (`card_<26-char-ULID>` or custom prefix).
 * @param {string} [prefix='card']
 * @returns {string}
 */
export function generateCardId(prefix = 'card') {
  const cleanPrefix = String(prefix).replace(/[^a-z0-9_]/gi, '_').toLowerCase() || 'card';
  if (cleanPrefix === 'ent') {
    throw new TypeError('Card ID prefix cannot be "ent"; "ent_" is reserved for Class Lexicon entities');
  }
  return `${cleanPrefix}_${generateUlid()}`;
}

export { isEntityUlid };
