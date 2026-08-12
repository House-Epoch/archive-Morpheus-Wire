import { useState } from 'react';
import { Bell, BellOff } from 'lucide-react';

/**
 * "Tell me when this needs me."
 *
 * A project parked at a gate is waiting on a person, and nothing on screen
 * reaches that person once they close the tab. This is the control that does:
 * on, and an email goes out when a phase reaches its gate, then again every
 * five days until they come back and approve it.
 *
 * Colour carries the state because the icon alone does not: a bell is a bell
 * whether or not it is armed. Green is on, yellow is off — and the tooltip
 * says which in words, because colour alone is not a label for anyone who
 * cannot distinguish the two.
 */

export interface GateNotifyBellProps {
  enabled: boolean;
  /** Resolves when the preference has been persisted. */
  onToggle(next: boolean): Promise<void> | void;
  disabled?: boolean;
}

export function GateNotifyBell({ enabled, onToggle, disabled = false }: GateNotifyBellProps) {
  const [busy, setBusy] = useState(false);
  const [hovered, setHovered] = useState(false);

  const label = enabled
    ? 'Email reminders are on. You will hear from us when this project needs you, and every 5 days until you do.'
    : 'Email reminders are off. This project will wait quietly at each step.';

  const handleClick = async () => {
    if (busy || disabled) return;
    setBusy(true);
    try {
      await onToggle(!enabled);
    } finally {
      setBusy(false);
    }
  };

  return (
    <span
      className="gate-bell-wrap"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <button
        type="button"
        className={`gate-bell${enabled ? ' gate-bell--on' : ' gate-bell--off'}`}
        onClick={() => void handleClick()}
        disabled={disabled || busy}
        // The accessible name states the state AND the action, so a screen
        // reader never has to infer either from the colour.
        aria-label={enabled ? 'Turn off email reminders for this project' : 'Turn on email reminders for this project'}
        aria-pressed={enabled}
        data-testid="gate-notify-bell"
        data-enabled={enabled ? 'true' : 'false'}
      >
        {enabled ? <Bell size={15} aria-hidden="true" /> : <BellOff size={15} aria-hidden="true" />}
      </button>

      {hovered ? (
        <span role="tooltip" className="gate-bell-tooltip" data-testid="gate-notify-bell-tooltip">
          {label}
        </span>
      ) : null}
    </span>
  );
}
