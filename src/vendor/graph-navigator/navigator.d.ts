import { type SimulationNodeDatum } from 'd3-force';
import './graph-navigator.css';
import { type Graph, type GNode, type GEdge, type TimePoint, type NodeMedia, type NavigatorViewState, type Level } from './types';
interface N extends SimulationNodeDatum {
    id: string;
    type: string;
    label: string;
    level: Level | 'T';
    props?: Record<string, unknown>;
    timeIndex?: number;
    thumbnail_url?: string;
    thumbnail_ratio?: number | null;
    media?: NodeMedia[];
    act: number;
    deg: number;
    linear: boolean;
    sdeg?: number;
    r: number;
    a: number;
    tx?: number;
    bx0?: number;
    bx1?: number;
    lw?: number;
    lh?: number;
}
export interface NavigatorOptions {
    onWindow?: (lo: number, hi: number) => void;
    onSelect?: (n: {
        id: string;
        type: string;
        index?: number;
    } | null) => void;
    onViewChange?: () => void;
    /**
     * Rename a node from its details panel (a pencil beside the name). The host writes the name and resolves once it is saved; a
     * rejection's message is shown under the name and the field stays open. Without this option no pencil is shown.
     */
    onRename?: (n: {
        id: string;
        type: string;
        label: string;
    }, name: string) => Promise<void>;
    /**
     * Merge two characters into one person: drag character `a` onto character `into`, then confirm in the details panel. The host
     * writes the merge and resolves once it is saved; a rejection's message is shown in the confirm. Without this option a drop does
     * nothing new.
     */
    onMerge?: (a: {
        id: string;
        type: string;
        label: string;
    }, into: {
        id: string;
        type: string;
        label: string;
    }) => Promise<void>;
    /** Unlink one name from the identity it was merged into (the Unlink beside it under Identities); a rejection's message shows there. */
    onUnmerge?: (member: {
        id: string;
        label: string;
    }) => Promise<void>;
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
/** One name an identity goes by, and the time points it appears in under that name. */
export interface PanelName {
    id: string;
    label: string;
    timepoints: string[];
}
/** A node's identity group, supplied by the host (NavigatorOptions.identityOf). */
export interface PanelIdentity {
    /** The node's own name first, then every other name it goes by. */
    names: PanelName[];
    areas: (PanelName & {
        members: PanelName[];
        present: {
            node: string;
            timepoints: string[];
        }[];
    })[];
    disguises: {
        node: string;
        of: string;
        timepoints: string[];
    }[];
}
export declare class GraphNavigator {
    private root;
    private opts;
    private static nextSidebarId;
    private app;
    private world;
    private edgeG;
    private nodeG;
    private frameLayer;
    private frameImages;
    private leaderG;
    private labels;
    private topG;
    private topText;
    private labelPool;
    private labOff;
    private sim;
    private nodes;
    private links;
    private adj;
    private tps;
    private W;
    private H;
    center: number;
    span: number;
    anchored: boolean;
    hiddenLevels: Set<string>;
    hiddenTypes: Set<string>;
    hiddenNodes: Set<string>;
    solo: Set<string>;
    selected: N | null;
    hover: N | null;
    private el;
    private panelOpen;
    private ready;
    private keepLayout;
    private stableIds;
    private windowStart;
    private settleAt;
    private lastFrameAt;
    private nodeDragActive;
    private timelineDragActive;
    constructor(root: HTMLElement, opts?: NavigatorOptions);
    private init;
    private measure;
    private get tpY();
    private get beatY();
    load(g: Graph, view?: NavigatorViewState): Promise<void>;
    sync(g: Graph): Promise<void>;
    addTimepoint(t: TimePoint, quiet?: boolean): void;
    addNode(d: GNode, quiet?: boolean): void;
    addEdge(e: GEdge, quiet?: boolean): void;
    private commit;
    private scrollV;
    private _tk;
    private gimbal;
    private _dk;
    private _dtp;
    private tpOf;
    private bb;
    private collideR;
    private refreshCollide;
    private reheat;
    private snapAppearance;
    private freezeLayout;
    private userLayoutChange;
    private levelY;
    private tpTargetX;
    private placeLinear;
    private beatSpan;
    private timeForce;
    windowRange(): [number, number];
    inWindow(i: number): boolean;
    setWindow(center: number, span?: number): void;
    private computeActivity;
    inScope(n: N): boolean;
    private scopedNeighbours;
    visible(n: N): boolean;
    private releaseFrame;
    private frameSize;
    private frameImage;
    private frame;
    private drawLabels;
    private toWorld;
    private hit;
    private bindInput;
    private gTarget;
    private gPos;
    private gRaf;
    private glide;
    select(n: N | null): void;
    stats(): {
        nodes: number;
        edges: number;
        timepoints: number;
    };
    /** Save only the current presentation, without source text, credentials or automatic project selection. */
    captureView(): NavigatorViewState;
    /** Select a node by id (or clear with null). Returns false if the id is unknown or out of scope. */
    selectById(id: string | null): boolean;
    /** Time points on (anchored) or hidden (radial gravity mode). */
    setRadial(on: boolean): void;
    /** Solo / hide by level ('L4') or type ('L4.CAST'). Empty arrays clear. */
    setVisibility(v: {
        solo?: string[];
        hideLevels?: string[];
        hideTypes?: string[];
    }): void;
    /** Everything an observer needs to know about what is on screen right now. */
    snapshot(): {
        window: {
            lo: number;
            hi: number;
            span: number;
            of: number;
        };
        mode: string;
        selected: {
            id: string;
            type: string;
            label: string;
            neighbours: number;
        } | null;
        inScope: number;
        byType: Record<string, number>;
        heaviest: {
            id: string;
            type: string;
            label: string;
            weight: number;
        }[];
        totals: {
            nodes: number;
            edges: number;
            timepoints: number;
        };
        settled: boolean;
        visibility: {
            solo: string[];
            hideLevels: string[];
            hideTypes: string[];
        };
    };
    /** Node ids/labels/types (for an agent picking something to select). */
    listNodes(scopedOnly?: boolean): {
        id: string;
        type: string;
        label: string;
    }[];
    private updatePanelMode;
    private setPanelOpen;
    private barMotion;
    private renderBar;
    private open;
    private panelMarkup;
    private detailNode;
    private pendingDetailScroll;
    private clearDetailScrollRestore;
    private detailScrollTarget;
    private restoreDetailScroll;
    private replacePanel;
    private renderVis;
    private renderDetail;
}
export {};
