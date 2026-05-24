import { toast } from 'sonner';

const FULL_ERROR_TOAST_DURATION_MS = 15_000;

export function errorMessageFromUnknown(error: unknown, fallback = 'Unknown error'): string {
  if (error instanceof Error) {
    const message = error.message.trim();
    const cause =
      error.cause && error.cause !== error
        ? errorMessageFromUnknown(error.cause, '')
        : '';
    return [message || fallback, cause ? `Cause: ${cause}` : '']
      .filter(Boolean)
      .join('\n');
  }

  if (typeof error === 'string') {
    return error.trim() || fallback;
  }

  if (error && typeof error === 'object') {
    try {
      return JSON.stringify(error, null, 2);
    } catch {
      return fallback;
    }
  }

  return fallback;
}

export function showFullErrorToast(
  title: string,
  error: unknown,
  options: {
    fallback?: string;
    id?: string | number;
    duration?: number;
  } = {},
): string {
  const description = errorMessageFromUnknown(error, options.fallback);
  toast.error(title, {
    id: options.id,
    description,
    duration: options.duration ?? FULL_ERROR_TOAST_DURATION_MS,
    closeButton: true,
    className: 'mw-full-error-toast',
    descriptionClassName: 'mw-toast-description',
  });
  return description;
}
