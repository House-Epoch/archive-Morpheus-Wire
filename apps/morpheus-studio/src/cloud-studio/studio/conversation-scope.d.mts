export function conversationUrl(path: string, project: string, conversationId: string): string;
export function conversationBody<T extends Record<string, unknown>>(project: string, conversationId: string, fields?: T): T & { project: string; conversation_id: string };
export function beginConversationScope(scopeRef: { current: { project: string; conversationId: string; generation: number } | null }, project: string, conversationId: string): number;
export function isCurrentConversationScope(scopeRef: { current: { project: string; conversationId: string; generation: number } | null }, project: string, conversationId: string, generation: number): boolean;
export function isUnsupportedConversationsEndpoint(error: unknown): boolean;
