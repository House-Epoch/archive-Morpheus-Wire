import './source-view.css';
export interface TimePoint {
    id: string;
    index: number;
    label: string;
    start?: number;
    end?: number;
}
export type SourceMode = 'engine' | 'spec25';
type TPx = TimePoint & {
    overlap_prev?: number;
    overlap_next?: number;
    est_tokens?: number;
};
export declare class SourceView {
    private el;
    private text;
    private tps;
    private onPick;
    mode: SourceMode;
    info: string;
    private units;
    private ctxEls;
    private lo;
    private hi;
    constructor(el: HTMLElement, text: string, tps: TPx[], onPick?: (i: number) => void);
    setMode(m: SourceMode): void;
    private render;
    private renderEngine;
    private renderSpec;
    focus(lo: number, hi: number): void;
}
export {};
