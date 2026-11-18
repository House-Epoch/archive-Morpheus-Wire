import { outputKind } from './CleanViews';

export type OutputView = 'cut' | 'shots' | 'deliver';

const VIEWS: ReadonlyArray<{ id: OutputView; label: string; title: string }> = [
  { id: 'cut', label: 'Cut', title: 'Watch and edit this output' },
  { id: 'shots', label: 'Shots', title: 'Prepare and generate shots' },
  { id: 'deliver', label: 'Deliver', title: 'Checks and the finished package' },
];

/** The Output tab's own bar: which output, then Cut / Shots / Deliver for it. */
export function OutputStrip({ outputs, activeId, view, onSelectOutput, onView }: {
  outputs: ReadonlyArray<{ id: string; name: string; output: string }>;
  activeId: string | null;
  view: OutputView;
  onSelectOutput: (id: string) => void;
  onView: (view: OutputView) => void;
}) {
  return (
    <div className="mw-outstrip" data-testid="output-strip">
      <label className="mw-outpick">
        <span className="cc-sr">Output</span>
        <select value={activeId ?? ''} aria-label="Output" data-testid="v2-output-select" onChange={e => onSelectOutput(e.target.value)}>
          {!activeId ? <option value="">Choose an output</option> : null}
          {outputs.map(o => <option key={o.id} value={o.id}>{o.name} · {outputKind(o.output)}</option>)}
        </select>
      </label>
      <div className="mw-seg" role="group" aria-label="Output view">
        {VIEWS.map(v => (
          <button key={v.id} type="button" aria-pressed={view === v.id} title={v.title} data-testid={'output-view-' + v.id}
            className={view === v.id ? 'is-on' : ''} onClick={() => onView(v.id)}>
            {v.label}
          </button>
        ))}
      </div>
    </div>
  );
}
