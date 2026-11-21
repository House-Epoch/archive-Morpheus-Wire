// Standalone demo: the Source View alone. Click a time point to focus it.
import { SourceView, type SourceMode } from '../src/index';
import sample from './sample.json';

const g = sample as { source: { text: string }; timepoints: { id: string; index: number; label: string; start?: number; end?: number }[] };
const info = document.getElementById('info')!;
const sv: SourceView = new SourceView(document.getElementById('src')!, g.source.text, g.timepoints, i => sv.focus(i, i));
const mode = (m: SourceMode) => { sv.setMode(m); info.textContent = sv.info; };
document.querySelectorAll<HTMLElement>('[data-mode]').forEach(b => b.onclick = () => mode(b.dataset.mode as SourceMode));
mode('spec25'); sv.focus(0, 0);
