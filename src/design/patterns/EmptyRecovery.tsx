import { Action } from '../primitives/Action';

/** Layer 4 Pattern: Zero-ghost-copy compact empty or error recovery block. */
export function EmptyRecovery({
  status,
  actionLabel,
  onAction,
  isAlert = false,
  testId,
}: {
  status: string;
  actionLabel?: string;
  onAction?: () => void;
  isAlert?: boolean;
  testId?: string;
}) {
  return (
    <div className="st-empty" role={isAlert ? 'alert' : 'status'} data-testid={testId}>
      <strong>{status}</strong>
      {actionLabel && onAction ? (
        <Action variant="primary" onClick={onAction}>
          {actionLabel}
        </Action>
      ) : null}
    </div>
  );
}
