// The surface of Story Atom's Graph Navigator this app uses (the library is aliased in vite.config.ts to its built dist/).
declare module '@storyatom/graph-navigator' {
  export interface Graph { project?: { id: string | null; name?: string }; timepoints: unknown[]; nodes: unknown[]; edges: unknown[] }
  export interface NavigatorOptions {
    onWindow?: (lo: number, hi: number) => void;
    onSelect?: (n: { id: string; type: string; index?: number } | null) => void;
    onViewChange?: () => void;
  }
  export class GraphNavigator {
    constructor(root: HTMLElement, opts?: NavigatorOptions);
    load(g: Graph, view?: unknown): Promise<void>;
    /** Live update: adds/removes what changed, keeps camera, window and selection. */
    sync(g: Graph): Promise<void>;
    setWindow(center: number, span?: number): void;
    selectById(id: string | null): void;
    stats(): { nodes: number; edges: number; timepoints: number };
  }
}
