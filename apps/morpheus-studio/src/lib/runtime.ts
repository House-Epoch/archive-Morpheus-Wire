function trimTrailingSlashes(url: string): string {
  return url.replace(/\/+$/, '');
}

export function resolveBrowserBaseUrl(
  explicit: string | undefined,
  fallback: string,
): string {
  if (explicit && explicit.trim()) {
    return trimTrailingSlashes(explicit.trim());
  }

  if (typeof window === 'undefined') {
    return fallback;
  }

  return trimTrailingSlashes(window.location.origin);
}

export function isElectronHost(): boolean {
  return typeof navigator !== 'undefined' && /Electron/i.test(navigator.userAgent || '');
}
