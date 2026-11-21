// The composer while a reply runs: the person keeps typing, dropping, pasting and attaching, and Send holds the next message
// (one at a time) until the running reply ends, so no turn is lost or sent twice.

/** What the composer needs to know about the chat to decide. */
export type ComposerGate = {
  busy: boolean;          // a reply is running
  loading: boolean;       // the conversation is still loading (staged files would be cleared by it)
  conversationId: string; // '' until a conversation is open
  uploading: boolean;     // a staged file has no id yet
  queued: boolean;        // a message is already held for after the reply
  failed: boolean;        // the last turn failed and waits for Try again
};

/** Typing, drop, paste and the attach button: open whenever a conversation is open, a running reply included. */
export const canStage = (g: Pick<ComposerGate, 'loading' | 'conversationId'>) => !g.loading && !!g.conversationId;

/** What Send does now: send at once, hold the message until the reply ends, or nothing. */
export const sendAction = (g: ComposerGate, hasContent: boolean): 'send' | 'queue' | 'none' => {
  if (!hasContent || g.uploading || g.queued || !canStage(g)) return 'none';
  return g.busy ? 'queue' : 'send';
};

/** The held message goes out once the reply has ended and nothing else stands in front of it. A failed turn holds it until the
 *  person tries again, so the held message never lands ahead of the one that failed. */
export const shouldFlush = (g: Pick<ComposerGate, 'queued' | 'busy' | 'loading' | 'failed' | 'conversationId'>) =>
  g.queued && !g.busy && !g.loading && !g.failed && !!g.conversationId;

/** A build notice waits behind a held person message, as it waits behind a running turn. */
export const noticeMayRun = (g: Pick<ComposerGate, 'queued' | 'busy' | 'loading'>) => !g.queued && !g.busy && !g.loading;

/** Files on the clipboard (a pasted screenshot or copied image); empty when the paste is only text. */
export const clipboardFiles = (data: { files?: ArrayLike<File> | null; items?: ArrayLike<{ kind: string; getAsFile(): File | null }> | null }): File[] => {
  const files = Array.from(data.files ?? []);
  if (files.length) return files;
  return Array.from(data.items ?? []).filter(i => i.kind === 'file').map(i => i.getAsFile()).filter((f): f is File => !!f);
};
