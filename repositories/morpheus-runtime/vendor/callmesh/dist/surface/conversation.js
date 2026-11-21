"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.pickIdSpelling = pickIdSpelling;
exports.pickFlagId = pickFlagId;
exports.conversationIdIn = conversationIdIn;
exports.usedOldSpelling = usedOldSpelling;
exports.conversationOut = conversationOut;
/**
 * The engine's word for a retained one-to-one dialogue is "conversation". The older word "session" is still accepted on
 * every door, silently, and routed to the same operation. These helpers are the one place that knows both spellings.
 *
 * The provider's own session id (the id a provider tool returns for its native session) is a different thing and keeps its
 * name, `providerSessionId`.
 */
const registry_1 = require("../ops/registry");
/**
 * One value a request names under the new spelling and the old one (`conversationId` and `sessionId`, or
 * `targetConversationId` and `targetSessionId`). Only one given: that value. Both and equal: that value. Both and
 * different: refused as invalid input, before anything runs.
 */
function pickIdSpelling(newValue, oldValue, newField, oldField) {
    if (newValue == null)
        return oldValue ?? undefined;
    if (oldValue == null || oldValue === newValue)
        return newValue;
    throw new registry_1.OperationError('invalid_input', `${newField} and ${oldField} were both given with different values; send one.`);
}
/**
 * The id a conversation command names: `--id`, and `--conversation` (or the old `--session`) as the same id under another
 * spelling. `--id` given with a different value of either is refused as invalid input, before anything runs.
 */
function pickFlagId(id, conversation, session) {
    const named = pickIdSpelling(conversation, session, 'conversationId', 'sessionId');
    if (!id || named == null || id === named)
        return id || named;
    throw new registry_1.OperationError('invalid_input', '--id and --conversation were both given with different values; send one.');
}
/** The id of a conversation named in a request: `conversationId` first, the old `sessionId` as its alias. */
function conversationIdIn(args) {
    const v = pickIdSpelling(args?.conversationId, args?.sessionId, 'conversationId', 'sessionId');
    return typeof v === 'string' && v !== '' ? v : undefined;
}
/** True when a request used the old spelling of the id and not the new one. */
function usedOldSpelling(args, ...oldFields) {
    const fields = oldFields.length ? oldFields : ['sessionId'];
    return fields.some((f) => args?.[f] !== undefined) && args?.conversationId === undefined && args?.targetConversationId === undefined;
}
/**
 * An answer in the engine's word: `sessionId` becomes `conversationId` (and a `sessions` list becomes `conversations`),
 * at the top of the answer and in the entries of such a list. For a caller that used the old spelling (`legacy`) the old
 * fields stay as they were and the new ones are added beside them, so nothing that reads them breaks.
 */
function conversationOut(value, legacy = false) {
    if (Array.isArray(value))
        return value.map((e) => conversationOut(e, legacy));
    if (!value || typeof value !== 'object')
        return value;
    const o = { ...value };
    if ('sessionId' in o) {
        if (o.conversationId === undefined)
            o.conversationId = o.sessionId;
        if (!legacy)
            delete o.sessionId;
    }
    if (Array.isArray(o.sessions)) {
        const list = o.sessions.map((e) => conversationOut(e, legacy));
        o.conversations = list;
        if (legacy)
            o.sessions = list;
        else
            delete o.sessions;
    }
    return o;
}
//# sourceMappingURL=conversation.js.map