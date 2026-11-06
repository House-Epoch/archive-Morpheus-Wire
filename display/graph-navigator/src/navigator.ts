// Story Atom · Graph Navigator — the one UI component embedded in Story Atom itself.
//
// Layout: d3-force, heavily damped with a cooling schedule, so the graph settles to a standstill
// (Obsidian-style) and only re-warms briefly when something changes.
// Time points and beats are ordinary nodes that look like every other node; the only difference
// is behaviour: they line up horizontally along the bottom (beats one row above, stretched over
// the time points they span). Their spacing follows how many points are in view.
// Labels run their own small collision solver: when you focus a node, its neighbours' labels push
// apart until nothing overlaps (with leader lines), and recondense when focus leaves.
// Rendering: PixiJS (WebGL). User focus changes ease; loads/live updates enter fully visible.
import { Application, Container, Graphics, Sprite, Texture, Text, TextStyle, CanvasTextMetrics } from 'pixi.js';
import { forceSimulation, forceLink, forceManyBody, forceCollide, forceY, type Simulation, type SimulationNodeDatum } from 'd3-force';
import { animate } from 'motion';
import './graph-navigator.css';
import { type Graph, type GNode, type GEdge, type TimePoint, type NodeMedia, type NavigatorViewState, type Level, LEVELS, LEVEL_NAMES, LEVEL_HUE, levelOf, typeName, typeHue, esc } from './types';
import { isCast, canMerge, otherNames, mergeConfirmHtml, identitiesHtml, type PanelIdentity } from './identities';
import { detailHtml, type PanelLink, type PanelView } from './panel';
import { clickMark, opensPanel, type ClickMark } from './clicks';
import { shownIn, asMode, DEFAULT_MODE, MODE_LABELS, MODE_HINTS, type ViewMode } from './modes';
import { SIZE, naturalRadius, drawnRadius, dialogueSize, rowScale, tierRank, isExtra, sharedScale, fitScale, areaScale, freeGaps, frameBox, mediaBand, tpMediaSize, ringTarget, isTimePointNote, type Extent } from './sizing';
import { dialogueChain, fitLines, flowCards, bubbleBox, bubbleLines, bubbleSizeForWidth, BUBBLE } from './dialogue';
export type { PanelIdentity, PanelName } from './identities';

const TP = 'TIME_POINT';
const isBeat = (t: string) => /(^|\.)BEAT$/.test(t);
const isDialogue = (t: string) => /(^|\.)dialogue$/i.test(t);
// Cast and prop pictures sit in circles like their dots; places and time points keep the picture's own shape.
const isRoundFrame = (t: string) => isCast(t) || /(^|\.)props?$/i.test(t);
/**
 * A node's title: a sub-location named after its parents ("The Last Light Bar – The Last Light Bar – kitchen") shows its own
 * part ("Kitchen"); its parent is drawn above it.
 */
const shortTitle = (label: string) => {
  const parts = label.split(/\s+[–—-]\s+/).filter((p, i, a) => p && p !== a[i - 1]);
  const own = parts.length > 1 ? parts[parts.length - 1] : label;
  return own.charAt(0).toUpperCase() + own.slice(1);
};
/** The height kept free above the timeline for the transcript of dialogue, under the characters and locations. */
const TRANSCRIPT_ROOM = 110;
/** The top of the stage kept clear for the Focus / Detailed toggle and a name above the highest node. */
const TOP_SAFE = 84;
// A picture or bubble dimmed by another node's focus stays readable: it never fades below `floor` (a fade-out still reaches 0).
const dimFloor = (a: number, floor: number, gain = 5) => Math.max(a, Math.min(floor, a * gain));
/** A speech bubble's shape: as wide as its tier size, its line wrapped and cut to fit; `text` is false when only its number fits. */
interface Bubble { L: string; w: number; h: number; text: boolean; wrap: number }
interface N extends SimulationNodeDatum {
  id: string; type: string; label: string; level: Level | 'T'; props?: Record<string, unknown>;
  // d3 owns SimulationNodeDatum.index; timeline positions must never share that field.
  timeIndex?: number; thumbnail_url?: string; thumbnail_ratio?: number | null; media?: NodeMedia[]; act: number; deg: number; linear: boolean;
  sdeg?: number; r: number; a: number; tx?: number; bx0?: number; bx1?: number; lw?: number; lh?: number;
  /** What sized this node when the layout last settled (its connections, and whether it was an extra), held through live updates. */
  held?: { deg: number; extra: boolean };
}
interface FrameImage {
  url: string; image: HTMLImageElement; container: Container; sprite: Sprite; mask: Graphics; texture?: Texture;
}
interface L { source: N; target: N; kind?: string; tp: boolean }

export interface NavigatorOptions {
  onWindow?: (lo: number, hi: number) => void;
  onSelect?: (n: { id: string; type: string; index?: number } | null) => void;
  onViewChange?: () => void;
  /**
   * Rename a node from its details panel (a pencil beside the name). The host writes the name and resolves once it is saved; a
   * rejection's message is shown under the name and the field stays open. Without this option no pencil is shown.
   */
  onRename?: (n: { id: string; type: string; label: string }, name: string) => Promise<void>;
  /**
   * Merge two characters into one person: drag character `a` onto character `into`, then confirm in the details panel. The host
   * writes the merge and resolves once it is saved; a rejection's message is shown in the confirm. Without this option a drop does
   * nothing new.
   */
  onMerge?: (a: { id: string; type: string; label: string }, into: { id: string; type: string; label: string }) => Promise<void>;
  /** Unlink one name from the identity it was merged into (the Unlink beside it under Identities); a rejection's message shows there. */
  onUnmerge?: (member: { id: string; label: string }) => Promise<void>;
  /**
   * A node's identity group (its own name first, then every other name it goes by, its areas and disguises). The details panel shows
   * the other names, where each name appears, the areas and the disguises, and lists a character's other names under Identities.
   */
  identityOf?: (id: string) => PanelIdentity | null;
  /**
   * The verbatim script text of these time points (by id), for "Show script" in the details panel. Without this option the panel
   * offers no script text; a rejection shows "The script could not be loaded."
   */
  sourceLines?: (timepoints: string[]) => Promise<Record<string, string>>;
}

const hsl = (h: number, s: number, l: number) => {
  s /= 100; l /= 100;
  const k = (n: number) => (n + h / 30) % 12, a = s * Math.min(l, 1 - l);
  const f = (n: number) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return (Math.round(f(0) * 255) << 16) | (Math.round(f(8) * 255) << 8) | Math.round(f(4) * 255);
};
// Time point notes are for the model only (Nik 2026-10-28): they never enter the navigator, so they are never drawn, listed or counted.
const withoutNotes = (g: Graph): Graph => g.nodes.some(isTimePointNote) ? { ...g, nodes: g.nodes.filter(n => !isTimePointNote(n)) } : g;
const nodeHue = (n: N) => n.type === TP ? 0 : typeHue(n.type);
const nodeSat = (n: N, act: boolean) => n.type === TP ? (act ? 85 : 35) : act ? 82 : 20;

export class GraphNavigator {
  private static nextSidebarId = 1;
  private app = new Application();
  private world = new Container();
  private edgeG = new Graphics();
  private nodeG = new Graphics();
  /** The story-order links between lines of dialogue, drawn over the graph's nodes and under the titles. */
  private chainG = new Graphics();
  private frameLayer = new Container();
  private frameImages = new Map<string, FrameImage>();
  private leaderG = new Graphics();
  private labels = new Container();
  private topG = new Graphics();
  private topText = new Text({ text: '', style: { fontFamily: 'Segoe UI', fontSize: 10, fill: 0x161922, wordWrap: true, breakWords: true, wordWrapWidth: 160, lineHeight: 13 }, resolution: 3 });
  private topNum = new Text({ text: '', style: { fontFamily: 'Segoe UI', fontSize: 10, fontWeight: '700', fill: 0xffffff }, resolution: 3 });
  private labelPool: Text[] = [];
  private labOff = new Map<string, { ox: number; oy: number }>();
  private sim!: Simulation<N, L>;
  private nodes = new Map<string, N>();
  private links: L[] = [];
  private adj = new Map<string, Set<string>>();
  private tps: N[] = [];
  private W = 800; private H = 600;

  center = 0; span = 6; anchored = true;
  hiddenLevels = new Set<string>(); hiddenTypes = new Set<string>(); hiddenNodes = new Set<string>(); solo = new Set<string>();
  selected: N | null = null; hover: N | null = null;
  /** Focus (the default) or Detailed: which kinds of node are on screen (modes.ts). */
  mode: ViewMode = DEFAULT_MODE;
  // Nodes a mode switch hid: drawn while they fade out, then dropped.
  private fading = new Set<N>();
  // Nodes that have had a place in the layout, so a mode switch can bring them back where they were.
  private placed = new Set<string>();

  private el: { modes: HTMLElement; stage: HTMLElement; vis: HTMLElement; detail: HTMLElement; sidebar: HTMLElement; toggle: HTMLButtonElement; bar: HTMLElement; track: HTMLElement; win: HTMLElement; span: HTMLInputElement; spanVal: HTMLElement; hud: HTMLElement };
  private panelOpen = false;
  private ready: Promise<void>;
  private keepLayout = false;
  private stableIds = new Set<string>();
  private windowStart: number | null = null;
  private settleAt = 0;
  private lastFrameAt = 0;
  private nodeDragActive = false;
  private timelineDragActive = false;

  constructor(private root: HTMLElement, private opts: NavigatorOptions = {}) {
    root.classList.add('sa-graph-navigator');
    const sidebarId = `gn-sidebar-${GraphNavigator.nextSidebarId++}`;
    root.innerHTML = `
    <div data-layout class="gn-layout h-full bg-ink-900 text-[12px] text-ink-100">
      <div class="relative grid min-h-0 grid-cols-[52px_1fr] grid-rows-[1fr_60px]">
        <div class="flex flex-col items-center gap-2 border-r border-ink-700 bg-ink-950/60 py-3">
          <input data-span type="range" min="1" max="20" value="6" aria-label="Time points in view" class="gn-vrange flex-1">
          <div class="flex flex-col items-center leading-tight">
            <span data-spanval class="text-sm font-bold tabular-nums text-focus">6</span>
            <span class="text-[10px] font-semibold tracking-wide text-ink-100">in view</span>
          </div>
        </div>
        <div data-stage class="relative min-h-0 overflow-hidden bg-[radial-gradient(ellipse_at_50%_35%,#141c38_0%,#0b1020_65%)]">
          <div data-hud class="pointer-events-none absolute left-4 top-3 z-10 text-[11px] text-ink-300"></div>
          <div data-modes role="radiogroup" aria-label="View" class="gn-modes absolute left-1/2 top-3 z-10 flex -translate-x-1/2 gap-0.5 rounded-full bg-ink-950/85 p-0.5 text-[13px] font-medium shadow-lg shadow-black/40">
            ${(Object.keys(MODE_LABELS) as ViewMode[]).map(m => `<button type="button" role="radio" data-mode="${m}" aria-checked="false" title="${MODE_HINTS[m]}" class="gn-mode h-8 rounded-full px-4 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-focus">${MODE_LABELS[m]}</button>`).join('')}
          </div>
        </div>
        <div class="border-t border-r border-ink-700 bg-ink-950/60"></div>
        <div data-bar class="relative cursor-pointer select-none border-t border-ink-700 bg-ink-950/60">
          <div data-track class="absolute inset-x-8 top-1/2 h-[3px] -translate-y-1/2 rounded-full bg-ink-700"></div>
          <div data-win title="Drag to move the window; drag an edge to resize it" style="height:14px;background:rgba(92,200,255,.14);border:1px solid rgba(92,200,255,.55);touch-action:none" class="absolute top-1/2 -translate-y-1/2 cursor-grab rounded-full active:cursor-grabbing">
            <div style="position:absolute;left:6px;right:6px;top:50%;height:3px;transform:translateY(-50%);border-radius:9999px;background:rgba(92,200,255,.8);pointer-events:none"></div>
            <div data-win-edge="l" style="position:absolute;left:-4px;top:-5px;bottom:-5px;width:10px;cursor:ew-resize"></div>
            <div data-win-edge="r" style="position:absolute;right:-4px;top:-5px;bottom:-5px;width:10px;cursor:ew-resize"></div>
          </div>
        </div>
      </div>
      <div class="gn-sidebar-rail flex justify-center border-l border-ink-700 bg-ink-950/60 pt-3">
        <button data-panel-toggle type="button" aria-controls="${sidebarId}" aria-expanded="false" aria-label="Show graph sidebar" title="Show graph sidebar" class="grid size-6 place-items-center rounded-md border border-ink-700 bg-ink-800 text-ink-300 transition-colors hover:border-ink-500 hover:text-ink-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-focus">
          <svg data-chevron viewBox="0 0 24 24" class="size-4 transition-transform duration-200" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 6-6 6 6 6"/></svg>
        </button>
      </div>
      <aside id="${sidebarId}" data-sidebar aria-label="Graph sidebar" class="gn-sidebar grid min-h-0 grid-rows-[auto_1fr] border-l border-ink-700 bg-ink-850">
        <section data-vis class="max-h-[55vh] overflow-auto border-b border-ink-700 p-3"></section>
        <section data-detail class="min-h-0 overflow-auto" hidden></section>
      </aside>
    </div>`;
    const q = (s: string) => root.querySelector(`[data-${s}]`) as HTMLElement;
    this.el = { modes: q('modes'), stage: q('stage'), vis: q('vis'), detail: q('detail'), sidebar: q('sidebar'), toggle: q('panel-toggle') as HTMLButtonElement, bar: q('bar'), track: q('track'), win: q('win'), span: q('span') as HTMLInputElement, spanVal: q('spanval'), hud: q('hud') };
    this.setPanelOpen(false); this.renderModes();
    this.ready = this.init();
  }

  // ───────────────────────────────────────────── setup
  private async init() {
    await this.app.init({ resizeTo: this.el.stage, antialias: true, backgroundAlpha: 0, resolution: window.devicePixelRatio || 1, autoDensity: true });
    this.el.stage.appendChild(this.app.canvas);
    this.world.addChild(this.edgeG, this.frameLayer, this.nodeG, this.chainG, this.leaderG, this.labels, this.topG, this.topText, this.topNum); this.topText.anchor.set(0.5, 0.5); this.topNum.anchor.set(0.5, 0.5);
    this.app.stage.addChild(this.world);
    this.sim = forceSimulation<N, L>([])
      .alphaDecay(0.035).velocityDecay(0.6).alphaMin(0.002)
      .force('link', forceLink<N, L>([]).id(d => d.id).distance(l => l.tp ? 0 : 56).strength(l => l.tp ? 0 : 0.35))
      .force('charge', forceManyBody<N>().strength(-46).distanceMax(240).theta(0.9))
      .force('collide', forceCollide<N>(d => this.collideR(d)).iterations(2))
      // characters hold their row firmly, so the transcript of lines below them keeps its room
      .force('level', forceY<N>(d => this.levelY(d)).strength(d => !this.anchored ? 0 : isDialogue(d.type) ? 0.3 : /prop/i.test(d.type) ? 0.5 : isCast(d.type) ? 0.6 : 0.28))
      .force('time', (alpha: number) => this.timeForce(alpha))
      .force('gimbal', () => this.gimbal());
    this.measure();
    // A resize redraws at once (canvas, timeline); the layout re-runs once the size stops changing, so an animated panel (one
    // resize per frame) does not restart the layout on every frame of its slide.
    let relayout = 0;
    new ResizeObserver(() => {
      const before=[this.W,this.H];this.measure();
      if(before[0]===this.W&&before[1]===this.H)return;
      this.placeLinear(true);this.renderBar(false);
      clearTimeout(relayout);relayout=window.setTimeout(()=>{this.userLayoutChange();this.reheat(0.2);},150);
    }).observe(this.el.stage);
    this.sim.on('end',()=>{if(this.nodeDragActive||this.timelineDragActive)return;this.freezeLayout();this.opts.onViewChange?.();});
    this.app.ticker.add(() => this.frame());
    this.bindInput();
  }
  /** The Focus / Detailed toggle's box in stage coordinates (centre and size), measured with the stage. */
  private modesBox: { x: number; y: number; w: number; h: number } | null = null;
  private measure() {
    const r=this.el.stage.getBoundingClientRect();if(!r.width||!r.height)return;
    this.W=r.width;this.H=r.height;
    const m=this.el.modes.getBoundingClientRect();
    this.modesBox=m.width?{x:m.left-r.left+m.width/2,y:m.top-r.top+m.height/2,w:m.width,h:m.height}:null;
    // Sidebar changes resize the element without a window resize. Keep the backing
    // canvas in the same coordinate space used for drawing and pointer hit tests.
    if(this.app.screen.width!==this.W||this.app.screen.height!==this.H)this.app.renderer.resize(this.W,this.H);
  }
  private get tpY() { return this.H - 34; }
  private get beatY() { return this.H - 70; }

  // ───────────────────────────────────────────── data
  async load(g: Graph, view?: NavigatorViewState) {
    await this.ready; g = withoutNotes(g);
    this.clearDetailScrollRestore();
    this.sim.stop();this.keepLayout=false;this.stableIds.clear();this.settleAt=0;this.lastFrameAt=0;this.holdSizes=false;
    for (const id of this.frameImages.keys()) this.releaseFrame(id);
    this.nodes.clear(); this.links = []; this.adj.clear(); this.tps = []; this.labOff.clear();
    this.selected = this.hover = null; this.world.position.set(0, 0); this.world.scale.set(1);
    this.scriptText.clear(); this.scriptWait.clear(); this.scriptFailed.clear(); this.panelKeys.clear(); this.panelKeysNode = undefined; this.lastClick = null;
    const saved=view?.version===1?view:undefined;
    const strings=(v:unknown)=>Array.isArray(v)?v.filter((x):x is string=>typeof x==='string'):[];
    const finite=(v:unknown,fallback:number)=>typeof v==='number'&&Number.isFinite(v)?v:fallback;
    this.span=Math.max(1,Math.round(finite(saved?.span,6)));this.windowStart=null;
    this.hiddenLevels=new Set(strings(saved?.hiddenLevels));this.hiddenTypes=new Set(strings(saved?.hiddenTypes));
    this.hiddenNodes=new Set(strings(saved?.hiddenNodes));this.solo=new Set(strings(saved?.solo));this.open=new Set(strings(saved?.expanded));
    // The mode a saved view names, else the one already chosen (Focus on a new navigator).
    if(saved?.mode)this.mode=asMode(saved.mode);this.fading.clear();this.placed.clear();this.renderModes();
    this.anchored=saved?.anchored!==false;this.setPanelOpen(saved?.panelOpen===true,false);this.measure();
    g.timepoints.forEach(t => this.addTimepoint(t, true));
    g.nodes.forEach(n => this.addNode(n, true));
    g.edges.forEach(e => this.addEdge(e, true));
    const centerNode=typeof saved?.centerId==='string'?this.nodes.get(saved.centerId):undefined;
    this.center=Math.max(0,Math.min(Math.round(centerNode?.timeIndex??finite(saved?.center,Math.floor((this.span-1)/2))),Math.max(0,this.tps.length-1)));
    if(saved){
      const anchor=typeof saved.anchor?.timepoint==='string'?this.nodes.get(saved.anchor.timepoint):undefined;
      this.windowStart=Math.max(0,Math.round(anchor?.timeIndex!=null?anchor.timeIndex-finite(saved.anchor?.offset,0):finite(saved.windowStart,0)));
      const [lo,hi]=this.windowRange();
      if(this.center<lo||this.center>hi)this.center=lo+Math.max(0,Math.min(hi-lo,Math.round(finite(saved.center,lo)-finite(saved.windowStart,lo))));
    }
    cancelAnimationFrame(this.gRaf);this.gRaf=0;this.gTarget=null;this.gPos=this.center;
    this.selected=typeof saved?.selected==='string'?this.nodes.get(saved.selected)??null:null;
    this.world.position.set(finite(saved?.camera?.x,0),finite(saved?.camera?.y,0));
    this.world.scale.set(Math.max(0.1,Math.min(10,finite(saved?.camera?.scale,1))));
    this.el.span.value=String(this.span);this.el.spanVal.textContent=String(this.span);
    this.commit(0,true);
    this.placeLinear(true);
    const restored: {n:N;fx:N['fx'];fy:N['fy']}[]=[];
    const sx=this.W/Math.max(1,finite(saved?.viewport?.width,this.W)),sy=this.H/Math.max(1,finite(saved?.viewport?.height,this.H));
    for(const point of Array.isArray(saved?.layout)?saved.layout:[]){
      const n=this.nodes.get(point?.id);if(!n||n.linear||!Number.isFinite(point.x)||!Number.isFinite(point.y))continue;
      restored.push({n,fx:n.fx,fy:n.fy});n.x=n.fx=point.x*sx;n.y=n.fy=point.y*sy;
      if(Number.isFinite(point.ox)&&Number.isFinite(point.oy))this.labOff.set(n.id,{ox:point.ox!,oy:point.oy!});
    }
    this.snapAppearance();this.frame();this.refreshCollide();
    this.sim.alpha(saved?0.3:1);for(let i=0;i<(saved?40:220);i++)this.sim.tick();
    for(const {n,fx,fy} of restored){n.fx=fx;n.fy=fy;n.vx=n.vy=0;}
    this.placeLinear(true);this.snapAppearance();this.frame();this.freezeLayout(undefined, !restored.length);   // a restored view keeps its saved spots
    this.restoreDetailScroll(Math.max(0,finite(saved?.detailScroll,0)));this.el.vis.scrollTop=Math.max(0,finite(saved?.tracksScroll,0));
    for(const list of this.el.vis.querySelectorAll<HTMLElement>('[data-scroll-key]'))list.scrollTop=Math.max(0,finite(saved?.trackListScroll?.[list.dataset.scrollKey!],0));
  }
  // Reconcile streamed snapshots without replacing existing node objects, camera or selection.
  async sync(g: Graph) {
    await this.ready; g = withoutNotes(g);
    const [oldLo]=this.windowRange(),centerId=this.tps[this.center]?.id,centerOffset=this.center-oldLo;
    const anchor=this.selected?.type===TP&&this.inWindow(this.selected.timeIndex!)?this.selected.id:centerId??this.tps[oldLo]?.id;
    const anchorOffset=(anchor?this.nodes.get(anchor)?.timeIndex??oldLo:oldLo)-oldLo;
    const oldStableIds=new Set(this.sim.nodes().map(n=>n.id));
    const oldPositions=new Map(this.sim.nodes().filter(n=>!n.linear).map(n=>[n.id,{x:n.x,y:n.y,fx:n.fx,fy:n.fy}]));
    const oldTimepoints=this.tps.map(t=>t?.id),oldSelected=this.selected?.id;
    const keep=new Set([...g.nodes,...g.timepoints].map(n=>n.id));
    let removed=false;
    for(const id of this.nodes.keys())if(!keep.has(id)){
      this.releaseFrame(id);this.nodes.delete(id);this.adj.delete(id);this.labOff.delete(id);removed=true;
      if(this.selected?.id===id)this.selected=null;if(this.hover?.id===id)this.hover=null;
    }
    const edgeKeys=new Set(g.edges.map(e=>JSON.stringify([e.source,e.target,e.kind||''])));
    const retained=this.links.filter(e=>keep.has(e.source.id)&&keep.has(e.target.id)&&edgeKeys.has(JSON.stringify([e.source.id,e.target.id,e.kind||''])));
    if(retained.length!==this.links.length||removed){
      this.links=retained;
      for(const n of this.nodes.values()){n.deg=0;this.adj.set(n.id,new Set());}
      for(const e of retained){this.adj.get(e.source.id)!.add(e.target.id);this.adj.get(e.target.id)!.add(e.source.id);e.source.deg++;e.target.deg++;}
      removed=true;
    }
    this.tps=[];
    for (const t of g.timepoints) {
      const n = this.nodes.get(t.id);
      if (n) { Object.assign(n,{label:t.label,timeIndex:t.index,thumbnail_url:t.thumbnail_url,thumbnail_ratio:t.thumbnail_ratio,media:t.media,props:t.props??{start:t.start,end:t.end}});this.tps[t.index]=n; } else this.addTimepoint(t, true);
    }
    const fresh: N[] = [];let changedKinds=false;
    for (const d of g.nodes) {
      const n = this.nodes.get(d.id);
      if (n) {
        changedKinds ||= n.type!==d.type;
        if(n.linear&&!isBeat(d.type)){n.fx=n.fy=undefined;}
        Object.assign(n,d,{level:levelOf(d.type),linear:isBeat(d.type),props:d.props,thumbnail_url:d.thumbnail_url});
      } else { this.addNode(d, true); fresh.push(this.nodes.get(d.id)!); }
    }
    const nl = this.links.length;
    for (const e of g.edges) this.addEdge(e, true);
    const timelineChanged=this.tps.length!==oldTimepoints.length||this.tps.some((t,i)=>t?.id!==oldTimepoints[i]);
    if (!removed && !fresh.length && this.links.length === nl && !timelineChanged && !changedKinds) { this.renderVis();this.renderDetail();return; }
    // Keep the same viewport anchor when appending/reordering timepoints, not the new end of the timeline.
    this.windowStart=Math.max(0,anchor?(this.nodes.get(anchor)?.timeIndex??oldLo+anchorOffset)-anchorOffset:oldLo);
    this.center=Math.max(0,Math.min(centerId?this.nodes.get(centerId)?.timeIndex??this.center:this.center,Math.max(0,this.tps.length-1)));
    const [lo,hi]=this.windowRange();
    if(this.center<lo||this.center>hi)this.center=lo+Math.max(0,Math.min(hi-lo,centerOffset));
    this.sim.stop();this.keepLayout=false;this.settleAt=0;
    this.commit(0,true);this.placeLinear(true);this.snapAppearance();this.refreshCollide();
    const pinned:{n:N;fx:N['fx'];fy:N['fy']}[]=[];
    for(const [id,p] of oldPositions){
      const n=this.nodes.get(id);if(!n||n.linear)continue;
      pinned.push({n,fx:p.fx,fy:p.fy});n.x=n.fx=p.x;n.y=n.fy=p.y;n.vx=n.vy=0;
    }
    // Settle only additions around fixed existing nodes; never replay a global entrance/reheat.
    this.sim.alpha(0.3);for(let i=0;i<40;i++)this.sim.tick();
    for(const {n,fx,fy} of pinned){n.fx=fx;n.fy=fy;n.vx=n.vy=0;}
    this.snapAppearance();this.freezeLayout(oldStableIds);
    if(oldSelected&&!this.selected)this.opts.onSelect?.(null);
  }
  addTimepoint(t: TimePoint, quiet = false) {
    const n: N = { id: t.id, type: TP, label: t.label, level: 'T', timeIndex: t.index, thumbnail_url: t.thumbnail_url,thumbnail_ratio:t.thumbnail_ratio,media:t.media, act: 0, deg: 0, r: 0, a: 0, linear: true,
      props: t.props??{ start: t.start, end: t.end } };
    n.fx = n.tx = this.tpTargetX(t.index); n.fy = this.tpY;
    this.nodes.set(t.id, n); this.tps[t.index] = n; this.adj.set(t.id, new Set());
    if (!quiet) this.commit(0.35);
  }
  addNode(d: GNode, quiet = false) {
    if (this.nodes.has(d.id)) return;
    const n: N = { ...d, level: levelOf(d.type), act: 0, deg: 0, r: 0, a: 0, x: this.W / 2, y: this.H / 2, linear: isBeat(d.type) };
    this.nodes.set(d.id, n); this.adj.set(d.id, new Set());
    if (!quiet) this.commit(0.35);
  }
  addEdge(e: GEdge, quiet = false) {
    const a = this.nodes.get(e.source), b = this.nodes.get(e.target);
    if (!a || !b || this.adj.get(a.id)!.has(b.id)) return;
    this.links.push({ source: a, target: b, kind: e.kind ?? (e as any).relation, tp: a.type === TP || b.type === TP });
    this.adj.get(a.id)!.add(b.id); this.adj.get(b.id)!.add(a.id); a.deg++; b.deg++;
    const tp = a.type === TP ? a : b.type === TP ? b : null, o = tp === a ? b : a;   // new nodes grow next to their first time point
    if (tp && !o.linear && o.deg === 1) { o.x = (tp.tx ?? 0) + (Math.random() - .5) * 40; o.y = this.levelY(o) + (Math.random() - .5) * 20; }
    if (!quiet) this.commit(0.25);
  }
  private commit(heat: number, passive = false, keepSpots = false) {
    this.computeActivity();
    // dialogue in story order (dialogue.ts): each line's number in the whole story, and the line it follows
    const chain = dialogueChain([...this.nodes.values()].filter(n => isDialogue(n.type)).map(n => ({ id: n.id, tp: this.tpOf(n) })));
    this.dseq = chain.seq; this.dprev = chain.prev;
    this.titleCut.clear();   // a new layout gives every name its full length again
    // extras (sizing.ts isExtra): characters in under 5% of the story's time points, counted across the whole story
    const total = this.tps.filter(Boolean).length;
    // while sizes are held (a settled layout taking live updates), a node keeps the extra status it settled with
    this.extras = new Set([...this.nodes.values()].filter(n => isCast(n.type) && (this.holdSizes && n.held ? n.held.extra : isExtra(this.timePointsOf(n), total))).map(n => n.id));
    // time scope: only time points in view, and nodes touching them, exist in the layout
    const vis = [...this.nodes.values()].filter(n => this.visible(n) && this.inScope(n)), visSet = new Set(vis);
    for (const n of vis) this.fading.delete(n);
    // re-entering: start beside its in-view time points (a mode switch keeps the spot a node already had)
    for (const n of vis) if (!n.linear && n.r < 0.5 && !(keepSpots && this.placed.has(n.id))) {
      let sx = 0, c = 0; for (const id of this.adj.get(n.id)!) { const t = this.nodes.get(id)!; if (t.type === TP && this.inWindow(t.timeIndex!)) { sx += t.tx!; c++; } }
      if (c) { n.x = sx / c + (Math.random() - .5) * 30; n.y = this.levelY(n) + (Math.random() - .5) * 20; n.vx = n.vy = 0; }
    }
    for (const n of this.nodes.values()) if (!visSet.has(n) && !this.fading.has(n)) { n.r = 0; n.a = 0; this.labOff.delete(n.id); }
    for (const n of vis) if (!n.linear) this.placed.add(n.id);
    this.sim.nodes(vis);
    // spread to fill the frame: fewer nodes in scope -> stronger repulsion, so they use the whole space
    const free = vis.filter(n => !n.linear).length || 1, area = this.W * (this.floorY - 20);
    (this.sim.force('charge') as ReturnType<typeof forceManyBody<N>>).strength(-Math.max(30, Math.min(600, area / free / 9)) * (this.anchored ? 1 : 0.4)).distanceMax(Math.max(this.W, this.H));
    (this.sim.force('link') as ReturnType<typeof forceLink<N, L>>).distance(l => l.tp ? 0 : Math.max(40, Math.min(160, Math.sqrt(area / free) * 0.9)));
    (this.sim.force('link') as ReturnType<typeof forceLink<N, L>>).links(this.links.filter(l => visSet.has(l.source) && visSet.has(l.target)));
    this.el.span.max = String(Math.max(1, this.tps.length));
    this.computeActivity(); this.placeLinear(); this.renderBar(!passive); this.renderVis(); this.renderDetail();
    this.reheat(heat);
  }
  // collision includes the node's label box, so text gets room too
  private scrollV = 0;
  private _tk = 0;
  private gimbal() {
    this._tk++;
    // timeline speed = mean movement of in-view time points this tick (smoothed)
    let mv = 0, c = 0;
    for (const t of this.tps) if (t) { const p = (t as any)._px ?? t.fx!; mv += Math.abs(t.fx! - p); (t as any)._px = t.fx; c++; }
    this.scrollV = this.scrollV * 0.8 + (c ? mv / c : 0) * 0.2;
    const boost = Math.min(5, 1 + this.scrollV * 0.6), VMAX = 1.6, HMAX = 12 + this.scrollV * 4; void boost;
    for (const n of this.sim.nodes()) {
      if (n.linear || n.type === TP || n.fx != null) continue;
      // catch-up: when scrolling, pull harder toward where the timeline is heading
      if (this.anchored && n.tx != null) { const tgt = Math.max(30, Math.min(this.W - 30, n.tx)); n.x! += (tgt - n.x!) * (0.05 + Math.min(0.2, this.scrollV * 0.05)); }
      n.vx! *= 0.9; n.vy! *= 0.85;
      if (Math.abs(n.vx!) < 0.05) n.vx = 0;
      if (Math.abs(n.vy!) < 0.08) n.vy = 0;
      const sp = isDialogue(n.type) ? 1.5 : 1;
      n.vy = Math.max(-VMAX * sp, Math.min(VMAX * sp, n.vy!));
      n.vx = Math.max(-HMAX * sp, Math.min(HMAX * sp, n.vx!));
    }
    // the transcript first, so the rules below step other nodes out of its way
    this.placeBubbles();
    const dl = this.sim.nodes().filter(n => isDialogue(n.type) && n.a > .05);
    // actions/props vs bubbles: 5px clearance, drop to the first open spot below (re-checked against every bubble)
    // no node covers a bubble. The transcript sits under the characters and locations (placeBubbles), and they keep above the
    // room it needs; actions, props and the rest drop below any bubble they would cover, re-checked against every bubble.
    const CLR = 5, others = this.sim.nodes().filter(n => !n.linear && n.type !== TP && !isDialogue(n.type) && n.a > .05);
    for (const n of others) {
      const r = this.extent(n);
      if (this.overTranscript(n)) {
        // above the transcript's measured height, and below the page top with room for its name (the top wins if both cannot)
        const ceil = this.floorY - Math.max(TRANSCRIPT_ROOM, this.transcriptH + 16) - r, roof = TOP_SAFE + r;
        if (this.anchored && n.y! > ceil) { n.y = ceil; if (n.vy! > 0) n.vy = 0; }
        if (n.y! < roof) { n.y = roof; if (n.vy! < 0) n.vy = 0; }
        continue;
      }
      for (let pass = 0; pass < 6; pass++) {
        let moved = false;
        for (const D of dl) {
          const b = this.bb(D), hx = b.w / 2 + r + CLR, hy = b.h / 2 + r + CLR;
          if (Math.abs(n.x! - D.x!) < hx && Math.abs(n.y! - D.y!) < hy) { n.y = D.y! + hy; if (n.vy! < 0) n.vy = 0; moved = true; }
        }
        if (!moved) break;
      }
    }
    // characters and locations never overlap each other: a touching pair parts sideways, half each
    const big = this.sim.nodes().filter(n => !n.linear && n.a > .05 && this.overTranscript(n)), reach = big.map(n => this.extent(n));
    for (let it = 0; it < 3; it++) for (let i = 0; i < big.length; i++) for (let j = i + 1; j < big.length; j++) {
      const A = big[i], B = big[j], need = reach[i] + reach[j] + 8;
      const dx = B.x! - A.x!, dy = B.y! - A.y!, d = Math.hypot(dx, dy);
      if (d >= need) continue;
      const ux = d > 1e-6 ? dx / d : 1, uy = d > 1e-6 ? dy / d : 0, m = (need - d) / 2;
      A.x! -= ux * m; A.y! -= uy * m; B.x! += ux * m; B.y! += uy * m;
    }
    // the page: no free node's dot, picture or circle runs past the stage's edges
    for (const n of this.sim.nodes()) {
      if (n.linear || n.fx != null || isDialogue(n.type)) continue;
      const r = this.extent(n) + 6;
      if (n.x! < r) { n.x = r; if (n.vx! < 0) n.vx = 0; } else if (n.x! > this.W - r) { n.x = this.W - r; if (n.vx! > 0) n.vx = 0; }
    }
    // media floor: nothing sits on the time point media along the bottom (a hard limit, like the rules below)
    if (this.anchored) for (const n of this.sim.nodes()) {
      if (n.linear || n.fx != null || isDialogue(n.type)) continue;
      const lim = this.floorY - this.extent(n);
      if (n.y! > lim) { n.y = lim; if (n.vy! > 0) n.vy = 0; }
    }
    // sub-location rule: a location inside another sits below its parent
    const ilinks = ((this.sim.force('link') as any)?.links?.() ?? []) as L[];
    for (const l of ilinks) {
      if (!/inside/i.test(l.kind ?? '')) continue;
      const ch = l.source, p = l.target; if (p.y == null) continue;
      const floor = p.y + p.r + ch.r + 14;
      if (ch.y! < floor) { ch.y = floor; if (ch.vy! < 0) ch.vy = 0; }
    }
    // enactor rule: action.y >= enactor.y + both radii + 6
    const links = ((this.sim.force('link') as any)?.links?.() ?? []) as L[];
    for (const l of links) {
      if (!/done_by/i.test(l.kind ?? '')) continue;
      const act = l.source, who = l.target; if (!/action/i.test(act.type) || who.y == null) continue;
      const floor = who.y + who.r + act.r + 6;
      if (act.y! < floor) { act.y = floor; if (act.vy! < 0) act.vy = 0; }
    }
  }
  /**
   * The transcript (dialogue.ts flowCards): every line sits in story order in a column under its time point, columns flowing left
   * to right and wrapping only at the page's edge, the first row just under the characters in view. Placed outright, not pushed by
   * forces, every tick and every frame (sizes keep easing after the layout freezes), so no bubble ever covers another.
   */
  private placeBubbles() {
    const dl = this.sim.nodes().filter(n => isDialogue(n.type) && this.dseq.has(n.id))
      .sort((a, b) => this.dseq.get(a.id)! - this.dseq.get(b.id)!);
    if (!dl.length) return;
    const cards = dl.map(n => { const b = this.bb(n), i = this.tpOf(n), t = this.anchored ? this.tps[i] : undefined;
      return { id: n.id, tp: i, x: t?.fx ?? n.x!, w: b.w, h: b.h }; });
    const base = this.anchored ? 50 + 0.62 * (this.floorY - 50) : this.H * 0.6;
    let under = 0;   // just under the lowest character or location in view
    for (const n of this.sim.nodes()) if (n.act > 0 && n.a > .05 && this.overTranscript(n)) under = Math.max(under, n.y! + this.extent(n) + 12);
    const bottom = this.anchored ? this.floorY : this.H - 24;
    let top = Math.min(Math.max(base, under), bottom - 40);
    let spots = flowCards(cards, top, this.W);
    // rows that would run past the bottom move up as a block, never above the stage's top; the characters and locations keep
    // above the transcript's measured height (gimbal)
    let low = 0; for (const c of cards) low = Math.max(low, spots.get(c.id)!.y + c.h / 2);
    this.transcriptH = low - top;
    if (low > bottom) { top = Math.max(70, top - (low - bottom)); spots = flowCards(cards, top, this.W); }
    for (const n of dl) { const p = spots.get(n.id)!; n.x = p.x; n.y = p.y; n.vx = n.vy = 0; }
  }
  /** Main-cast characters and locations sit above the transcript; every other kind may sit below it. */
  private overTranscript(n: N) { return (isCast(n.type) && !this.extras.has(n.id)) || /location|place|setting/i.test(n.type); }
  /** Names cut shorter to fit (drawLabels), kept cut until the layout changes. */
  private titleCut = new Set<string>();
  /** Characters drawn as extras (sizing.ts isExtra), and how many of the story's time points a node is in. */
  private extras = new Set<string>();
  private timePointsOf(n: N) { let c = 0; for (const id of this.adj.get(n.id) ?? []) if (this.nodes.get(id)?.type === TP) c++; return c; }
  /** Each line of dialogue's number in story order, and the line spoken just before it (dialogue.ts). */
  private dseq = new Map<string, number>(); private dprev = new Map<string, string>();
  private tpOf(n: N) { let b = -1; for (const id of this.adj.get(n.id) ?? []) { const t = this.nodes.get(id); if (t?.type === TP && (b < 0 || t.timeIndex! < b)) b = t.timeIndex!; } return b; }
  // Speech bubbles (dialogue.ts): a 4:1 card with the area of the dialogue tier's size, the line wrapped at a fixed 12 px and cut
  // with an ellipsis to the lines the card holds; the bubble in focus grows to show more of it. Measured with the renderer's own
  // text metrics, cached per line and wrap width (whole 4 px steps, so easing sizes do not re-measure every frame).
  private bubbleStyles = new Map<number, TextStyle>();
  private bubbleFits = new Map<string, { key: string; L: string; lines: number }>();
  private bubbleStyle(wrap: number) {
    let st = this.bubbleStyles.get(wrap);
    if (!st) { st = new TextStyle({ fontFamily: 'Segoe UI', fontSize: BUBBLE.font, lineHeight: BUBBLE.lineHeight, wordWrap: true, breakWords: true, wordWrapWidth: wrap }); this.bubbleStyles.set(wrap, st); }
    return st;
  }
  private bb(n: N): Bubble {
    const box = bubbleBox(Math.max(4, n.r)), w = Math.max(16, box.w), h = Math.max(12, box.h), fits = bubbleLines(box);
    if (!fits) return { L: '', w, h, text: false, wrap: 0 };
    const wrap = Math.floor((w - BUBBLE.padX * 2) / 4) * 4, focus = n === this.hover || n === this.selected, max = focus ? BUBBLE.focusLines : fits;
    const key = `${wrap}|${max}|${n.label}`;
    let fit = this.bubbleFits.get(n.id);
    if (fit?.key !== key) {
      const style = this.bubbleStyle(wrap), count = (s: string) => CanvasTextMetrics.measureText(s, style).lines.length;
      const L = fitLines(n.label, max, count);
      fit = { key, L, lines: Math.max(1, count(L)) }; this.bubbleFits.set(n.id, fit);
    }
    // the card keeps its size; the bubble in focus grows taller when its line needs more room
    return { L: fit.L, w, h: Math.max(h, focus ? fit.lines * BUBBLE.lineHeight + BUBBLE.padY * 2 : 0), text: true, wrap };
  }
  // A character dragged toward a merge passes over the others (no collision), so the one it is dropped on stays put.
  private collideR(d: N) { if (d === this.mergeDrag) return 0; if (isDialogue(d.type)) return this.bb(d).h / 2 + 4; return d.linear ? 0 : Math.max(d.r + 3, (d.lw ?? 0) * 0.6, (d.lh ?? 0) + d.r); }
  private refreshCollide() { (this.sim.force('collide') as ReturnType<typeof forceCollide<N>>).radius(d => this.collideR(d)); }
  private reheat(a: number) { if (!this.keepLayout&&this.sim&&this.sim.alpha()<a)this.sim.alpha(a).restart(); }
  private snapAppearance() {
    const focus=this.selected??this.hover,near=focus?this.scopedNeighbours(focus):null;
    this.band=this.bandTarget();this.refreshGaps(true);
    for(const n of this.sim.nodes()){
      n.r=this.targetR(n);
      n.a=focus&&n!==focus&&!near!.has(n.id)?0.12:n.act?0.95:0.28;
    }
  }

  // ───────────────────────────────────────────── sizing (sizing.ts; Nik 2026-10-28)
  // Each node's free gap (distance to the nearest other node's edge), refreshed four times a second. Together they set one shared
  // scale for every in-view node; sizes ease toward natural size x scale, so tiers and connections keep their order at every zoom.
  private gaps = new Map<string, number>(); private gapsAt = 0; private collideAt = new Map<string, number>(); private scale = 1;
  /** The size that fills a bubble's slot in the transcript, and the size of the smallest character in view, which no bubble outgrows. */
  private bubbleWant = 0; private smallestCharacter = Infinity;
  /** The height the transcript of dialogue takes now (placeBubbles). */
  private transcriptH = 0;
  /** The height the time point media along the bottom take now (eased), so the graph above keeps clear of them. */
  private band = 0;
  /**
   * Nodes whose free space sets the shared scale: in view, not on the timeline, not speech bubbles. Bubbles take their size from
   * the same scale (their tier) but part among themselves (gimbal), so one tight run of lines cannot shrink the whole graph.
   */
  // Small dots (props and everything else) are left out too: they part by collision, and a crowd of them must not shrink the
  // characters, locations and bubbles of a Detailed view.
  private sized(n: N) { return n.act > 0 && !n.linear && n.type !== TP && !isDialogue(n.type) && tierRank(n.type, this.extras.has(n.id)) >= 2; }
  /** The radius a node eases toward: time points keep their marker; every other kind is its tier size x the shared scale. */
  private targetR(n: N) {
    if (n.type === TP) return n.act ? 7 : 4;
    if (!n.act) return 2.6;
    const natural = naturalRadius({ type: n.type, connections: this.connectionsOf(n), extra: this.extras.has(n.id) });
    return isDialogue(n.type) ? dialogueSize(natural, this.scale, this.bubbleWant, this.smallestCharacter) : drawnRadius(natural, this.scale);
  }
  /** The largest radius the stage leaves room for: a node never outgrows the free area above the time point media. */
  private room() { return Math.max(8, Math.min(256, this.W * 0.45, (this.floorY - 44) * 0.5)); }
  /** How far a node reaches from its centre (its picture, its bubble, or its dot). */
  private extent(n: N) {
    if (isDialogue(n.type)) { const b = this.bb(n); return (b.w + b.h) / 4; }
    if (this.frameImages.get(n.id)?.texture) { const { w, h } = this.frameSize(n); return Math.max(w, h) / 2; }
    return n.r;
  }
  /**
   * Sizes and spots of a settled layout hold through live updates (Nik: a graph that is building must not twitch). When the
   * layout settles, every node keeps what sized it; sync() adds nodes around them without resizing or moving them. Any explicit
   * re-layout (a new window, a mode, a load, a drag) lets go and sizes everything again by the current graph.
   */
  private holdSizes = false;
  private connectionsOf(n: N) { return this.holdSizes && n.held ? n.held.deg : n.deg; }
  private holdLayoutSizes() {
    for (const n of this.nodes.values()) n.held = { deg: n.deg, extra: this.extras.has(n.id) };
    this.holdSizes = true;
  }
  private releaseSizes() { this.holdSizes = false; for (const n of this.nodes.values()) n.held = undefined; }
  private refreshGaps(force = false) {
    const now = performance.now(); if (!force && now - this.gapsAt < 250) return; this.gapsAt = now;
    const pts: Extent[] = [];
    for (const n of this.sim.nodes()) if (n.act > 0 && !n.linear && Number.isFinite(n.x) && Number.isFinite(n.y)) pts.push({ id: n.id, x: n.x!, y: n.y!, r: this.extent(n) });
    if (pts.length > 1500) return;
    this.gaps = freeGaps(pts);
    // a settled layout keeps its scale through live updates: new nodes take the held scale, old ones keep their sizes
    if (this.holdSizes) return;
    const nat = (n: N) => naturalRadius({ type: n.type, connections: this.connectionsOf(n), extra: this.extras.has(n.id) });
    const items = this.sim.nodes().filter(n => this.sized(n)).map(n => ({ natural: nat(n), gap: this.gaps.get(n.id) }));
    // Nodes never grow into each other; a pair already touching at the minimum scale is left to collision (fitScale).
    const placed = this.sim.nodes().filter(n => this.sized(n) && Number.isFinite(n.x) && Number.isFinite(n.y)).map(n => ({ x: n.x!, y: n.y!, natural: nat(n) }));
    // ...and all of them together, bubbles included, never cover more than their share of the stage above the timeline
    const all = this.sim.nodes().filter(n => n.act > 0 && !n.linear && n.type !== TP).map(nat);
    const room = areaScale(all, this.W * Math.max(0, this.floorY - 44));
    // the characters in view fit side by side across the stage, so they never pile over one another or onto the lines below them
    const cast = this.sim.nodes().filter(n => n.act > 0 && isCast(n.type) && !this.extras.has(n.id)).map(nat);
    this.scale = sharedScale(items, this.room(), Math.min(fitScale(placed), room, this.anchored ? rowScale(cast, this.W) : Infinity));
    // speech bubbles fill their time point's slot in the transcript, up to the smallest character in view (sizing.ts dialogueSize)
    // ...and no taller than lets the busiest time point's lines stack in half the stage
    let most = 1; { const per = new Map<number, number>(); for (const n of this.sim.nodes()) if (isDialogue(n.type) && n.act > 0) { const t = this.tpOf(n); per.set(t, (per.get(t) ?? 0) + 1); } for (const c of per.values()) most = Math.max(most, c); }
    const tall = ((this.floorY - TOP_SAFE) / 2 - 8 * (most - 1)) / most;   // card height for that stack
    this.bubbleWant = Math.min(bubbleSizeForWidth(Math.min(this.slot() - 12, BUBBLE.maxWidth)), bubbleSizeForWidth(tall * BUBBLE.aspect));
    // the largest character, its name and the transcript fit the stage's height
    const tallest = Math.max(0, ...cast);
    if (this.anchored && tallest > 0) this.scale = Math.max(SIZE.minScale, Math.min(this.scale, (this.floorY - TOP_SAFE - TRANSCRIPT_ROOM - 30) / (2 * tallest)));
    this.smallestCharacter = Math.min(Infinity, ...this.sim.nodes().filter(n => n.act > 0 && isCast(n.type) && !this.extras.has(n.id)).map(n => drawnRadius(nat(n), this.scale)));
    // Collision follows the sizes once they have moved noticeably; a frozen layout never moves again.
    if (this.keepLayout) return;
    let moved = false;
    for (const n of this.sim.nodes()) { const was = this.collideAt.get(n.id) ?? 0; if (Math.abs(n.r - was) > 4) { this.collideAt.set(n.id, n.r); moved = true; } }
    if (moved) this.refreshCollide();
  }
  /**
   * The time point media band: as tall as the tallest picture standing on the timeline in view. Reserved as soon as a time point
   * has media, so the graph settles above it before the picture arrives.
   */
  private bandTarget() {
    let band = 0;
    if (this.anchored) for (const t of this.tps) if (t?.act && t.thumbnail_url) band = Math.max(band, this.frameSize(t).h);
    return band;
  }
  /** Width of one time point's slot on the timeline (the IN VIEW zoom). */
  private slot() { const [lo, hi] = this.windowRange(); return this.W / Math.max(1, hi - lo + 1); }
  /** The tallest the time point media may grow: less when the graph above is crowded, and always leaving the graph room. */
  private bandMax() { return Math.min(mediaBand(this.H, this.sim.nodes().filter(n => !n.linear).length), Math.max(0, this.H - 220)); }
  /** The lowest a free node may sit: above the time point media along the bottom. */
  private get floorY() { return Math.min(this.tpY - 40, this.tpY + 8 - this.band - 24); }
  /**
   * Stop the layout. A full settle (no ids given) takes every size to its target, places the transcript once more and holds it all;
   * a live update (sync, a mode switch) gives the ids that were already settled and moves nothing of theirs.
   */
  private freezeLayout(stableIds?: Set<string>, place = true) {
    const full = !stableIds;
    this.keepLayout=true;this.stableIds=stableIds??new Set(this.sim.nodes().map(n=>n.id));this.settleAt=0;
    this.sim.alpha(0).stop();for(const n of this.sim.nodes())n.vx=n.vy=0;
    if (full) {
      this.holdSizes = false; this.refreshGaps(true);
      // sizes keep easing toward their targets (frame); a jump of every size at once would redraw the whole graph in one frame
      if (place) this.placeBubbles();
      this.holdLayoutSizes();
    }
  }
  private userLayoutChange() {this.keepLayout=false;this.stableIds.clear();this.settleAt=performance.now()+2500;this.releaseSizes();}

  // ───────────────────────────────────────────── layout
  private levelY(n: N) {
    if (n.type === TP) return this.tpY;
    if (n.linear) return this.beatY;
    if (!this.anchored) return this.H / 2;
    const top = 50, base = this.floorY, t = n.type.toLowerCase();
    const w = /location/.test(t) ? 0.08 : /character|cast/.test(t) ? 0.34 : /prop/.test(t) ? 0.88 + ((([...n.id].reduce((x, c) => (x * 37 + c.charCodeAt(0)) | 0, 3)) >>> 0) % 1000) / 1000 * 0.06 : /dialogue/.test(t) ? 0.64 : /action/.test(t) ? 0.72 + ((([...n.id].reduce((x, c) => (x * 33 + c.charCodeAt(0)) | 0, 5)) >>> 0) % 1000) / 1000 * 0.12 : 0.6;
    return top + w * (base - top) + (/character|cast/.test(t) ? 20 : 0);
  }
  // spacing follows density: fewer points in view → wider gaps; more → tighter
  // even division of the full width: 1 in view → centred, 2 → halves, 3 → thirds, …
  // points outside the window park just off-screen on their side, ready to slide in
  private tpTargetX(i: number) {
    const [lo, hi] = this.windowRange(), v = hi - lo + 1, W = this.W;
    if (i < lo) return -24 - (lo - i) * 6;
    if (i > hi) return W + 24 + (i - hi) * 6;
    return W * (i - lo + 0.5) / v;
  }
  private placeLinear(instant = false) {
    for (const t of this.tps) if (t) { t.tx = this.tpTargetX(t.timeIndex!); t.fy = this.tpY; if (instant) { t.fx = t.tx; t.x = t.tx; t.y = t.fy; } }
  }
  private beatSpan(b: N) {
    let lo = Infinity, hi = -Infinity;
    for (const id of this.adj.get(b.id)!) { const t = this.nodes.get(id)!; if (t.type === TP) { lo = Math.min(lo, t.fx!); hi = Math.max(hi, t.fx!); } }
    return lo === Infinity ? [this.W / 2, this.W / 2] : [lo, hi];
  }
  private timeForce(alpha: number) {
    // dialogue sits on the straight line between its time point (below) and its speaker (above)
    const inSim = new Set(this.sim.nodes());
    const mp = (this as any)._mouse as { x: number; y: number } | null, R = 120;
    if (mp) for (const n of inSim) {
      if (n.linear || n.type === TP) continue;
      const dx = mp.x - n.x!, dy = mp.y - n.y!, d = Math.hypot(dx, dy);
      if (d > R || d < 2) continue;
      const q = 1 - d / R, k = (Math.exp(1.8 * q) - 1) / (Math.E ** 1.8 - 1) * (n === this.hover ? 1.0 : 0.28);
      n.vx! += dx * k * 0.3; n.vy! += dy * k * 0.3;
    }
    // radial mode (time points hidden): gravity to the centre, heavier (more-connected) nodes pulled harder
    if (!this.anchored) {
      const cx = this.W / 2, cy = this.H / 2;
      for (const n of inSim) {
        if (n.linear) continue;
        const g = 0.03 + 0.025 * Math.sqrt(n.sdeg ?? 0);
        n.vx! += (cx - n.x!) * g * alpha; n.vy! += (cy - n.y!) * g * alpha;
      }
    }
    // Each node belongs over the stretch of timeline its in-view time points cover (half a slot either side). Inside that stretch
    // nothing pulls it sideways, so in a sparse view (few time points, wide slots) nodes spread over the free space instead of
    // bunching into a column over one point; outside it, it is pulled back to the stretch's nearest edge.
    const half = this.slot() * 0.42;
    for (const n of this.sim.nodes()) {
      if (!this.anchored) break;
      if (n.linear || isDialogue(n.type)) continue;
      let lo = Infinity, hi = -Infinity, first: N | null = null;
      for (const id of this.adj.get(n.id)!) {
        const t = this.nodes.get(id)!; if (t.type !== TP || !this.inWindow(t.timeIndex!)) continue;
        const x = t.fx ?? 0; lo = Math.min(lo, x); hi = Math.max(hi, x);
        if (!first || t.timeIndex! < first.timeIndex!) first = t;
      }
      const into = (a: number, b: number) => Math.max(a - half, Math.min(b + half, n.x!));
      let target = first ? into(lo, hi) : this.W / 2, k = first ? 0.3 : 0.08;
      // inside its stretch a node drifts gently toward the stretch's middle, so the outward push of the others never piles
      // nodes along the page edges (a strong pull here would bunch a sparse view into one column)
      if (first && target === n.x) { target = n.x! + ((lo + hi) / 2 - n.x!) * 0.1; k = 0.3; }
      if (/action/i.test(n.type)) {
        if (first) { target = into(first.fx!, first.fx!); k = 0.6; }
        const top = 50, base = this.floorY, cap = top + 0.72 * (base - top);
        if (n.y! < cap) { n.y = cap; if (n.vy! < 0) n.vy = 0; }
      }
      n.tx = target; n.vx! += (target - n.x!) * k * Math.max(alpha, 0.05 * Math.min(5, 1 + this.scrollV * 0.6));
    }
    // selection: pull the selected node toward the centre, and everything it touches onto a ring around it, so its hierarchy
    // gathers around the node instead of collapsing into it (Nik 2026-10-28)
    const sel = this.selected;
    if (sel && !sel.linear) {
      const near = this.scopedNeighbours(sel), cx = this.W / 2, cy = this.floorY / 2 + 20;
      const hub = { x: sel.x!, y: sel.y!, r: this.extent(sel) };
      for (const n of this.sim.nodes()) {
        if (n.linear || (n !== sel && !near.has(n.id))) continue;
        const to = n === sel ? { x: cx, y: cy } : ringTarget(hub, { x: n.x!, y: n.y!, r: this.extent(n) }), k = n === sel ? 0.08 : 0.05;
        n.vx! += (to.x - n.x!) * k * alpha * 4; n.vy! += (to.y - n.y!) * k * alpha * 2;
      }
    }
    // fixed frame with a safety margin, sized to each node's label so text never leaves the page
    // the top keeps clear of the Focus / Detailed toggle
    const M = 56, top = 60, bottom = this.anchored ? Math.min(this.tpY - 56, this.floorY) : this.H - 24;
    for (const n of this.sim.nodes()) {
      if (n.linear) continue;
      // a bubble keeps its whole card on the page; other nodes their dot or picture and title
      const card = isDialogue(n.type) ? this.bb(n) : null, half = card ? card.h / 2 + 2 : n.r;
      const r = card ? card.w / 2 + 2 : Math.max(n.r + 2, n.lw ?? 0), m = M - 24, rt = card ? half : n.r + 2 + (n.lh ?? 0);
      if (n.x! < m + r) n.vx! += (m + r - n.x!) * 0.3; else if (n.x! > this.W - m - r) n.vx! -= (n.x! - (this.W - m - r)) * 0.3;
      if (n.y! < top + rt) n.vy! += (top + rt - n.y!) * 0.3; else if (n.y! > bottom - half) n.vy! -= (n.y! - (bottom - half)) * 0.3;
    }
  }

  // ───────────────────────────────────────────── focus window
  // exactly `span` points in view; the window slides with `center` but never runs past either end
  windowRange(): [number, number] {
    const n = this.tps.length, v = Math.min(this.span, Math.max(n, 1));
    const lo = Math.max(0, Math.min(Math.max(0, n - v), this.windowStart??this.center - Math.floor((v - 1) / 2)));
    return [lo, Math.min(n - 1, lo + v - 1)];
  }
  inWindow(i: number) { const [lo, hi] = this.windowRange(); return i >= lo && i <= hi; }
  setWindow(center: number, span = this.span) {
    const max = Math.max(0, this.tps.length - 1);
    const nc = Math.max(0, Math.min(max, Math.round(center))), ns = Math.max(1, Math.min(Math.max(1, this.tps.length), Math.round(span)));
    if (nc === this.center && ns === this.span && this.windowStart===null) return;
    this.windowStart=null;this.userLayoutChange();
    this.center = nc; this.span = ns;
    this.el.span.value = String(ns); this.el.spanVal.textContent = String(ns);
    if (this.selected && !this.inScope(this.selected)) this.selected = null;
    this.commit(0.18);
    const [lo, hi] = this.windowRange(); this.opts.onWindow?.(lo, hi);
    this.opts.onViewChange?.();
  }
  private computeActivity() {
    for (const n of this.nodes.values()) {
      if (n.type === TP) { n.act = this.inWindow(n.timeIndex!) ? 1 : 0; continue; }
      let a = 0; for (const id of this.adj.get(n.id)!) { const t = this.nodes.get(id)!; if (t.type === TP && this.inWindow(t.timeIndex!)) a++; }
      n.act = a;
    }
    // weight = connections that are live in the current time scope (drives size and gravity)
    for (const n of this.nodes.values()) {
      if (n.type === TP) continue;
      let s = 0; for (const id of this.adj.get(n.id)!) { const m = this.nodes.get(id)!; if (m.type === TP ? m.act : m.act > 0) s++; }
      n.sdeg = s;
    }
  }
  inScope(n: N) { return n.type === TP ? true : n.act > 0; }
  private scopedNeighbours(n: N) {
    const out = new Set<string>();
    for (const id of this.adj.get(n.id)!) { const m = this.nodes.get(id)!; if (m.type === TP ? this.inWindow(m.timeIndex!) : m.act > 0 && this.visible(m)) out.add(id); }
    return out;
  }
  visible(n: N) {
    if (n.type === TP) return true;
    if (!shownIn(this.mode, n.type)) return false;
    if (this.solo.size) return this.solo.has(n.type) || this.solo.has(n.level) || this.solo.has(n.id);
    return !this.hiddenLevels.has(n.level) && !this.hiddenTypes.has(n.type) && !this.hiddenNodes.has(n.id);
  }

  // Thumbnails are presentation data supplied by the host, never credentials or storage keys.
  // Keep a ready preview visible while a refreshed delivery URL loads. Initial failures
  // retain the original point; removing a URL removes its preview immediately.
  private releaseFrame(id: string) {
    const entry = this.frameImages.get(id); if (!entry) return;
    this.frameImages.delete(id);
    entry.image.onload = entry.image.onerror = null;
    entry.container.destroy({ children: true });
    entry.texture?.destroy(true);
  }
  private frameSize(n: N): { w: number; h: number } {
    // The picture dictates the shape. Portrait profiles remain portraits; storyboard frames keep their wide aspect.
    // Time points with media grow along the bottom up to 1K, as wide as their slot allows (sizing.ts).
    if (n.type === TP) return n.act ? tpMediaSize(n.thumbnail_ratio, this.slot(), this.bandMax()) : { w: 22, h: 22 / (n.thumbnail_ratio || 16 / 9) };
    // Every picture has its node's size (sizing.ts), so tiers and connections keep their order: characters and props are circles
    // of the node's radius; locations and the rest keep the picture's aspect ratio, with the area of that circle.
    const r = Math.max(4, n.r);
    return isRoundFrame(n.type) ? { w: r * 2, h: r * 2 } : frameBox(n.thumbnail_ratio, r);
  }
  /** Where a node's picture is centred: a time point's media stands on the timeline, its bottom edge just under the point. */
  private frameY(n: N, h: number) { return n.type === TP ? n.y! + 8 - h / 2 : n.y!; }
  private frameImage(n: N): FrameImage | null {
    const url = n.thumbnail_url;
    let entry = this.frameImages.get(n.id);
    if (!url) {this.releaseFrame(n.id);return null;}
    // Accept only image delivery URLs; do not fetch arbitrary schemes from graph text.
    try { const parsed = new URL(url, window.location.href); if (!['https:', 'http:', 'blob:'].includes(parsed.protocol)) {this.releaseFrame(n.id);return null;} } catch {this.releaseFrame(n.id);return null;}
    if (!entry || entry.url !== url) {
      const image = new Image(); image.crossOrigin = 'anonymous'; image.referrerPolicy = 'no-referrer';
      if(!entry){
        const container = new Container(), sprite = new Sprite(Texture.EMPTY), mask = new Graphics();
        sprite.anchor.set(0.5); sprite.mask = mask; container.addChild(sprite, mask);
        container.visible = false; this.frameLayer.addChild(container);
        entry = { url, image, container, sprite, mask }; this.frameImages.set(n.id, entry);
      }else{entry.image.onload=entry.image.onerror=null;entry.image=image;entry.url=url;}
      const pending = entry;
      image.onload = () => {
        if (this.frameImages.get(n.id) !== pending || pending.image!==image || !image.naturalWidth || !image.naturalHeight) return;
        const previous=pending.texture;
        pending.texture = Texture.from(image); pending.sprite.texture = pending.texture;
        previous?.destroy(true);
      };
      image.onerror = () => {if(pending.image===image&&!pending.texture)pending.container.visible=false;};
      image.src = url;
    }
    return entry.texture ? entry : null;
  }

  // ───────────────────────────────────────────── frame
  private frame() {
    const now=performance.now(),elapsed=this.lastFrameAt?Math.min(100,Math.max(0,now-this.lastFrameAt)):1000/60;this.lastFrameAt=now;
    const finish=!this.keepLayout&&this.settleAt>0&&now>=this.settleAt&&!this.nodeDragActive&&!this.timelineDragActive;
    if(finish){this.sim.stop();this.placeLinear(true);this.snapAppearance();}
    // Low frame rates must not stretch a user navigation into seconds of sliding.
    const ease=1-Math.pow(0.84,elapsed/(1000/60));
    for (const t of this.tps) if (t) { t.fx! += (t.tx! - t.fx!) * ease; t.x = t.fx!; t.y = t.fy!; if (Math.abs(t.tx! - t.fx!) > 0.5) this.reheat(0.3); }
    const nodes = this.sim.nodes();
    for (const n of nodes) if (n.linear && n.type !== TP) {     // beats: centred over, and stretched across, their time points
      const [lo, hi] = this.beatSpan(n); n.bx0 = lo; n.bx1 = hi; n.fx = n.x = (lo + hi) / 2; n.fy = n.y = this.beatY;
    }
    if(finish){
      // Complete the same finite cooling used at load, without waiting for a
      // rendered frame per force tick. Passive updates never start this deadline.
      this.refreshCollide();
      for(let ticks=0;ticks<220&&this.sim.alpha()>=this.sim.alphaMin();ticks++)this.sim.tick();
      if(this.sim.alpha()<this.sim.alphaMin()){this.freezeLayout();this.opts.onViewChange?.();}
      else{this.settleAt=now+250;this.sim.restart();}
    }
    const focus = this.selected ?? this.hover, near = focus ? this.scopedNeighbours(focus) : null;
    this.refreshGaps();
    for (const n of nodes) {
      const dim = focus && n !== focus && !near!.has(n.id);
      const ta = dim ? 0.12 : n.act ? 0.95 : 0.28;
      n.r += (this.targetR(n) - n.r) * 0.14; n.a += (ta - n.a) * 0.14;   // grows with weight and with the free space around it
    }
    const band = this.bandTarget();
    this.band += (band - this.band) * 0.14; if (Math.abs(band - this.band) < 0.5) this.band = band;
    // Nodes a mode switch hid fade out where they stand, then leave.
    for (const n of this.fading) { n.a += (0 - n.a) * 0.08; if (n.a < 0.02) { this.fading.delete(n); n.r = 0; n.a = 0; } }
    const drawn = this.fading.size ? [...nodes, ...this.fading] : nodes;
    const e = this.edgeG.clear(), g = this.nodeG.clear(), vis = new Set(nodes); this.topG.clear();
    for (const entry of this.frameImages.values()) entry.container.visible = false;
    const any = [false, false, false];
    for (const pass of [0, 1, 2]) {
      for (const l of this.links) {
        const s = l.source, t = l.target; if (!vis.has(s) || !vis.has(t)) continue;
        if (!this.anchored && l.tp) continue;
        if ((s.type === TP && !s.act) || (t.type === TP && !t.act)) continue;   // nothing connects to time outside the scope
        const hot = focus && (s === focus || t === focus), act = s.act > 0 && t.act > 0;
        if ((hot ? 2 : act ? 1 : 0) !== pass) continue;
        // Where a node sits already says when it happens: links to time points draw only for the node in focus.
        if (l.tp && !hot) continue;
        e.moveTo(s.x!, s.y!).lineTo(t.x!, t.y!); any[pass] = true;
      }
      if (any[pass]) e.stroke([{ width: .6, color: 0x64748b, alpha: focus ? .02 : .05 }, { width: .8, color: 0x9fb4d8, alpha: focus ? .05 : .13 }, { width: 1.2, color: 0xffffff, alpha: .45 }][pass]);
    }
    // The order of the lines (dialogue.ts): a light link from each line to the next one spoken, edge to edge over the graph, with
    // an arrowhead at the next line. Down a column it runs bottom to top; to the next column, from the right edge to the left edge.
    const ch = this.chainG.clear();
    let chained = false;
    for (const n of nodes) {
      if (!isDialogue(n.type) || n.a < .05) continue;   // dimmed lines (a .12) keep their link; only a fade-out drops it
      const p = this.nodes.get(this.dprev.get(n.id) ?? ''); if (!p || !vis.has(p) || p.a < .05) continue;
      const a = this.bb(p), b = this.bb(n), side = n.x! - p.x! > (a.w + b.w) / 4;
      const x0 = side ? p.x! + a.w / 2 : p.x!, y0 = side ? p.y! : p.y! + a.h / 2;
      const x1 = side ? n.x! - b.w / 2 : n.x!, y1 = side ? n.y! : n.y! - b.h / 2;
      const dx = x1 - x0, dy = y1 - y0, d = Math.hypot(dx, dy); if (d < 4) continue;
      // a line too narrow for text is a numbered chip; its numbers carry the order, and a long jump would only cross the graph
      if (!b.text && d > 3 * b.w) continue;
      const ux = dx / d, uy = dy / d;
      ch.moveTo(x0, y0).lineTo(x1, y1);
      ch.moveTo(x1, y1).lineTo(x1 - ux * 6 - uy * 4, y1 - uy * 6 + ux * 4).moveTo(x1, y1).lineTo(x1 - ux * 6 + uy * 4, y1 - uy * 6 - ux * 4);
      chained = true;
    }
    if (chained) ch.stroke({ width: 1.6, color: 0x8fb4ff, alpha: focus ? .35 : .8, cap: 'round' });
    for (const n of [...drawn].sort((p, q) => p.act - q.act)) {
      if (n.type === TP && !this.anchored) continue;
      const h = nodeHue(n), act = n.act > 0, x = n.x!, y = n.y!;
      const frame = this.frameImage(n);
      if (frame) {
        const { w, h: height } = this.frameSize(n), y = this.frameY(n, height);
        const fa = dimFloor(n.a, .55);   // a picture dimmed by another node's focus stays recognisable
        frame.container.visible = true; frame.container.position.set(x, y); frame.container.alpha = fa;
        frame.sprite.scale.set(Math.max(w / frame.texture!.width, height / frame.texture!.height));
        const selected = n === this.selected || n === this.hover;
        const color=hsl(h,nodeSat(n,act),act?62:42);
        if (isRoundFrame(n.type)) {
          // A circle crop; a portrait is cropped a little high so the face stays in it.
          const tall = frame.texture!.height > frame.texture!.width;
          frame.sprite.anchor.set(0.5, tall ? 0.4 : 0.5);
          frame.mask.clear().circle(0, 0, w / 2).fill(0xffffff);
          g.circle(x, y, w / 2).stroke({ width: 2.5, color, alpha: fa });
          if (selected) g.circle(x, y, w / 2 + 3).stroke({ width: 1.5, color: 0xffffff, alpha: fa });
          continue;
        }
        frame.sprite.anchor.set(0.5);
        // Rounded corners grow with the picture.
        const radius=Math.max(Math.min(8,height/5),Math.min(18,Math.min(w,height)*0.06));
        frame.mask.clear().roundRect(-w / 2, -height / 2, w, height, radius).fill(0xffffff);
        // Keep the canonical type color at all times. Selection adds a separate halo.
        g.roundRect(x-w/2,y-height/2,w,height,radius).stroke({width:2.5,color,alpha:fa});
        if(selected)g.roundRect(x-w/2-3,y-height/2-3,w+6,height+6,radius+2).stroke({width:1.5,color:0xffffff,alpha:fa});
        continue;
      }
      if (n.linear && n.type !== TP) {                           // beat pill
        const w = Math.max(n.r * 2, (n.bx1! - n.bx0!) + n.r * 2);
        g.roundRect(x - w / 2, y - n.r, w, n.r * 2, n.r).fill({ color: hsl(h, nodeSat(n, act), act ? 62 : 42), alpha: n.a * .85 });
      } else if (n.type === TP) {                                // time point: red target — ring + centre dot
        const c = hsl(0, nodeSat(n, act), act ? 60 : 40);
        if (act) g.circle(x, y, n.r + 6).fill({ color: hsl(0, 90, 55), alpha: .14 });
        g.circle(x, y, n.r + 1.5).fill({ color: 0x0b1020, alpha: n.a }).stroke({ width: 2.2, color: c, alpha: n.a });
        g.circle(x, y, Math.max(1.6, n.r * 0.38)).fill({ color: c, alpha: n.a });
      } else if (isDialogue(n.type)) {                         // dialogue: speech bubble
        const G = n === focus ? this.topG : g;
        const b = this.bb(n), c = !act ? 0x8a909c : focus && n !== focus && !near!.has(n.id) ? 0xa9b0bf : 0xeef0f4, L0 = x - b.w / 2, T0 = y - b.h / 2, B0 = y + b.h / 2, cr = Math.min(9, b.h / 2);
        const va = dimFloor(n.a, .92, 8), back = Math.min(1, va * 4), tail = [L0 + 9, B0 - 1, L0 + 3, B0 + 7, L0 + 19, B0 - 1];
        G.roundRect(L0, T0, b.w, b.h, cr).fill({ color: 0x0b1020, alpha: back }); G.poly(tail).fill({ color: 0x0b1020, alpha: back });
        G.roundRect(L0, T0, b.w, b.h, cr).fill({ color: c, alpha: va }); G.poly(tail).fill({ color: c, alpha: va });
        if (n === this.selected || n === this.hover) G.roundRect(L0 - 2.5, T0 - 2.5, b.w + 5, b.h + 5, cr + 2).stroke({ width: 1.5, color: 0xffffff, alpha: .9 });
        // the line's number in the story: a badge on the top-left corner (a bubble too narrow for text carries it inside)
        if (b.text && this.dseq.has(n.id)) G.circle(L0 + 3, T0 + 3, 9).fill({ color: hsl(210, 70, 40), alpha: va }).stroke({ width: 1.5, color: 0x0b1020, alpha: va });
        continue;
      } else {
        if (act && n.a > .5) g.circle(x, y, n.r + 5).fill({ color: hsl(h, 90, 64), alpha: .12 });
        g.circle(x, y, n.r).fill({ color: hsl(h, nodeSat(n, act), act ? (n.type === TP ? 86 : 62) : 42), alpha: n.a });
      }
      if (n === this.selected || n === this.hover) g.circle(x, y, n.r + 2.5).stroke({ width: 1.5, color: 0xffffff, alpha: .9 });
    }
    // The character a dragged character would merge into: a focus-blue ring outside its dot or picture, above the dragged node.
    const into = this.mergeTarget;
    if (into && vis.has(into)) {
      const r = this.frameImages.get(into.id)?.container.visible ? this.frameSize(into).w / 2 : into.r;
      this.topG.circle(into.x!, into.y!, r + 7).fill({ color: 0x5cc8ff, alpha: .12 }).stroke({ width: 3, color: 0x5cc8ff, alpha: .95 });
    }
    this.drawLabels(drawn, focus, near);
  }

  // Names are titles over their nodes (EJ 2026-10-25): each sits centred just above its node and is never joined to it by a line.
  // Characters, locations and actions in view show their names at all times (Nik 2026-10-28); the smaller kinds only for the node
  // in focus and what it touches (Nik 2026-11-06). The focus goes first, then the largest nodes, which also get the larger type.
  // A title only shows where it fits (Nik 2026-11-06): above its node, else under it, else a line further up; one that would
  // overlap another title, a speech bubble or another node is left out (the focus's own title always shows).
  private drawLabels(nodes: N[], focus: N | null, near: Set<string> | null) {
    const k = this.world.scale.x;
    const boxes: { x: number; y: number; w: number; h: number; id?: string }[] = [];
    // time point numbers, pinned under their points
    const pins: { n: N; s: string }[] = [];
    // numbered by place on the timeline (1 = the first time point), whether the host counts its indexes from 0 or from 1
    let ord = 0;
    if (this.anchored) for (const t of this.tps) if (t && ++ord && t.act) pins.push({ n: t, s: String(ord) });
    while (this.labelPool.length < pins.length) {
      const t = new Text({ text: '', style: { fontFamily: 'Segoe UI', fontSize: 11, fill: 0xe4e8f4 }, resolution: 2 });
      t.anchor.set(0.5, 0.5); this.labels.addChild(t); this.labelPool.push(t);
    }
    this.labelPool.forEach((t, i) => {
      const p = pins[i]; t.visible = !!p; if (!p) return;
      if (t.text !== p.s) t.text = p.s; t.scale.set(1 / k);
      const x = p.n.x!, y = p.n.y! + 20 / k;
      t.position.set(x, y); t.alpha = .8;
      boxes.push({ x, y, w: t.width + 10 / k, h: t.height + 4 / k });
    });
    // the titles: who is named, in what order
    const named = (n: N) => n.type !== TP && !isDialogue(n.type) && !!n.label;
    const inView = (n: N) => { const sx = n.x! * k + this.world.x, sy = n.y! * k + this.world.y; return sx > -40 && sx < this.W + 40 && sy > -20 && sy < this.H + 20; };
    const titled = (n: N) => n === focus || !!near?.has(n.id) || tierRank(n.type, this.extras.has(n.id)) >= 2;
    const pick: N[] = nodes.filter(n => named(n) && n.act > 0 && n.a > .1 && titled(n));
    if (focus && named(focus) && !pick.includes(focus)) pick.push(focus);
    // the focus first, then by tier (characters before every other kind), then the largest: higher tiers take the free spots first
    const ranked = pick.filter(n => n === focus || inView(n))
      .sort((a, b) => Number(b === focus) - Number(a === focus) || tierRank(b.type, this.extras.has(b.id)) - tierRank(a.type, this.extras.has(a.id)) || b.r - a.r).slice(0, 160);
    const top = Math.max(1, ...ranked.filter(n => n !== focus).map(n => n.r));
    const titles: Map<string, Text> = ((this as any)._titleText ??= new Map());
    const spare: Text[] = ((this as any)._titleFree ??= []);
    const seen = new Set<string>();
    const items = ranked.map(n => {
      let t = titles.get(n.id);
      if (!t) {
        t = spare.pop() ?? new Text({ text: '', style: { fontFamily: 'Segoe UI', fontSize: 11, fill: 0xe4e8f4 }, resolution: 2 });
        if (!t.parent) { t.anchor.set(0.5, 0.5); this.labels.addChild(t); }
        titles.set(n.id, t);
      }
      seen.add(n.id);
      // a name already cut to fit keeps its cut until the layout changes, so its text is set once, not again every frame
      const name = shortTitle(n.label), full = name.length > 30 ? name.slice(0, 29) + '…' : name;
      const s = this.titleCut.has(n.id) && full.length > 16 ? full.slice(0, 15).trimEnd() + '…' : full;
      const rank = n.r / top, fs = n === focus || rank > .6 ? 15 : rank > .3 ? 13 : 12;
      if (t.text !== s) t.text = s;
      if (t.style.fontSize !== fs) t.style.fontSize = fs;
      t.scale.set(1 / k);
      const w = t.width + 10 / k, h = t.height + 4 / k;
      const reach = this.frameImages.get(n.id)?.texture ? this.frameSize(n).h / 2 : n.r;
      // a title stays whole on the page: near an edge it slides inward instead of being cut off
      const x = Math.max(w / 2 + 4, Math.min(this.W - w / 2 - 4, n.x!)), y = n.y! - reach - h / 2 - 3 / k, below = n.y! + reach + h / 2 + 3 / k;
      return { n, t, x, y, w, h, below };
    });
    for (const [id, t] of titles) if (!seen.has(id)) { t.visible = false; titles.delete(id); spare.push(t); }
    // the layout keeps room for the same titles as before (the focus and its neighbours, else the 16 richest); the rest never move it
    const fed = new Set((focus ? items.filter(i => i.n === focus || near!.has(i.n.id)) : items.slice(0, 16)).map(i => i.n));
    let changed = false;
    for (const n of nodes) {
      if (isDialogue(n.type)) { const b = this.bb(n); if (n.lw !== b.w / 2) { n.lw = b.w / 2; n.lh = 0; changed = true; } continue; }
      const it = fed.has(n) ? items.find(i => i.n === n)! : null;
      const lw = it ? it.w / 2 : 0, lh = it ? it.h + 9 : 0;
      if (Math.abs((n.lw ?? 0) - lw) > 4 || Math.abs((n.lh ?? 0) - lh) > 4) { n.lw = lw; n.lh = lh; changed = true; }
    }
    if (changed && (this.selected || !this.hover)) { this.refreshCollide(); this.reheat(0.12); }
    // place: above the node, else under it, else a line further up; a title that fits nowhere is left out
    const lg = this.leaderG.clear(), pad = 3 / k;
    for (const d of nodes) if (isDialogue(d.type) && d.a > .05) { const b = this.bb(d); boxes.push({ x: d.x!, y: d.y!, w: b.w, h: b.h }); }
    for (const d of nodes) {
      if (d.type === TP || d.linear || isDialogue(d.type) || d.a < .15 || d.r < 4) continue;
      const f = this.frameImages.get(d.id)?.texture ? this.frameSize(d) : { w: d.r * 2, h: d.r * 2 };
      boxes.push({ id: d.id, x: d.x!, y: d.y!, w: f.w, h: f.h });
    }
    // the Focus / Detailed toggle at the top centre is never covered by a title
    { const m = this.modesBox;   // measured with the stage (measure), never per frame: that would force a page layout each frame
      if (m) boxes.push({ x: (m.x - this.world.x) / k, y: (m.y - this.world.y) / k, w: (m.w + 12) / k, h: (m.h + 8) / k }); }
    const clashes = (id: string, x: number, y: number, w: number, h: number) => boxes.some(o => o.id !== id && Math.abs(o.x - x) < (o.w + w) / 2 + pad && Math.abs(o.y - y) < (o.h + h) / 2 + pad);
    for (const it of items) {
      // a character's name always shows (Nik 2026-11-06): with no free spot above or under it, it sits on its own circle
      // locations are named like characters: every place on screen says what it is
      const star = it.n === focus || isCast(it.n.type) || /location|place|setting/i.test(it.n.type);
      const spots: [number, number][] = [[it.x, it.y], [it.x, it.below], [it.x, it.y - it.h - pad]];
      // a small dot's name may also sit beside it, left or right, before it would ever cover the dot
      const side = it.n.r + it.w / 2 + 6;
      if (it.n.r < 24) spots.push([it.n.x! + side, it.n.y!], [it.n.x! - side, it.n.y!]);
      // a character's own circle, then just above or under its middle, then nudged sideways along it
      if (star) for (const dy of [0, -it.h, it.h, -2 * it.h, 2 * it.h, -3 * it.h, 3 * it.h]) for (const dx of [0, -it.w / 3, it.w / 3, -it.w / 1.5, it.w / 1.5]) spots.push([it.x + dx, it.n.y! + dy]);
      let fit = spots.find(([x, c]) => !clashes(it.n.id, x, c, it.w, it.h));
      // still nowhere: a long name is cut shorter and tried again before it is placed over its own circle regardless
      if (fit === undefined && star && it.t.text.length > 16 && !this.titleCut.has(it.n.id)) {
        this.titleCut.add(it.n.id); it.t.text = it.t.text.slice(0, 15).trimEnd() + '…'; it.w = it.t.width + 10 / k;
        fit = spots.map(([x, c]) => [x === it.x ? x : it.x + Math.sign(x - it.x) * it.w / 3, c] as [number, number]).find(([x, c]) => !clashes(it.n.id, x, c, it.w, it.h));
      }
      if (fit === undefined && !star) { it.t.visible = false; continue; }
      const [tx, y] = fit ?? [it.x, isCast(it.n.type) ? it.n.y! : it.y];
      it.x = tx;
      boxes.push({ x: it.x, y, w: it.w, h: it.h });
      it.t.visible = true; it.t.position.set(it.x, y);
      const faded = focus && it.n !== focus && !near!.has(it.n.id);
      it.t.alpha = faded ? .3 : 1;
      lg.roundRect(it.x - it.w / 2, y - it.h / 2, it.w, it.h, 4 / k).fill({ color: 0x0b1020, alpha: faded ? .25 : focus ? .78 : .55 });
    }
    // Speech bubble text (12 px, dark on light) and each line's story number: on its badge, or inside a bubble too narrow for text.
    const pool: Text[] = ((this as any)._bubbleText ??= []), nums: Text[] = ((this as any)._bubbleNum ??= []);
    const dl = nodes.filter(n => isDialogue(n.type) && n.a > .05);   // dimmed lines stay readable; only a fade-out hides the text
    while (pool.length < dl.length) {
      const t = new Text({ text: '', style: { fontFamily: 'Segoe UI', fontSize: BUBBLE.font, fill: 0x161922, wordWrap: true, breakWords: true, wordWrapWidth: 100, lineHeight: BUBBLE.lineHeight }, resolution: 3 });
      t.anchor.set(0.5, 0.5); this.labels.addChild(t); pool.push(t);
    }
    while (nums.length < dl.length) {
      const t = new Text({ text: '', style: { fontFamily: 'Segoe UI', fontSize: 10, fontWeight: '700', fill: 0xffffff }, resolution: 3 });
      t.anchor.set(0.5, 0.5); this.labels.addChild(t); nums.push(t);
    }
    const dimmed = (n: N) => !!focus && n !== focus && !near!.has(n.id);
    this.topNum.visible = false;
    pool.forEach((t, i) => {
      const n = dl[i], num = nums[i]; t.visible = num.visible = !!n; if (!n) return;
      const b = this.bb(n), seq = this.dseq.get(n.id), va = dimFloor(n.a, .92, 8) * (dimmed(n) ? .8 : 1);
      if (seq === undefined) num.visible = false;
      else {
        const s = String(seq); if (num.text !== s) num.text = s;
        num.style.fill = b.text ? 0xffffff : 0x161922;
        num.position.set(b.text ? n.x! - b.w / 2 + 3 : n.x!, b.text ? n.y! - b.h / 2 + 3 : n.y!); num.alpha = va;
        // the bubble in focus draws above the graph (topG); its number moves to the top layer with it
        if (n === focus) { num.visible = false; const tn = this.topNum; tn.visible = true; if (tn.text !== s) tn.text = s; tn.style.fill = num.style.fill; tn.position.copyFrom(num.position); }
      }
      if (n === focus || !b.text) { t.visible = false; return; }
      if (t.text !== b.L) t.text = b.L;
      if (t.style.wordWrapWidth !== b.wrap) t.style.wordWrapWidth = b.wrap;
      t.position.set(n.x!, n.y!); t.alpha = va;
    });
    const tt = this.topText; tt.visible = false;
    if (focus && isDialogue(focus.type)) { const b = this.bb(focus); if (b.text) {
      tt.visible = true; if (tt.text !== b.L) tt.text = b.L;
      if (tt.style.wordWrapWidth !== b.wrap) tt.style.wordWrapWidth = b.wrap;
      tt.style.fontSize = BUBBLE.font; tt.style.lineHeight = BUBBLE.lineHeight;
      tt.position.set(focus.x!, focus.y!); tt.alpha = 1; } }
  }

  // ───────────────────────────────────────────── input
  private toWorld(ev: { clientX: number; clientY: number }) {
    const r = this.app.canvas.getBoundingClientRect();
    return { x: (ev.clientX - r.left - this.world.x) / this.world.scale.x, y: (ev.clientY - r.top - this.world.y) / this.world.scale.y };
  }
  private hit(p: { x: number; y: number }, skip?: N) {
    let best: N | null = null, bd = Infinity;
    for (const n of this.sim.nodes()) {
      if (n === skip || (n.type === TP && !this.anchored)) continue;
      let d = Math.hypot(n.x! - p.x, n.y! - p.y);
      if (this.frameImages.get(n.id)?.container.visible) {
        const { w, h } = this.frameSize(n);
        if (Math.abs(n.x! - p.x) <= w / 2 + 3 && Math.abs(this.frameY(n, h) - p.y) <= h / 2 + 3) d = 0;
      }
      if (n.linear && n.type !== TP && Math.abs(n.y! - p.y) < n.r + 4 && p.x >= n.bx0! - n.r && p.x <= n.bx1! + n.r) d = 0;
      if (isDialogue(n.type)) { const b = this.bb(n); if (Math.abs(n.x! - p.x) <= b.w / 2 + 3 && Math.abs(n.y! - p.y) <= b.h / 2 + 3) d = 0; }
      if (d < n.r + 6 / this.world.scale.x && d < bd) { best = n; bd = d; }
    }
    return best;
  }
  /** The node under a screen point, or null: for a host's own pointer work, such as a picture dropped on a node (set it as hover to ring it). */
  nodeAt(clientX: number, clientY: number) { return this.hit(this.toWorld({ clientX, clientY })); }
  private bindInput() {
    const cv = this.app.canvas; let drag: null | { x: number; y: number; wx: number; wy: number; moved: boolean; node: N | null } = null;
    cv.addEventListener('pointerdown', ev => {
      const node = this.hit(this.toWorld(ev));
      drag = { x: ev.clientX, y: ev.clientY, wx: this.world.x, wy: this.world.y, moved: false, node: node && !node.linear ? node : null };
      this.nodeDragActive=!!drag.node;
      cv.setPointerCapture(ev.pointerId);
    });
    cv.addEventListener('pointermove', ev => {
      if (!drag) { (this as any)._mouse = this.toWorld(ev); this.reheat(0.03); const h = this.hit(this.toWorld(ev)); if (h !== this.hover) { this.hover = h; cv.style.cursor = h ? 'pointer' : 'default'; } return; }
      const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      if (drag.node && drag.moved) { this.userLayoutChange();const p = this.toWorld(ev); drag.node.fx = p.x; drag.node.fy = p.y; this.startMergeDrag(drag.node); this.mergeTarget = this.mergeTargetAt(drag.node, p); this.reheat(0.15); }

    });
    cv.addEventListener('pointerup', ev => {
      if (drag?.node) { drag.node.fx = undefined; drag.node.fy = undefined; }
      this.nodeDragActive=false;
      // A character dropped on another character asks, in the details panel, whether they are one person.
      const into = drag?.node && drag.moved ? this.mergeTargetAt(drag.node, this.toWorld(ev)) : null;
      this.endMergeDrag();
      if(drag?.node&&drag.moved){this.userLayoutChange();this.reheat(0.15);}
      if (drag && !drag.moved) this.click(ev);
      if (drag?.node && into) this.askMerge(drag.node, into);
      drag = null;
      this.opts.onViewChange?.();
    });
    cv.addEventListener('pointercancel',()=>{
      if(drag?.node){drag.node.fx=drag.node.fy=undefined;this.userLayoutChange();this.reheat(0.15);}
      this.nodeDragActive=false;drag=null;this.endMergeDrag();
    });
    cv.addEventListener('pointerleave', () => { this.hover = null; (this as any)._mouse = null; });
    // fixed frame: no zoom or pan. Wheel over the graph steps through time instead.
    cv.addEventListener('wheel', ev => { ev.preventDefault(); this.glide(ev); }, { passive: false });

    // The blue window moves the visible range and its edge grips resize it; bare track still jumps to a time point.
    const barIndex = (ev: PointerEvent) => { const r = this.el.track.getBoundingClientRect(); return ((ev.clientX - r.left) / r.width) * Math.max(this.tps.length - 1, 1); };
    let barDrag = false;
    this.el.bar.addEventListener('pointerdown', ev => { barDrag = this.timelineDragActive = true; this.el.bar.setPointerCapture(ev.pointerId); this.setWindow(barIndex(ev)); });
    // A drag ends on pointerup, pointercancel, lost capture, or a move with no button held: a release outside the pane or
    // window never reaches pointerup, and without these the window followed the bare cursor (Nik 2026-10-29: "flies off").
    const released = (ev: PointerEvent) => ev.pointerType === 'mouse' && (ev.buttons & 1) === 0;
    this.el.bar.addEventListener('pointermove', ev => { if (!barDrag) return; if (released(ev)) { endBarDrag(); return; } this.setWindow(barIndex(ev)); });
    const endBarDrag=()=>{barDrag=this.timelineDragActive=false;if(!this.keepLayout){this.userLayoutChange();this.reheat(0.18);}};
    const endOwnBarDrag=()=>{if(barDrag)endBarDrag();};   // lost capture also follows a normal pointerup: end once
    let windowDrag: null | { mode: string; pointer: number; lo: number; hi: number; center: number } = null;
    this.el.win.addEventListener('pointerdown', ev => {
      ev.stopPropagation(); ev.preventDefault();
      const [lo, hi] = this.windowRange();
      windowDrag = { mode: (ev.target as HTMLElement).dataset?.winEdge ?? 'move', pointer: barIndex(ev), lo, hi, center: this.center };
      this.timelineDragActive = true;
      this.el.win.setPointerCapture(ev.pointerId);
    });
    this.el.win.addEventListener('pointermove', ev => {
      if (!windowDrag) return;
      if (released(ev)) { endWindowDrag(); return; }
      const delta = Math.round(barIndex(ev) - windowDrag.pointer), last = Math.max(0, this.tps.length - 1);
      if (windowDrag.mode === 'move') { this.setWindow(windowDrag.center + delta); return; }
      const lo = windowDrag.mode === 'l' ? Math.max(0, Math.min(windowDrag.hi, windowDrag.lo + delta)) : windowDrag.lo;
      const hi = windowDrag.mode === 'r' ? Math.max(windowDrag.lo, Math.min(last, windowDrag.hi + delta)) : windowDrag.hi;
      const span = hi - lo + 1;
      this.setWindow(lo + Math.floor((span - 1) / 2), span);
    });
    const endWindowDrag = () => { if (windowDrag) { windowDrag = null; endBarDrag(); } };
    this.el.win.addEventListener('pointerup', endWindowDrag);
    this.el.win.addEventListener('pointercancel', endWindowDrag);
    this.el.win.addEventListener('lostpointercapture', endWindowDrag);
    this.el.bar.addEventListener('pointerup',endBarDrag);
    this.el.bar.addEventListener('pointercancel',endBarDrag);
    this.el.bar.addEventListener('lostpointercapture',endOwnBarDrag);
    this.el.bar.addEventListener('wheel', ev => { ev.preventDefault(); this.glide(ev); }, { passive: false });
    this.el.toggle.addEventListener('click', () => this.setPanelOpen(!this.panelOpen));
    this.el.modes.addEventListener('click', ev => { const b = (ev.target as HTMLElement).closest('[data-mode]') as HTMLElement | null; if (b) this.setMode(asMode(b.dataset.mode)); });
    this.el.span.addEventListener('input', () => this.setWindow(this.center, Number(this.el.span.value)));
    this.el.vis.addEventListener('scroll',()=>this.opts.onViewChange?.(),true);
    this.el.detail.addEventListener('scroll',()=>this.opts.onViewChange?.(),true);
    window.addEventListener('keydown', ev => {
      const tag = (ev.target as HTMLElement).tagName; if (tag === 'INPUT' || tag === 'TEXTAREA') return;
      if (ev.key === 'ArrowRight') this.setWindow(this.center + 1);
      if (ev.key === 'ArrowLeft') this.setWindow(this.center - 1);
      if (ev.key === 'ArrowUp') this.setWindow(this.center, this.span + 1);
      if (ev.key === 'ArrowDown') this.setWindow(this.center, this.span - 1);
      // Escape while a rename, merge or unlink is saving never closes the panel: its outcome (or refusal) shows there.
      // An open merge confirm is cancelled first; the panel stays.
      if (ev.key === 'Escape' && !this.renameBusy && !this.mergeBusy && !this.unlinkBusy) { if (this.mergeAsk) this.endMerge(); else this.select(null); }
    });
    this.el.vis.addEventListener('click', ev => {
      const pick = (ev.target as HTMLElement).closest('[data-pick]') as HTMLElement | null;
      if (pick) { const n = this.nodes.get(pick.dataset.pick!); if (n) this.select(n); return; }
      const b = (ev.target as HTMLElement).closest('[data-act]') as HTMLElement | null; if (!b) return;
      const { act, key = '' } = b.dataset, flip = (s: Set<string>) => s.has(key) ? s.delete(key) : s.add(key);
      if (act === 'level') flip(this.hiddenLevels);
      if (act === 'type') flip(this.hiddenTypes);
      if (act === 'node') flip(this.hiddenNodes);
      if (act === 'solo') flip(this.solo);
      if (act === 'fold') { flip(this.open); this.renderVis();this.opts.onViewChange?.(); return; }
      if (act === 'tps') this.anchored = !this.anchored;
      if (act === 'reset') { this.hiddenLevels.clear(); this.hiddenTypes.clear(); this.hiddenNodes.clear(); this.solo.clear(); this.anchored = true; }
      this.userLayoutChange();this.commit(0.5);this.opts.onViewChange?.();
    });
    this.el.detail.addEventListener('submit', ev => {
      if (!(ev.target as HTMLElement).matches('[data-rename-form]')) return;
      ev.preventDefault(); void this.saveRename();
    });
    this.el.detail.addEventListener('keydown', ev => {
      if (ev.key !== 'Escape') return;
      const t = ev.target as HTMLElement;
      if (t.matches('[data-rename-input]')) { ev.stopPropagation(); if (!this.renameBusy) this.endRename(); return; }
      if (t.closest('[data-merge-confirm]')) { ev.stopPropagation(); if (!this.mergeBusy) this.endMerge(); }
    });
    this.el.detail.addEventListener('click', ev => {
      // The panel's close and its "Show all" / "Show script" toggles. Close waits while a save is in flight, like Escape.
      const p = (ev.target as HTMLElement).closest('[data-mwp-act]') as HTMLElement | null;
      if (p) {
        if (p.dataset.mwpAct === 'close' && !this.renameBusy && !this.mergeBusy && !this.unlinkBusy) this.select(null);
        if (p.dataset.mwpAct === 'toggle') {
          const key = p.dataset.key ?? '';
          if (!this.panelKeys.delete(key)) this.panelKeys.add(key);
          else if (key.startsWith('src:')) this.scriptFailed.clear();   // hiding a script lets a failed fetch try again
          this.renderDetail();
        }
        return;
      }
      const r = (ev.target as HTMLElement).closest('[data-rename-act]') as HTMLElement | null;
      if (r) {
        if (r.dataset.renameAct === 'edit' && this.selected && !this.renameBusy) this.startRename();
        if (r.dataset.renameAct === 'cancel' && !this.renameBusy) this.endRename();
        return;
      }
      const m = (ev.target as HTMLElement).closest('[data-merge-act]') as HTMLElement | null;
      if (m) {
        if (m.dataset.mergeAct === 'confirm') void this.confirmMerge();
        if (m.dataset.mergeAct === 'cancel' && !this.mergeBusy) this.endMerge();
        return;
      }
      const u = (ev.target as HTMLElement).closest('[data-unmerge-act]') as HTMLElement | null;
      if (u) { void this.unlink(u.dataset.unmergeAct!); return; }
      const b = (ev.target as HTMLElement).closest('[data-node]') as HTMLElement | null; if (!b) return;
      const n = this.nodes.get(b.dataset.node!); if (n?.type === TP) this.setWindow(n.timeIndex!); this.select(n ?? null);
    });
  }
  private gTarget: number | null = null; private gPos = 0; private gRaf = 0;
  private glide(ev: WheelEvent) {
    const d = ev.deltaY || ev.deltaX, unit = ev.deltaMode === 1 ? 1 : ev.deltaMode === 2 ? 10 : 1 / 60;
    const max = Math.max(0, this.tps.length - 1);
    if (this.gTarget === null) { this.gTarget = this.center; this.gPos = this.center; }
    this.gTarget = Math.max(0, Math.min(max, this.gTarget + Math.max(-3, Math.min(3, d * unit))));
    if (!this.gRaf) { const step = () => {
      const t = this.gTarget!; this.gPos += (t - this.gPos) * 0.18;
      const next = Math.round(this.gPos), cur = this.center;
      if (next !== cur) this.setWindow(cur + Math.sign(next - cur));   // one step per frame, never a jump
      if (Math.abs(t - this.gPos) < 0.02 && Math.round(t) === this.center) { this.gRaf = 0; this.gTarget = null; return; }
      this.gRaf = requestAnimationFrame(step);
    }; this.gRaf = requestAnimationFrame(step); }
  }
  // One details panel (Nik 2026-11-06): a single click selects a node (and highlights what it touches) without opening the panel;
  // a double-click, or the panel button, opens the one panel, keeping the node the first click selected (clicks.ts).
  // A click on nothing clears the selection.
  private lastClick: ClickMark | null = null;
  private click(ev: PointerEvent) {
    const last = this.lastClick; this.lastClick = null;
    if (opensPanel(last, ev, this.selected?.id ?? null)) { if (!this.panelOpen) this.setPanelOpen(true); return; }
    const n = this.hit(this.toWorld(ev));
    this.lastClick = clickMark(ev, n?.id ?? null);
    this.select(n);
  }
  select(n: N | null) {
    if(n!==this.selected)this.clearDetailScrollRestore();
    this.selected = n; this.renderDetail(); this.renderVis(); this.reheat(n ? 0.35 : 0.15);
    this.opts.onSelect?.(n ? { id: n.id, type: n.type, index: n.timeIndex } : null);
    this.opts.onViewChange?.();
  }
  stats() { return { nodes: this.nodes.size - this.tps.length, edges: this.links.length, timepoints: this.tps.length }; }
  /** Save only the current presentation, without source text, credentials or automatic project selection. */
  captureView():NavigatorViewState {
    const [lo]=this.windowRange(),anchor=this.selected?.type===TP&&this.inWindow(this.selected.timeIndex!)?this.selected:this.tps[this.center]??this.tps[lo];
    return {version:1,center:this.center,centerId:this.tps[this.center]?.id,span:this.span,windowStart:lo,anchored:this.anchored,selected:this.selected?.id??null,
      settled:this.keepLayout&&(this.sim?.alpha()??1)===0,
      ...(anchor?{anchor:{timepoint:anchor.id,offset:anchor.timeIndex!-lo}}:{}),
      camera:{x:this.world.x,y:this.world.y,scale:this.world.scale.x},viewport:{width:this.W,height:this.H},panelOpen:this.panelOpen,
      detailScroll:this.detailScrollTarget(),tracksScroll:this.el.vis.scrollTop,
      trackListScroll:Object.fromEntries([...this.el.vis.querySelectorAll<HTMLElement>('[data-scroll-key]')].map(el=>[el.dataset.scrollKey!,el.scrollTop])),
      hiddenLevels:[...this.hiddenLevels],hiddenTypes:[...this.hiddenTypes],hiddenNodes:[...this.hiddenNodes],solo:[...this.solo],expanded:[...this.open],mode:this.mode,
      layout:[...this.nodes.values()].filter(n=>!n.linear&&this.visible(n)&&this.inScope(n)&&Number.isFinite(n.x)&&Number.isFinite(n.y)).slice(0,500)
        .map(n=>({id:n.id,x:n.x!,y:n.y!,...this.labOff.get(n.id)}))};
  }

  // ── programmatic control (host apps, automation, the testbed) ──
  /** Select a node by id (or clear with null). Returns false if the id is unknown or out of scope. */
  selectById(id: string | null) {
    if (id == null) { this.select(null); return true; }
    const n = this.nodes.get(id); if (!n || !this.inScope(n)) return false;
    this.select(n); return true;
  }
  /**
   * Focus or Detailed (the toggle at the top centre). The selection, the positions and the zoom stay; nodes the new mode hides
   * fade out where they stand, and nodes it shows fade back in where they were.
   */
  setMode(mode: ViewMode) {
    if (mode === this.mode) return;
    const kept = this.sim.nodes().filter(n => shownIn(mode, n.type));
    for (const n of this.sim.nodes()) if (!shownIn(mode, n.type)) this.fading.add(n);
    this.mode = mode; this.renderModes(); this.releaseSizes();
    // Like a live update: every node already on screen holds still while the newcomers settle around it, then all freeze.
    this.sim.stop(); this.keepLayout = false; this.settleAt = 0;
    this.commit(0, true, true);
    // Newcomers take their size now (they still fade in), so they settle clear of each other and of the nodes already there.
    const keptSet = new Set(kept); this.refreshGaps(true);
    for (const n of this.sim.nodes()) if (!keptSet.has(n)) n.r = this.targetR(n);
    const pinned = kept.filter(n => !n.linear).map(n => ({ n, fx: n.fx, fy: n.fy }));
    for (const { n } of pinned) { n.fx = n.x; n.fy = n.y; n.vx = n.vy = 0; }
    // Long enough for newcomers that start on top of each other to part (each tick moves a node only a little).
    this.refreshCollide(); this.sim.alpha(0.3); for (let i = 0; i < 160; i++) this.sim.tick();
    for (const { n, fx, fy } of pinned) { n.fx = fx; n.fy = fy; n.vx = n.vy = 0; }
    this.freezeLayout(new Set(kept.map(n => n.id)));
    this.opts.onViewChange?.();
  }
  private renderModes() {
    for (const b of this.el.modes.querySelectorAll<HTMLElement>('[data-mode]')) {
      b.setAttribute('aria-checked', String(b.dataset.mode === this.mode));   // graph-navigator.css styles the chosen view
    }
  }
  /** Time points on (anchored) or hidden (radial gravity mode). */
  setRadial(on: boolean) { if (this.anchored === !on) return; this.anchored = !on;this.userLayoutChange(); this.commit(0.5);this.opts.onViewChange?.(); }
  /** Solo / hide by level ('L4') or type ('L4.CAST'). Empty arrays clear. */
  setVisibility(v: { solo?: string[]; hideLevels?: string[]; hideTypes?: string[] }) {
    if (v.solo) this.solo = new Set(v.solo);
    if (v.hideLevels) this.hiddenLevels = new Set(v.hideLevels);
    if (v.hideTypes) this.hiddenTypes = new Set(v.hideTypes);
    if ((v as any).hideNodes) this.hiddenNodes = new Set((v as any).hideNodes);
    this.userLayoutChange();this.commit(0.3);this.opts.onViewChange?.();
  }
  /** Everything an observer needs to know about what is on screen right now. */
  snapshot() {
    const [lo, hi] = this.windowRange();
    const scoped = [...this.nodes.values()].filter(n => n.type !== TP && this.inScope(n) && this.visible(n));
    const byType: Record<string, number> = {}; for (const n of scoped) byType[n.type] = (byType[n.type] ?? 0) + 1;
    const top = [...scoped].sort((a, b) => (b.sdeg ?? 0) - (a.sdeg ?? 0)).slice(0, 10).map(n => ({ id: n.id, type: n.type, label: n.label, weight: n.sdeg ?? 0 }));
    return {
      window: { lo, hi, span: this.span, of: this.tps.length }, mode: this.anchored ? 'anchored' : 'radial',
      selected: this.selected ? { id: this.selected.id, type: this.selected.type, label: this.selected.label, neighbours: this.scopedNeighbours(this.selected).size } : null,
      inScope: scoped.length, byType, heaviest: top, totals: this.stats(),
      settled: (this.sim?.alpha() ?? 0) < 0.01,
      visibility: { mode: this.mode, solo: [...this.solo], hideLevels: [...this.hiddenLevels], hideTypes: [...this.hiddenTypes] },
    };
  }
  /** Node ids/labels/types (for an agent picking something to select). */
  listNodes(scopedOnly = true) {
    return [...this.nodes.values()].filter(n => n.type !== TP && (!scopedOnly || this.inScope(n))).map(n => ({ id: n.id, type: n.type, label: n.label }));
  }

  // ───────────────────────────────────────────── panels
  private updatePanelMode() {
    const hasSelection = !!this.selected;
    this.el.vis.hidden = hasSelection;
    this.el.detail.hidden = !hasSelection;
    this.el.sidebar.dataset.hasSelection = String(hasSelection);
  }
  private setPanelOpen(open: boolean, animated = true) {
    const layout=this.root.querySelector<HTMLElement>('[data-layout]')!,transition=layout.style.transition;
    if(!animated)layout.style.transition='none';
    this.panelOpen = open;
    this.root.dataset.panelOpen = String(open);
    this.el.toggle.setAttribute('aria-expanded', String(open));
    this.el.toggle.setAttribute('aria-label', `${open ? 'Hide' : 'Show'} graph sidebar`);
    this.el.toggle.setAttribute('title', `${open ? 'Hide' : 'Show'} graph sidebar`);
    this.el.sidebar.setAttribute('aria-hidden', String(!open));
    this.el.sidebar.toggleAttribute('inert', !open);
    const chevron = this.el.toggle.querySelector('[data-chevron]');
    chevron?.classList.toggle('rotate-180', open);
    if(!animated){layout.getBoundingClientRect();layout.style.transition=transition;}
    this.opts.onViewChange?.();
  }
  private barMotion:{stop:()=>void}[]=[];
  private renderBar(animated = true) {
    for(const motion of this.barMotion)motion.stop();this.barMotion=[];
    const n = this.tps.length; if (!n) { this.el.win.style.opacity = '0'; return; }
    const tr = this.el.track.getBoundingClientRect(), br = this.el.bar.getBoundingClientRect();
    const x = (i: number) => tr.left - br.left + (i / Math.max(n - 1, 1)) * tr.width;
    const [lo, hi] = this.windowRange();
    this.el.win.style.opacity = '1';
    const spring = { type: 'spring' as const, stiffness: 420, damping: 38 };
    const windowStyle={left:`${x(lo)-6}px`,width:`${Math.max(12,x(hi)-x(lo))+12}px`};
    if(animated)this.barMotion=[animate(this.el.win,windowStyle,spring)];
    else Object.assign(this.el.win.style,windowStyle);
    const s = this.stats();
    this.el.hud.style.display = 'none'; void `<span class="font-semibold text-ink-100">${s.nodes}</span> nodes · <span class="font-semibold text-ink-100">${s.edges}</span> edges · time points <span class="font-semibold text-focus">${lo + 1}–${hi + 1}</span> of ${n}`;
  }
  // Visibility as editor tracks: [▸ fold] ● name … count [S] [eye]; levels fold open into their node types
  private open = new Set<string>();
  private panelMarkup=new WeakMap<HTMLElement,string>();
  private detailNode:string|undefined;
  private pendingDetailScroll:{node:N;preview:HTMLImageElement;top:number;cleanup:()=>void}|undefined;
  private clearDetailScrollRestore(){this.pendingDetailScroll?.cleanup();}
  private detailScrollTarget(){const pending=this.pendingDetailScroll;return pending&&pending.node===this.selected?pending.top:this.el.detail.scrollTop;}
  private restoreDetailScroll(top:number){
    this.clearDetailScrollRestore();
    const panel=this.el.detail,node=this.selected,preview=panel.querySelector<HTMLImageElement>('img[data-preview]');
    panel.scrollTop=top;
    if(!node||!preview||preview.complete||top<=0)return;
    let frame=0;
    const intentEvents=['wheel','touchstart','pointerdown','keydown'];
    const pending={node,preview,top,cleanup:()=>{}};
    const cleanup=()=>{
      cancelAnimationFrame(frame);preview.removeEventListener('load',ready);preview.removeEventListener('error',ready);
      for(const event of intentEvents)panel.removeEventListener(event,cancel,true);
      if(this.pendingDetailScroll===pending)this.pendingDetailScroll=undefined;
    };
    const cancel=()=>{cleanup();this.opts.onViewChange?.();};
    const ready=()=>{
      frame=requestAnimationFrame(()=>{
        if(this.pendingDetailScroll!==pending)return;
        const sameContext=this.selected===node&&panel.contains(preview);cleanup();
        // Read the final image layout before replacing a browser-clamped/anchored
        // offset. Only real input cancels the requested view; scroll events do not.
        if(sameContext)panel.scrollTop=Math.min(top,Math.max(0,panel.scrollHeight-panel.clientHeight));
        this.opts.onViewChange?.();
      });
    };
    pending.cleanup=cleanup;this.pendingDetailScroll=pending;
    preview.addEventListener('load',ready,{once:true});preview.addEventListener('error',ready,{once:true});
    for(const event of intentEvents)panel.addEventListener(event,cancel,{capture:true,passive:true});
  }
  private replacePanel(panel:HTMLElement,html:string,preserveScroll=true) {
    if(this.panelMarkup.get(panel)===html)return false;
    const top=panel===this.el.detail?this.detailScrollTarget():panel.scrollTop,left=panel.scrollLeft;
    const nested=new Map([...panel.querySelectorAll<HTMLElement>('[data-scroll-key]')].map(el=>[el.dataset.scrollKey!,el.scrollTop]));
    const focused=document.activeElement instanceof HTMLElement&&panel.contains(document.activeElement)?document.activeElement:null;
    const key=focused?['data-pick','data-node','data-act','data-key'].filter(k=>focused.hasAttribute(k)).map(k=>`[${k}="${CSS.escape(focused.getAttribute(k)!)}"]`).join(''):'';
    if(panel===this.el.detail)this.clearDetailScrollRestore();
    panel.innerHTML=html;this.panelMarkup.set(panel,html);
    if(preserveScroll){
      if(key)panel.querySelector<HTMLElement>(key)?.focus({preventScroll:true});
      if(panel===this.el.detail)this.restoreDetailScroll(top);else panel.scrollTop=top;
      panel.scrollLeft=left;
      for(const el of panel.querySelectorAll<HTMLElement>('[data-scroll-key]'))el.scrollTop=nested.get(el.dataset.scrollKey!)??0;
    }else panel.scrollTop=panel.scrollLeft=0;
    return true;
  }
  private renderVis() {
    this.updatePanelMode();
    const byLevel: Partial<Record<Level, Record<string, number>>> = {};
    for (const n of this.nodes.values()) if (n.type !== TP && n.act > 0 && shownIn(this.mode, n.type)) { const l = n.level as Level; (byLevel[l] ??= {})[n.type] = (byLevel[l]![n.type] ?? 0) + 1; }
    for (const n of this.nodes.values()) if (n.type !== TP && shownIn(this.mode, n.type)) { const l = n.level as Level; (byLevel[l] ??= {})[n.type] ??= 0; }
    const eye = (on: boolean) => on
      ? `<svg viewBox="0 0 24 24" class="size-4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`
      : `<svg viewBox="0 0 24 24" class="size-4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 3l18 18"/><path d="M10.6 5.1A10 10 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6C3.7 8.4 2 12 2 12s3.5 7 10 7c1.9 0 3.6-.6 5-1.4"/></svg>`;
    const sBtn = (key: string) => `<button data-act="solo" data-key="${esc(key)}" title="Solo (combine several)" class="grid size-6 place-items-center rounded-md text-[11px] font-bold transition-colors ${this.solo.has(key) ? 'bg-solo text-ink-900' : 'bg-ink-800 text-ink-500 hover:text-ink-100'}">S</button>`;
    const eBtn = (act: string, key: string, on: boolean) => `<button data-act="${act}" data-key="${esc(key)}" title="${on ? 'Hide' : 'Show'}" class="grid size-6 place-items-center rounded-md transition-colors ${on ? 'bg-ink-800 text-ink-100 hover:bg-ink-700' : 'bg-transparent text-ink-500 hover:text-ink-300'}">${eye(on)}</button>`;
    const levels: Level[] = [...LEVELS, ...(byLevel.U ? ['U' as Level] : [])];
    const soloOn = this.solo.size > 0;
    const html = `
      <div class="mb-2 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[.18em] text-ink-300">Tracks
        <span class="normal-case tracking-normal text-ink-500">in view only</span>
        <button data-act="reset" class="ml-auto normal-case tracking-normal text-focus hover:underline">reset</button></div>
      <div class="space-y-1">
      <div class="flex items-center gap-2 rounded-lg bg-ink-900 px-2 py-1.5">
        <span class="size-6 shrink-0"></span><span class="grid size-3 place-items-center rounded-full border-2 border-[#e5484d]"><span class="size-1 rounded-full bg-[#e5484d]"></span></span><span class="flex-1 font-medium">Time points</span>
        <i class="not-italic tabular-nums text-ink-500">${this.windowRange()[1] - this.windowRange()[0] + 1}</i>
        <span class="size-6"></span>${eBtn('tps', '', this.anchored)}</div>
      ${levels.map(l => {
        const types = Object.entries(byLevel[l] ?? {}).sort(), total = types.reduce((a, [, c]) => a + c, 0), h = LEVEL_HUE[l];
        if (!types.length) return '';
        const lon = !this.hiddenLevels.has(l), isOpen = this.open.has(l);
        const lit = soloOn ? this.solo.has(l) || types.some(([t]) => this.solo.has(t)) : lon;
        return `<div class="rounded-lg bg-ink-900 ${lit ? '' : 'opacity-50'}">
          <div class="flex items-center gap-2 px-2 py-1.5">
            <button data-act="fold" data-key="${l}" title="${isOpen ? 'Collapse' : 'Expand'} node types" class="grid size-6 shrink-0 place-items-center rounded-md border transition-colors ${isOpen ? 'border-focus/60 bg-focus/15 text-focus' : 'border-ink-700 bg-ink-800 text-ink-300 hover:border-ink-500 hover:text-ink-100'}">
              <svg viewBox="0 0 24 24" class="size-4 transition-transform duration-200 ${isOpen ? 'rotate-90' : ''}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg></button>
            <span class="size-2.5 rounded-full" style="background:hsl(${h} 75% 60%)"></span>
            <button data-act="fold" data-key="${l}" class="flex-1 truncate text-left font-medium">${l === 'U' ? 'Unassigned' : `${l} · ${LEVEL_NAMES[l]}`}</button>
            <i class="not-italic tabular-nums ${total ? 'text-ink-300' : 'text-ink-500'}">${total}</i>${sBtn(l)}${eBtn('level', l, lon)}
          </div>
          ${isOpen ? `<div class="space-y-0.5 pb-1.5 pl-8 pr-2">${types.map(([t, c]) => {
            const ton = lon && !this.hiddenTypes.has(t), tOpen = this.open.has('t:' + t);
            const members = tOpen ? [...this.nodes.values()].filter(n => n.type === t && n.act > 0).sort((a, b) => (b.sdeg ?? 0) - (a.sdeg ?? 0) || a.label.localeCompare(b.label)) : [];
            return `<div class="flex items-center gap-2 rounded-md px-1 py-0.5 hover:bg-ink-800 ${(soloOn ? this.solo.has(t) || this.solo.has(l) : ton) ? '' : 'opacity-50'}">
              <button data-act="fold" data-key="t:${esc(t)}" title="${tOpen ? 'Hide' : 'Show'} each ${esc(typeName(t))}" class="grid size-5 shrink-0 place-items-center rounded text-ink-400 hover:text-ink-100"><svg viewBox="0 0 24 24" class="size-3.5 transition-transform duration-200 ${tOpen ? 'rotate-90' : ''}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg></button>
              <span class="size-2 rounded-full" style="background:hsl(${typeHue(t)} 80% 62%)"></span><button data-act="fold" data-key="t:${esc(t)}" class="flex-1 truncate text-left capitalize">${esc(typeName(t))}</button>
              <i class="not-italic tabular-nums ${c ? 'text-ink-300' : 'text-ink-500'}">${c}</i>${sBtn(t)}${eBtn('type', t, ton)}</div>
            ${tOpen ? `<div data-scroll-key="${esc(t)}" class="ml-6 max-h-56 space-y-px overflow-y-auto border-l border-ink-700 pl-2">${members.length ? members.map(n => {
              const non = ton && !this.hiddenNodes.has(n.id), sel = this.selected?.id === n.id;
              return `<div class="flex items-center gap-1.5 rounded px-1 py-px ${sel ? 'bg-focus/15' : 'hover:bg-ink-800'} ${(soloOn ? this.solo.has(n.id) || this.solo.has(t) || this.solo.has(l) : non) ? '' : 'opacity-50'}">
                <button data-pick="${esc(n.id)}" title="Select" class="flex-1 truncate text-left text-[11px] ${sel ? 'text-focus' : 'text-ink-200'}">${esc(n.label)}</button>
                <i class="not-italic tabular-nums text-[10px] text-ink-500" title="connections">${n.sdeg ?? 0}</i>${sBtn(n.id)}${eBtn('node', n.id, non)}</div>`;
            }).join('') : '<div class="px-1 py-0.5 text-[11px] text-ink-500">none in view</div>'}</div>` : ''}`;
          }).join('')}</div>` : ''}
        </div>`;
      }).join('')}</div>`;
    this.replacePanel(this.el.vis,html);
  }
  // Rename from the details panel (opts.onRename): the node being renamed, a save in flight, and the last refusal shown under the name.
  private renaming: string | null = null;
  private renameBusy = false;
  private renameError = '';
  private startRename() {
    this.renaming = this.selected!.id; this.renameError = ''; this.renderDetail();
    const input = this.el.detail.querySelector<HTMLInputElement>('[data-rename-input]'); input?.focus(); input?.select();
  }
  private endRename() { this.renaming = null; this.renameError = ''; this.renderDetail(); }
  private async saveRename() {
    const n = this.selected, input = this.el.detail.querySelector<HTMLInputElement>('[data-rename-input]');
    if (!n || !input || this.renameBusy || !this.opts.onRename) return;
    const name = input.value.replace(/\s+/g, ' ').trim();
    if (!name || name === n.label) return this.endRename();
    this.renameBusy = true; this.renameError = ''; this.renderDetail();
    try {
      await this.opts.onRename({ id: n.id, type: n.type, label: n.label }, name);
      // The live feed sends the new name too; it shows at once here, on the panel and the graph.
      n.label = name; this.renaming = null; this.renameBusy = false; this.renderDetail(); this.renderVis(); this.opts.onViewChange?.();
    } catch (error) {
      this.renameBusy = false; this.renameError = (error as Error)?.message || 'The name could not be saved.'; this.renderDetail();
      const again = this.el.detail.querySelector<HTMLInputElement>('[data-rename-input]'); if (again) { again.value = name; again.focus(); }
    }
  }
  // Merge by drag (opts.onMerge): the character under a dragged character, the pair awaiting confirmation, a merge in flight and
  // its last refusal. Unlink (opts.onUnmerge): the member being unlinked and the last refusal, on the node it was shown under.
  private mergeTarget: N | null = null;
  private mergeDrag: N | null = null;
  private mergeAsk: { a: N; into: N } | null = null;
  private mergeBusy = false;
  private mergeError = '';
  private unlinkBusy: string | null = null;
  private unlinkError: { node: string; message: string } | null = null;
  private mergeTargetAt(dragged: N, p: { x: number; y: number }) {
    if (!this.opts.onMerge || !isCast(dragged.type)) return null;
    const under = this.hit(p, dragged);
    return under && canMerge(dragged, under) ? under : null;
  }
  private startMergeDrag(n: N) {
    if (this.mergeDrag || !this.opts.onMerge || !isCast(n.type)) return;
    this.mergeDrag = n; this.refreshCollide();
  }
  private endMergeDrag() {
    this.mergeTarget = null;
    if (this.mergeDrag) { this.mergeDrag = null; this.refreshCollide(); }
  }
  private askMerge(a: N, into: N) {
    if (this.mergeBusy) return;
    this.mergeAsk = { a, into }; this.mergeError = '';
    if (!this.panelOpen) this.setPanelOpen(true);
    this.select(into);
    const confirm = this.el.detail.querySelector<HTMLElement>('[data-merge-confirm]');
    confirm?.scrollIntoView({ block: 'nearest' }); confirm?.querySelector<HTMLButtonElement>('[data-merge-act="confirm"]')?.focus({ preventScroll: true });
  }
  private endMerge() { this.mergeAsk = null; this.mergeError = ''; this.renderDetail(); }
  private async confirmMerge() {
    const ask = this.mergeAsk;
    if (!ask || this.mergeBusy || !this.opts.onMerge) return;
    this.mergeBusy = true; this.mergeError = ''; this.renderDetail();
    try {
      await this.opts.onMerge({ id: ask.a.id, type: ask.a.type, label: ask.a.label }, { id: ask.into.id, type: ask.into.type, label: ask.into.label });
      // The live feed carries the merged graph; the panel and tracks re-render now so the confirm closes at once.
      this.mergeAsk = null; this.mergeBusy = false; this.renderDetail(); this.renderVis(); this.opts.onViewChange?.();
    } catch (error) {
      this.mergeBusy = false; this.mergeError = (error as Error)?.message || 'The two could not be merged.'; this.renderDetail();
      this.el.detail.querySelector<HTMLButtonElement>('[data-merge-act="confirm"]')?.focus();
    }
  }
  private async unlink(memberId: string) {
    const n = this.selected;
    if (!n || this.unlinkBusy || !this.opts.onUnmerge) return;
    const member = otherNames(this.opts.identityOf?.(n.id), n.id).find(m => m.id === memberId);
    if (!member) return;
    this.unlinkBusy = member.id; this.unlinkError = null; this.renderDetail();
    try {
      await this.opts.onUnmerge({ id: member.id, label: member.label });
      this.unlinkBusy = null; this.renderDetail(); this.renderVis(); this.opts.onViewChange?.();
    } catch (error) {
      this.unlinkBusy = null; this.unlinkError = { node: n.id, message: (error as Error)?.message || `${member.label} could not be unlinked.` }; this.renderDetail();
      this.el.detail.querySelector<HTMLButtonElement>(`[data-unmerge-act="${CSS.escape(member.id)}"]`)?.focus();
    }
  }
  private renderDetail() {
    if(this.pendingDetailScroll?.node!==this.selected)this.clearDetailScrollRestore();
    // Another node opened: a rename in progress on the old one is dropped (never applied to the new one).
    if (this.renaming && this.renaming !== this.selected?.id && !this.renameBusy) { this.renaming = null; this.renameError = ''; }
    // Likewise a merge awaiting confirmation (or one whose dragged character has left the graph), and an old unlink refusal.
    if (this.mergeAsk && !this.mergeBusy && (this.mergeAsk.into.id !== this.selected?.id || !this.nodes.has(this.mergeAsk.a.id))) { this.mergeAsk = null; this.mergeError = ''; }
    if (this.unlinkError && this.unlinkError.node !== this.selected?.id) this.unlinkError = null;
    this.updatePanelMode();
    const n = this.selected;
    if (!n) { this.replacePanel(this.el.detail,'',false);this.detailNode=undefined; return; }
    // The panel's "Show all" and "Show script" toggles belong to the node they were opened on.
    if (this.panelKeysNode !== n.id) { this.panelKeysNode = n.id; this.panelKeys.clear(); }
    const ask = this.mergeAsk?.into.id === n.id ? this.mergeAsk : null;
    const identity = this.opts.identityOf?.(n.id) ?? null;
    const others = isCast(n.type) && this.opts.identityOf ? otherNames(identity, n.id) : [];
    const html = detailHtml(this.panelView(identity), n, {
      rename: this.opts.onRename && n.type !== TP ? { editing: this.renaming === n.id, busy: this.renameBusy, error: this.renameError } : null,
      confirm: ask ? mergeConfirmHtml(ask.a, ask.into, this.mergeBusy, this.mergeError) : '',
      identities: identitiesHtml(others, !!this.opts.onUnmerge, this.unlinkBusy, this.unlinkError?.node === n.id ? this.unlinkError.message : ''),
      locked: this.renameBusy || this.mergeBusy || !!this.unlinkBusy,
    });
    // A live update while the name is being typed keeps the typed text and the caret.
    const typing=this.renaming===n.id?this.el.detail.querySelector<HTMLInputElement>('[data-rename-input]'):null;
    const draft=typing&&{value:typing.value,focused:document.activeElement===typing,from:typing.selectionStart,to:typing.selectionEnd};
    const changed=this.replacePanel(this.el.detail,html,this.detailNode===n.id);this.detailNode=n.id;
    const field=draft&&changed?this.el.detail.querySelector<HTMLInputElement>('[data-rename-input]'):null;
    if(field&&draft){field.value=draft.value;if(draft.focused){field.focus();field.setSelectionRange(draft.from,draft.to);}}
    if(changed){const preview=this.el.detail.querySelector<HTMLImageElement>('[data-preview]');preview?.addEventListener('error',()=>preview.remove(),{once:true});}
  }
  // The details panel's view of the graph. Links keep their kinds here (the adjacency has none), rebuilt when the links change.
  private panelKeys = new Set<string>();
  private panelKeysNode: string | undefined;
  private linkIndex: { of: L[]; size: number; map: Map<string, PanelLink[]> } | null = null;
  private linksOf(id: string): PanelLink[] {
    if (this.linkIndex?.of !== this.links || this.linkIndex.size !== this.links.length) {
      const map = new Map<string, PanelLink[]>();
      const add = (a: string, b: string, kind: string, out: boolean) => { let l = map.get(a); if (!l) map.set(a, (l = [])); l.push({ id: b, kind, out }); };
      for (const l of this.links) { add(l.source.id, l.target.id, l.kind ?? '', true); add(l.target.id, l.source.id, l.kind ?? '', false); }
      this.linkIndex = { of: this.links, size: this.links.length, map };
    }
    return this.linkIndex.map.get(id) ?? [];
  }
  private panelView(identity: PanelIdentity | null): PanelView {
    return {
      node: id => this.nodes.get(id),
      neighbours: id => [...(this.adj.get(id) ?? [])],
      scoped: id => { const n = this.nodes.get(id); return n ? [...this.scopedNeighbours(n)] : []; },
      links: id => this.linksOf(id),
      inView: tp => tp.timeIndex != null && this.inWindow(tp.timeIndex),
      identity,
      open: this.panelKeys,
      script: this.opts.sourceLines ? {
        text: id => this.scriptText.get(id),
        waiting: id => this.scriptWait.has(id),
        failed: id => this.scriptFailed.has(id),
        want: ids => this.fetchScript(ids),
      } : null,
    };
  }
  // Script text per time point from opts.sourceLines: fetched on "Show script", kept until another graph loads. A failed fetch is not
  // retried on every render (that would loop); hiding and showing the script again retries it.
  private scriptText = new Map<string, string>();
  private scriptWait = new Set<string>();
  private scriptFailed = new Set<string>();
  private fetchScript(ids: string[]) {
    const want = ids.filter(id => !this.scriptText.has(id) && !this.scriptWait.has(id) && !this.scriptFailed.has(id)), ask = this.opts.sourceLines;
    if (!want.length || !ask) return;
    for (const id of want) this.scriptWait.add(id);
    // The panel asks while it renders; the answer (or the failure) renders it again once its markup is in place.
    queueMicrotask(() => { void Promise.resolve().then(() => ask(want))
      .then(got => { for (const id of want) this.scriptText.set(id, typeof got?.[id] === 'string' ? got[id] : ''); })
      .catch(error => { for (const id of want) this.scriptFailed.add(id); console.warn('Graph Navigator: the script text could not be loaded', error); })
      .finally(() => { for (const id of want) this.scriptWait.delete(id); this.renderDetail(); }); });
  }
}

