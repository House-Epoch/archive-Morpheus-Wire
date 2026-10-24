import { Component, type ReactNode } from 'react';
import { reportClientError } from './api';
import { RefNote } from './ChatMessage';

type Props = { children: ReactNode };
type State = { failed: boolean; ref: string | null };

/**
 * Catches a render error in the Studio body: it reports the error to the operator's log, then shows a calm card with
 * the ref code (when the log answers) and a reload button. The header stays up.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, ref: null };

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true };
  }

  componentDidCatch(error: Error) {
    void reportClientError({ kind: 'render_error', message: error.message, path: window.location.pathname })
      .then(ref => { if (ref) this.setState({ ref }); });
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="st-empty st-crash" role="alert" data-testid="studio-crash">
        <strong>This part of the Studio stopped working.</strong>
        <p>Reloading usually brings it back.</p>
        {this.state.ref ? <RefNote code={this.state.ref} /> : null}
        <button type="button" className="cc-btn-quiet" onClick={() => window.location.reload()}>Reload</button>
      </div>
    );
  }
}
