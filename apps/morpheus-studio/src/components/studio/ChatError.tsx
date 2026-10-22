import { useState } from 'react';
import { ChevronDown, ChevronUp, RotateCcw, X } from 'lucide-react';

/**
 * A failed director turn in the chat. The message wraps to the chat's width (long
 * paths and tracebacks included), Retry sits under it, and it can be minimized to
 * one line or dismissed.
 */
export function ChatError({ message, onRetry, onDismiss, retryDisabled = false }: {
  message: string;
  onRetry: () => void;
  onDismiss: () => void;
  retryDisabled?: boolean;
}) {
  const [minimized, setMinimized] = useState(false);
  return (
    <div className={`studio-error${minimized ? ' is-minimized' : ''}`} role="alert" data-testid="chat-error">
      <div className="studio-error-head">
        <p className="studio-error-text" data-testid="chat-error-text">{message}</p>
        <div className="studio-error-controls">
          <button
            type="button"
            aria-label={minimized ? 'Expand error' : 'Minimize error'}
            aria-expanded={!minimized}
            onClick={() => setMinimized((m) => !m)}
            data-testid="chat-error-minimize"
          >
            {minimized ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronUp size={14} aria-hidden="true" />}
          </button>
          <button type="button" aria-label="Dismiss error" onClick={onDismiss} data-testid="chat-error-dismiss">
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      </div>
      {minimized ? null : (
        <div className="studio-error-actions">
          <button type="button" className="studio-error-retry" onClick={onRetry} disabled={retryDisabled} data-testid="chat-error-retry">
            <RotateCcw size={13} aria-hidden="true" />Retry
          </button>
        </div>
      )}
    </div>
  );
}
