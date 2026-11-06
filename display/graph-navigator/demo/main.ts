// Standalone demo: the Graph Navigator alone, fed a sample graph. This is all a host app needs.
// /?demo=media opens a small pictured story instead (characters, locations and time point media).
import { GraphNavigator, type Graph } from '../src/index';
import sample from './sample.json';
import { mediaStory } from './media';

const nav = new GraphNavigator(document.getElementById('nav')!, {
  onWindow: (lo, hi) => console.log('window', lo, hi),
  onSelect: n => console.log('select', n),
});
const params = new URLSearchParams(location.search);
nav.load(params.get('demo') === 'media' ? mediaStory() : sample as Graph);
// Browser checks drive the demo from the console.
(window as unknown as { nav: GraphNavigator }).nav = nav;
