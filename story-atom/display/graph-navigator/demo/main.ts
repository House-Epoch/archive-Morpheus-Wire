// Standalone demo: the Graph Navigator alone, fed a sample graph. This is all a host app needs.
import { GraphNavigator, type Graph } from '../src/index';
import sample from './sample.json';

const nav = new GraphNavigator(document.getElementById('nav')!, {
  onWindow: (lo, hi) => console.log('window', lo, hi),
  onSelect: n => console.log('select', n),
});
nav.load(sample as Graph);
