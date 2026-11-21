/**
 * One value a request names under the new spelling and the old one (`conversationId` and `sessionId`, or
 * `targetConversationId` and `targetSessionId`). Only one given: that value. Both and equal: that value. Both and
 * different: refused as invalid input, before anything runs.
 */
export declare function pickIdSpelling<T>(newValue: T | null | undefined, oldValue: T | null | undefined, newField: string, oldField: string): T | undefined;
/**
 * The id a conversation command names: `--id`, and `--conversation` (or the old `--session`) as the same id under another
 * spelling. `--id` given with a different value of either is refused as invalid input, before anything runs.
 */
export declare function pickFlagId(id: string | undefined, conversation: string | undefined, session: string | undefined): string | undefined;
/** The id of a conversation named in a request: `conversationId` first, the old `sessionId` as its alias. */
export declare function conversationIdIn(args: Record<string, unknown> | undefined): string | undefined;
/** True when a request used the old spelling of the id and not the new one. */
export declare function usedOldSpelling(args: Record<string, unknown> | undefined, ...oldFields: string[]): boolean;
/**
 * An answer in the engine's word: `sessionId` becomes `conversationId` (and a `sessions` list becomes `conversations`),
 * at the top of the answer and in the entries of such a list. For a caller that used the old spelling (`legacy`) the old
 * fields stay as they were and the new ones are added beside them, so nothing that reads them breaks.
 */
export declare function conversationOut<T>(value: T, legacy?: boolean): T;
//# sourceMappingURL=conversation.d.ts.map