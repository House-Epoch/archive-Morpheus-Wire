const AUTH_GUARD_STORAGE_KEY = 'morpheus-auth-guard-v1';
const MAX_FAILED_ATTEMPTS = 5;
const LOCKOUT_WINDOW_MS = 10 * 60 * 1000;

interface AuthGuardRecord {
  failedAttempts: number;
  lockedUntil: number | null;
}

export interface AuthProtectionState {
  failedAttempts: number;
  remainingAttempts: number;
  isLocked: boolean;
  lockedUntil: number | null;
  message: string | null;
}

function normalizeEmail(email: string) {
  return email.trim().toLowerCase();
}

function readStore(): Record<string, AuthGuardRecord> {
  if (typeof window === 'undefined') {
    return {};
  }

  try {
    const raw = window.localStorage.getItem(AUTH_GUARD_STORAGE_KEY);
    if (!raw) {
      return {};
    }
    const parsed = JSON.parse(raw);
    return typeof parsed === 'object' && parsed ? parsed as Record<string, AuthGuardRecord> : {};
  } catch {
    return {};
  }
}

function writeStore(store: Record<string, AuthGuardRecord>) {
  if (typeof window === 'undefined') {
    return;
  }
  window.localStorage.setItem(AUTH_GUARD_STORAGE_KEY, JSON.stringify(store));
}

function formatMinutesRemaining(lockedUntil: number) {
  const remainingMs = Math.max(lockedUntil - Date.now(), 0);
  const remainingMinutes = Math.max(Math.ceil(remainingMs / 60000), 1);
  return `${remainingMinutes} minute${remainingMinutes === 1 ? '' : 's'}`;
}

export function getAuthProtectionState(email: string): AuthProtectionState {
  const normalized = normalizeEmail(email);
  if (!normalized) {
    return {
      failedAttempts: 0,
      remainingAttempts: MAX_FAILED_ATTEMPTS,
      isLocked: false,
      lockedUntil: null,
      message: null,
    };
  }

  const store = readStore();
  const record = store[normalized];
  if (!record) {
    return {
      failedAttempts: 0,
      remainingAttempts: MAX_FAILED_ATTEMPTS,
      isLocked: false,
      lockedUntil: null,
      message: null,
    };
  }

  if (record.lockedUntil && record.lockedUntil <= Date.now()) {
    delete store[normalized];
    writeStore(store);
    return {
      failedAttempts: 0,
      remainingAttempts: MAX_FAILED_ATTEMPTS,
      isLocked: false,
      lockedUntil: null,
      message: null,
    };
  }

  const remainingAttempts = Math.max(MAX_FAILED_ATTEMPTS - record.failedAttempts, 0);
  return {
    failedAttempts: record.failedAttempts,
    remainingAttempts,
    isLocked: Boolean(record.lockedUntil && record.lockedUntil > Date.now()),
    lockedUntil: record.lockedUntil,
    message:
      record.lockedUntil && record.lockedUntil > Date.now()
        ? `Too many sign-in attempts. Try again in ${formatMinutesRemaining(record.lockedUntil)}.`
        : remainingAttempts < MAX_FAILED_ATTEMPTS
        ? `${remainingAttempts} sign-in attempt${remainingAttempts === 1 ? '' : 's'} remaining before temporary lockout.`
        : null,
  };
}

export function registerAuthFailure(email: string): AuthProtectionState {
  const normalized = normalizeEmail(email);
  const store = readStore();
  const current = store[normalized] ?? { failedAttempts: 0, lockedUntil: null };
  const failedAttempts = current.failedAttempts + 1;
  const lockedUntil = failedAttempts >= MAX_FAILED_ATTEMPTS ? Date.now() + LOCKOUT_WINDOW_MS : null;
  store[normalized] = { failedAttempts, lockedUntil };
  writeStore(store);
  return getAuthProtectionState(normalized);
}

export function clearAuthFailures(email: string) {
  const normalized = normalizeEmail(email);
  if (!normalized) {
    return;
  }
  const store = readStore();
  delete store[normalized];
  writeStore(store);
}

export function getPasswordPolicyIssues(password: string, email: string) {
  const issues: string[] = [];
  const normalizedEmail = normalizeEmail(email);
  if (password.length < 12) {
    issues.push('Use at least 12 characters.');
  }
  if (!/[A-Z]/.test(password)) {
    issues.push('Include an uppercase letter.');
  }
  if (!/[a-z]/.test(password)) {
    issues.push('Include a lowercase letter.');
  }
  if (!/[0-9]/.test(password)) {
    issues.push('Include a number.');
  }
  if (!/[^A-Za-z0-9]/.test(password)) {
    issues.push('Include a symbol.');
  }
  if (normalizedEmail && password.toLowerCase().includes(normalizedEmail.split('@')[0] || '')) {
    issues.push('Do not include your email name in the password.');
  }
  return issues;
}

export function isPasswordRecoveryLocation() {
  if (typeof window === 'undefined') {
    return false;
  }

  const url = new URL(window.location.href);
  if (url.searchParams.get('type') === 'recovery') {
    return true;
  }

  const hash = url.hash.startsWith('#') ? url.hash.slice(1) : url.hash;
  const hashParams = new URLSearchParams(hash);
  return hashParams.get('type') === 'recovery';
}

export function clearRecoveryLocation() {
  if (typeof window === 'undefined') {
    return;
  }

  const url = new URL(window.location.href);
  url.hash = '';
  if (url.searchParams.get('type') === 'recovery') {
    url.searchParams.delete('type');
  }
  window.history.replaceState({}, document.title, `${url.pathname}${url.search}`);
}
