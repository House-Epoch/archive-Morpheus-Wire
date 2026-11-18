// The Story Atom Graph Navigator. The Studio keeps no copy of it: the page imports the module Story Atom serves
// (/sdk/navigator/graph-navigator.js and .css, through the Studio's /studio-api/navigator/), so it shows exactly the navigator
// Story Atom ships. Below is only what the Studio reads and calls: the graph it streams from Story Atom and the navigator's
// options and methods.

export type NodeMedia = { media_id: string; thumbnail_url: string; role: string; label?: string; time_point?: string | null; width?: number | null; height?: number | null };
export type TimePoint = { id: string; index: number; label: string; thumbnail_url?: string; thumbnail_ratio?: number | null; media?: NodeMedia[]; props?: Record<string, unknown> };
export type GNode = { id: string; type: string; label: string; props?: Record<string, unknown>; thumbnail_url?: string; thumbnail_ratio?: number | null; media?: NodeMedia[] };
export type GEdge = { source: string; target: string; kind?: string };
export type Graph = { project?: { id: string; name: string; note?: string }; source?: { name: string; text: string }; timepoints: TimePoint[]; nodes: GNode[]; edges: GEdge[] };

type Named = { id: string; type: string; label: string };
type PanelName = { id: string; label: string; timepoints: string[] };
/** A node's identity group for the details panel: its own name first, then every other name it goes by (src/studio/identity.ts). */
export type PanelIdentity = {
  names: PanelName[];
  areas: (PanelName & { members: PanelName[]; present: { node: string; timepoints: string[] }[] })[];
  disguises: { node: string; of: string; timepoints: string[] }[];
};
export type NavigatorOptions = {
  onWindow?: (lo: number, hi: number) => void;
  onSelect?: (n: { id: string; type: string; index?: number } | null) => void;
  onViewChange?: () => void;
  onRename?: (n: Named, name: string) => Promise<void>;
  onMerge?: (a: Named, into: Named) => Promise<void>;
  onUnmerge?: (member: { id: string; label: string }) => Promise<void>;
  identityOf?: (id: string) => PanelIdentity | null;
  sourceLines?: (timepoints: string[]) => Promise<Record<string, string>>;
  /** The explicit DOM + Pixi theme bridge (src/design/foundations/adapters.mjs toGraphThemeAdapter). */
  theme?: object;
  /** Overrides the OS reduced-motion preference when the host manages it. */
  reducedMotion?: boolean;
};
export type NavigatorMode = 'focus' | 'detailed' | 'narrative';
export interface GraphNavigator {
  mode: NavigatorMode;
  setMode(mode: NavigatorMode): void;
  /** Applies a theme bridge (and reducedMotion) to the DOM and the Pixi canvas; older navigator builds may lack it. */
  setTheme?(theme: object): void;
  load(g: Graph): Promise<void>;
  sync(g: Graph): Promise<void>;
  windowRange(): [number, number];
  selectById(id: string | null): boolean;
  /** The node under a screen point, or null. */
  nodeAt(clientX: number, clientY: number): Named | null;
  /** The ringed node: set it to a node nodeAt returned (a picture dragged over it), or null. */
  hover: Named | null;
}
export type NavigatorModule = { GraphNavigator: new (root: HTMLElement, opts?: NavigatorOptions) => GraphNavigator };

export const NAVIGATOR_URL = '/studio-api/navigator/graph-navigator.js';
export const NAVIGATOR_CSS = '/studio-api/navigator/graph-navigator.css';

let loading: Promise<NavigatorModule> | null = null, failures = 0;
/** The navigator module and its stylesheet, fetched once per page. After a failed fetch the next call asks again. */
export function loadNavigator(): Promise<NavigatorModule> {
  if (!document.querySelector(`link[href="${NAVIGATOR_CSS}"]`)) {
    const link = Object.assign(document.createElement('link'), { rel: 'stylesheet', href: NAVIGATOR_CSS });
    document.head.append(link);
  }
  // A browser may remember a module URL that failed, so each retry asks with its own query.
  const url = NAVIGATOR_URL + (failures ? '?retry=' + failures : '');
  loading ??= (import(/* @vite-ignore */ url) as Promise<NavigatorModule>).catch(error => { loading = null; failures++; throw error; });
  return loading;
}
