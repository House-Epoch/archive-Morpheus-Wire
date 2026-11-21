type Print = (line: string) => void;
export declare function runLive(opts: {
    json: boolean;
    print: Print;
    flags?: Record<string, string | string[] | boolean>;
}): Promise<number>;
export {};
//# sourceMappingURL=live.d.ts.map