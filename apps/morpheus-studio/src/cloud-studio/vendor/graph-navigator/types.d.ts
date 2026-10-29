export interface NodeMedia {
    media_id: string;
    thumbnail_url: string;
    mime_type: 'image/webp';
    role: string;
    slot?: string;
    workspace_id?: string | null;
    time_point?: string | null;
    source_node?: string;
    sequence?: number;
    label?: string;
    section?: 'appearance' | 'storyboard' | 'reference' | 'profile';
    width?: number | null;
    height?: number | null;
}
export interface TimePoint {
    id: string;
    index: number;
    label: string;
    start?: number;
    end?: number;
    /** Host-signed WebP thumbnail only, not the original. */
    thumbnail_url?: string;
    thumbnail_ratio?: number | null;
    media?: NodeMedia[];
    props?: Record<string, unknown>;
}
export interface GNode {
    id: string;
    type: string;
    label: string;
    props?: Record<string, unknown>;
    thumbnail_url?: string;
    thumbnail_ratio?: number | null;
    media?: NodeMedia[];
}
export interface GEdge {
    source: string;
    target: string;
    kind?: string;
}
export interface Graph {
    project?: {
        id: string;
        name: string;
        note?: string;
    };
    source?: {
        name: string;
        text: string;
    };
    timepoints: TimePoint[];
    nodes: GNode[];
    edges: GEdge[];
}
/** Presentation-only state scoped by the host to the explicitly opened project. */
export interface NavigatorViewState {
    version: 1;
    center: number;
    span: number;
    windowStart: number;
    anchored: boolean;
    selected: string | null;
    centerId?: string;
    anchor?: {
        timepoint: string;
        offset: number;
    };
    settled?: boolean;
    camera: {
        x: number;
        y: number;
        scale: number;
    };
    viewport: {
        width: number;
        height: number;
    };
    panelOpen: boolean;
    detailScroll: number;
    tracksScroll: number;
    trackListScroll?: Record<string, number>;
    hiddenLevels: string[];
    hiddenTypes: string[];
    hiddenNodes: string[];
    solo: string[];
    expanded: string[];
    layout: {
        id: string;
        x: number;
        y: number;
        ox?: number;
        oy?: number;
    }[];
}
export type Level = 'L1' | 'L2' | 'L3' | 'L4' | 'L5' | 'L6' | 'U';
export declare const LEVELS: Level[];
export declare const LEVEL_NAMES: Record<Level, string>;
export declare const LEVEL_HUE: Record<Level, number>;
export declare const levelOf: (t: string) => Level;
export declare const typeName: (t: string) => string;
export declare const TYPE_HUE: Record<string, number>;
export declare const typeHue: (t: string) => number;
export declare const esc: (s: unknown) => string;
