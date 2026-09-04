import { getClientBuild, getClientUserId } from './clientIdentity';
import { toast } from 'sonner';

const FULL_ERROR_TOAST_DURATION_MS = 15_000;
const ERROR_REPORT_MESSAGE_LIMIT = 8_000;

async function copyTextToClipboard(text: string): Promise<void> {
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  if (typeof document === 'undefined') {
    throw new Error('Clipboard is unavailable in this environment.');
  }

  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.setAttribute('readonly', '');
  textarea.style.position = 'fixed';
  textarea.style.left = '-9999px';
  document.body.appendChild(textarea);
  textarea.select();
  try {
    if (!document.execCommand('copy')) {
      throw new Error('Clipboard copy command failed.');
    }
  } finally {
    document.body.removeChild(textarea);
  }
}

async function reportToastErrorToAdminConsole(
  title: string,
  description: string,
  metadata: Record<string, unknown> = {},
): Promise<void> {
  const baseUrl = import.meta.env.VITE_API_URL || '';
  const response = await fetch(`${baseUrl}/api/client-errors`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      error_message: `${title}\n\n${description}`.slice(0, ERROR_REPORT_MESSAGE_LIMIT),
      url: typeof window !== 'undefined' ? window.location.href : undefined,
      user_id: getClientUserId(),
      metadata: {
        build: getClientBuild(),
        source: 'full_error_toast',
        title,
        fullMessage: description,
        ...metadata,
      },
    }),
  });
  if (!response.ok) {
    throw new Error(`Admin Console report failed with HTTP ${response.status}`);
  }
}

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
    reportMetadata?: Record<string, unknown>;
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
    action: {
      label: 'Copy',
      onClick: () => {
        void copyTextToClipboard(`${title}\n\n${description}`)
          .then(() => {
            toast.success('Error copied', { duration: 2_000 });
          })
          .catch((copyError) => {
            toast.error('Copy failed', {
              description: errorMessageFromUnknown(copyError, 'Clipboard unavailable.'),
              duration: 4_000,
            });
          });
      },
    },
    cancel: {
      label: 'Report',
      onClick: () => {
        void reportToastErrorToAdminConsole(title, description, options.reportMetadata)
          .then(() => {
            toast.success('Error reported to Admin Console', { duration: 3_000 });
          })
          .catch((reportError) => {
            toast.error('Report failed', {
              description: errorMessageFromUnknown(reportError, 'Could not send the error report.'),
              duration: 5_000,
              closeButton: true,
            });
          });
      },
    },
  });
  return description;
}
