import { readAuthLocationState, replaceBrowserPath } from './authRoutes';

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
  try {
    window.localStorage.setItem(AUTH_GUARD_STORAGE_KEY, JSON.stringify(store));
  } catch {
    // Storage blocked (Safari "Block all cookies", quota) — the guard runs
    // during render via getAuthProtectionState, so a throw here would
    // white-screen the sign-in gate. Degrade to no persistence instead.
  }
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

export interface PasswordRuleState {
  label: string;
  satisfied: boolean;
}

export function getPasswordPolicyState(password: string, email: string): PasswordRuleState[] {
  const normalizedEmail = normalizeEmail(email);
  const emailLocal = normalizedEmail ? normalizedEmail.split('@')[0] : '';
  return [
    { label: 'At least 12 characters', satisfied: password.length >= 12 },
    { label: 'An uppercase letter (A–Z)', satisfied: /[A-Z]/.test(password) },
    { label: 'A lowercase letter (a–z)', satisfied: /[a-z]/.test(password) },
    { label: 'A number (0–9)', satisfied: /[0-9]/.test(password) },
    { label: 'A symbol (e.g. ! @ # $)', satisfied: /[^A-Za-z0-9]/.test(password) },
    {
      label: 'Does not contain your email name',
      satisfied: !emailLocal || !password.toLowerCase().includes(emailLocal),
    },
  ];
}

export function getPasswordPolicyIssues(password: string, email: string) {
  return getPasswordPolicyState(password, email)
    .filter((rule) => !rule.satisfied)
    .map((rule) => rule.label);
}

export function isPasswordRecoveryLocation() {
  const location = readAuthLocationState();
  return location.type === 'recovery' || location.isResetPath;
}

export function clearRecoveryLocation(nextPath = '/') {
  replaceBrowserPath(nextPath);
}
