/** A connector card's own status: a green (connected) or red (not connected) light with a small "Status" label. */
export function StatusLight({ on }: { on: boolean }) {
  return (
    <span className={'cc-light ' + (on ? 'is-on' : 'is-off')}>
      <i aria-hidden="true" />Status<span className="cc-sr">: {on ? 'connected' : 'not connected'}</span>
    </span>
  );
}
