import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

afterEach(() => cleanup());

if (typeof window !== 'undefined') {
  const entries = new Map<string, string>();
  try {
    if (!window.localStorage) throw new Error('localStorage unavailable');
  } catch {
    Object.defineProperty(window, 'localStorage', {
      configurable: true,
      value: {
        get length() { return entries.size; },
        key: (index: number) => [...entries.keys()][index] ?? null,
        getItem: (key: string) => entries.get(key) ?? null,
        setItem: (key: string, value: string) => entries.set(key, String(value)),
        removeItem: (key: string) => entries.delete(key),
        clear: () => entries.clear(),
      },
    });
  }
}

if (typeof Blob !== 'undefined' && !Blob.prototype.text && typeof FileReader !== 'undefined') {
  Object.defineProperty(Blob.prototype, 'text', {
    configurable: true,
    value(this: Blob) {
      return new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result ?? ''));
        reader.onerror = () => reject(reader.error ?? new Error('Unable to read Blob text'));
        reader.readAsText(this);
      });
    },
  });
}
