export type MessageInterface = 'cli' | 'mcp' | 'http' | 'webhook' | 'library' | 'engine' | 'engine_turn';
export declare function withMessageInterface<T>(source: MessageInterface, run: () => Promise<T>): Promise<T>;
export declare function currentMessageInterface(): MessageInterface;
//# sourceMappingURL=message-source.d.ts.map