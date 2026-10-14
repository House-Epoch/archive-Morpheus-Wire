import './tour.css';

/** Bottom-left on every screen: a small red ring with a question mark that replays the guided tour. */
export function HelpButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" className="mw-help" onClick={onClick} aria-label="Help: take the guided tour again" data-testid="help-button">
      <span className="mw-help-mark" aria-hidden="true">?</span>
      <span className="mw-help-tip" role="tooltip">Anytime you need help, click this button</span>
    </button>
  );
}
