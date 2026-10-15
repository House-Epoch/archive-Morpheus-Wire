/**
 * A connector card's own status: a green (connected) or red (not connected) light with a small "Status" label,
 * and, when connected, a small red "revoke" text button under it.
 */
export function StatusLight({ on, onRevoke, busy = false, name }: { on: boolean; onRevoke?: () => void; busy?: boolean; name: string }) {
  return (
    <span className="cc-light-wrap">
      <span className={'cc-light ' + (on ? 'is-on' : 'is-off')}>
        <i aria-hidden="true" />Status<span className="cc-sr">: {on ? 'connected' : 'not connected'}</span>
      </span>
      {on && onRevoke ? <button type="button" className="cc-revoke" disabled={busy} onClick={onRevoke} aria-label={'Revoke ' + name}>revoke</button> : null}
    </span>
  );
}
