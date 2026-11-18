import { outputKind } from './CleanViews';

export type OutputView = 'cut' | 'shots';

const VIEWS: ReadonlyArray<{ id: OutputView; label: string; title: string }> = [
  { id: 'cut', label: 'Edit', title: 'Timeline, pages and balloons' },
  { id: 'shots', label: 'Shots', title: 'Shots, audio timing and run state' },
];

/** The selected output for Production and Delivery; in Production, Edit or Shots for it. */
export function OutputStrip({ outputs, activeId, view, onSelectOutput, onView }: {
  outputs: ReadonlyArray<{ id: string; name: string; output: string }>;
  activeId: string | null;
  /** null in Delivery, which has no sub-views. */
  view: OutputView | null;
  onSelectOutput: (id: string) => void;
  onView: (view: OutputView) => void;
}) {
  return (
    <div className="mw-outstrip" data-testid="output-strip">
      <label className="mw-outpick">
        <span className="cc-sr">Output</span>
        <select value={activeId ?? ''} aria-label="Output" data-testid="v2-output-select" onChange={e => onSelectOutput(e.target.value)}>
          {!activeId ? <option value="">Output</option> : null}
          {outputs.map(o => <option key={o.id} value={o.id}>{o.name} · {outputKind(o.output)}</option>)}
        </select>
      </label>
      {view ? (
        <div className="mw-seg" role="group" aria-label="Production view">
          {VIEWS.map(v => (
            <button key={v.id} type="button" aria-pressed={view === v.id} title={v.title} data-testid={'output-view-' + v.id}
              className={view === v.id ? 'is-on' : ''} onClick={() => onView(v.id)}>
              {v.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
