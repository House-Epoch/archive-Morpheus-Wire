/**
 * The one ticket every lock and lease writes (R6): who holds it ({pid, startMs}), until when it holds without renewal
 * (its lease), and its fence. Room and member locks, path leases and the promote lease all write and read it here.
 * Identity is read in-process: no helper process is started to decide whether a ticket is stale.
 */
/** When this process started, in ms since the epoch: with the pid, the identity a ticket names. */
export declare const PROCESS_START_MS: number;
/** How long a ticket stays valid without being renewed. A holder renews its ticket while it holds. */
export declare const LOCK_LEASE_MS = 30000;
export declare const LEASE_RENEW_MS = 10000;
export interface LockTicket {
    pid: number;
    /** The holder process's own start time: a live pid with another start time is a reused pid */
    startMs?: number;
    /** After this the ticket is abandoned unless renewed */
    leaseUntilMs?: number;
    /** Increases by one every time the lock is taken (over) */
    fence?: number;
    token?: string;
    since?: string;
    /** Path leases: the holder name and the globs it writes */
    holder?: string;
    globs?: string[];
}
export declare function pidAlive(pid: number): boolean;
/** Why a ticket no longer holds its lock, or undefined while it does. */
export declare function staleTicket(t: Partial<LockTicket>, now?: number): string | undefined;
/** Writes a ticket only if no ticket is there. 'busy' = Windows is still letting go of an old file: try again. */
export declare function writeTicketExclusive(file: string, ticket: LockTicket): 'ok' | 'exists' | 'busy';
/**
 * Reads a ticket. undefined = no ticket; 'unreadable' = being written this instant or damaged (an old unreadable
 * ticket, more than 5 s old, reads as an abandoned one: {}).
 */
export declare function readTicket(file: string): Partial<LockTicket> | 'unreadable' | undefined;
/** Renews a ticket this holder (token) still holds. False when it is gone or taken over. */
export declare function renewTicket(file: string, token: string, leaseMs?: number): boolean;
/** True while the ticket at `file` is still this holder's (token). */
export declare function holdsTicket(file: string, token: string): boolean;
/** Removes the ticket if this holder (token) still holds it. */
export declare function releaseTicket(file: string, token: string): void;
//# sourceMappingURL=lock-ticket.d.ts.map