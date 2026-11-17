import { LockTicket } from './lock-ticket';
/**
 * Before a stale lease is taken over, nothing of its holder may still be running: a holder that died can leave
 * children that keep writing. `stopHolderTree` ends the holder's whole tree and confirms every process of it is gone.
 */
/** Where leases live: <state dir>/rooms/leases (the folder the room manager keeps rooms in, unless it was given one). */
export declare function defaultLeaseDir(): string;
/** The process (if alive) and every process below it, from the system's process table. Children whose parent is
 *  already gone are still found: the table keeps their parent's number. */
export declare function processTree(root: number): Promise<number[]>;
/**
 * Ends what is left of a stale ticket's holder and confirms it is gone. A live pid is killed only when it is still
 * the holder ({pid, startMs} match); a pid now owned by another process is left alone (the fence then keeps the old
 * holder from writing). Throws when the tree did not stop: the caller must not take the lease over.
 */
export declare function stopHolderTree(t: Partial<LockTicket>, confirmMs?: number): Promise<void>;
//# sourceMappingURL=holder-tree.d.ts.map