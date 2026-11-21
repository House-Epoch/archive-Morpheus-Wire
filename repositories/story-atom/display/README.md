---
permalink: luna-portal/repos/story-atom/display/readme
title: README
type: note
---

# Story Atom embeddable UI

Two standalone pieces any app (the Electron app, the website, other tools) can install and use.
The research app in `ui/navigator-app` is just one host of them.

| Package | What it is | Demo |
|---|---|---|
| `@storyatom/graph-navigator` | **Graph Navigator** — the whole graph plane: physics graph, horizontal time bar, vertical "in view" slider, visibility tracks (solo / hide per level and type), detail panel | `cd packages/graph-navigator && npm run dev` (port 5181) |
| `@storyatom/source-view` | **Source View** — the source text with colour-coded time-point / reasoning-window divisions | `cd packages/source-view && npm run dev` (port 5182) |

## Install

```bash
npm install "file:../storyatom-research/packages/graph-navigator"
npm install "file:../storyatom-research/packages/source-view"
```
(Run `npm run build` inside each package first; publish to a registry later if needed.)

## Use

```ts
import { GraphNavigator } from '@storyatom/graph-navigator';
import '@storyatom/graph-navigator/style.css';
import { SourceView } from '@storyatom/source-view';
import '@storyatom/source-view/style.css';

const nav = new GraphNavigator(document.querySelector('#graph')!, {
  onWindow: (lo, hi) => source.focus(lo, hi),   // time window moved
  onSelect: node => console.log(node),          // node picked
});
await nav.load(graph);                          // { timepoints, nodes, edges }

const source = new SourceView(document.querySelector('#text')!, text, graph.timepoints, i => nav.setWindow(i));
source.setMode('spec25');                       // 'spec25' = time points, 'engine' = reasoning window
```

Live streaming: `nav.addTimepoint(tp)`, `nav.addNode(n)`, `nav.addEdge(e)`.

The container must have a height. Styles are scoped (`.sa-graph-navigator`, `.sa-source-view`) and never reset the host page.
Regenerate demo data: `node packages/make_samples.mjs`.