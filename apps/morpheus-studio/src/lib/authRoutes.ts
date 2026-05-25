export const AUTH_ACTION_PATH = '/auth/action';
export const AUTH_CONFIRM_PATH = '/auth/confirm';
export const AUTH_RESET_PATH = '/update-password';

export interface AuthLocationState {
  pathname: string;
  code: string | null;
  confirmationUrl: string | null;
  tokenHash: string | null;
  type: string | null;
  nextPath: string;
  error: string | null;
  errorCode: string | null;
  errorDescription: string | null;
  isActionPath: boolean;
  isConfirmPath: boolean;
  isResetPath: boolean;
}

function getHashParams(url: URL) {
  return new URLSearchParams(url.hash.startsWith('#') ? url.hash.slice(1) : url.hash);
}

function getParam(search: URLSearchParams, hash: URLSearchParams, name: string) {
  return search.get(name) ?? hash.get(name);
}

function decodeMessage(value: string | null) {
  if (!value) {
    return null;
  }

  try {
    return decodeURIComponent(value.replace(/\+/g, ' '));
  } catch {
    return value;
  }
}

export function normalizeAppPath(value: string | null | undefined) {
  if (!value) {
    return '/';
  }

  if (typeof window === 'undefined') {
    return value.startsWith('/') ? value : '/';
  }

  try {
    const resolved = new URL(value, window.location.origin);
    if (resolved.origin !== window.location.origin) {
      return '/';
    }
    return `${resolved.pathname}${resolved.search}${resolved.hash}` || '/';
  } catch {
    return value.startsWith('/') ? value : '/';
  }
}

export function buildAppRedirect(pathname: string, params: Record<string, string | undefined> = {}) {
  if (typeof window === 'undefined') {
    return pathname;
  }

  const url = new URL(pathname, window.location.origin);
  Object.entries(params).forEach(([key, value]) => {
    if (!value) {
      return;
    }
    url.searchParams.set(key, value);
  });
  return url.toString();
}

export function replaceBrowserPath(nextPath: string) {
  if (typeof window === 'undefined') {
    return;
  }

  const normalized = normalizeAppPath(nextPath);
  const target = new URL(normalized, window.location.origin);
  window.history.replaceState({}, document.title, `${target.pathname}${target.search}${target.hash}`);
}

export function readAuthLocationState(): AuthLocationState {
  if (typeof window === 'undefined') {
    return {
      pathname: '/',
      code: null,
      confirmationUrl: null,
      tokenHash: null,
      type: null,
      nextPath: '/',
      error: null,
      errorCode: null,
      errorDescription: null,
      isActionPath: false,
      isConfirmPath: false,
      isResetPath: false,
    };
  }

  const url = new URL(window.location.href);
  const hashParams = getHashParams(url);
  const pathname = url.pathname || '/';

  return {
    pathname,
    code: url.searchParams.get('code'),
    confirmationUrl: url.searchParams.get('confirmation_url'),
    tokenHash: getParam(url.searchParams, hashParams, 'token_hash'),
    type: getParam(url.searchParams, hashParams, 'type'),
    nextPath: normalizeAppPath(getParam(url.searchParams, hashParams, 'next')),
    error: decodeMessage(getParam(url.searchParams, hashParams, 'error')),
    errorCode: decodeMessage(getParam(url.searchParams, hashParams, 'error_code')),
    errorDescription: decodeMessage(getParam(url.searchParams, hashParams, 'error_description')),
    isActionPath: pathname === AUTH_ACTION_PATH,
    isConfirmPath: pathname === AUTH_CONFIRM_PATH,
    isResetPath: pathname === AUTH_RESET_PATH,
  };
}

export const LEGAL_PATH_PREFIX = '/legal/';

export function readLegalDoc(): string | null {
  if (typeof window === 'undefined') {
    return null;
  }
  const { pathname } = window.location;
  if (!pathname.startsWith(LEGAL_PATH_PREFIX)) {
    return null;
  }
  const slug = pathname.slice(LEGAL_PATH_PREFIX.length).replace(/\/+$/, '').toLowerCase();
  return slug || null;
}
