import { z } from "zod";

/** Crockford Base32 alphabet used by ULID. */
const CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

export const RECORD_PREFIXES = {
  User: "usr",
  Account: "acct",
  LibraryResource: "lib",
  Project: "proj",
  Production: "prod",
  Source: "src",
  Extraction: "ext",
  Entity: "ent",
  Claim: "clm",
  Relationship: "rel",
  Event: "evt",
  Dialogue: "dlg",
  MediaStyle: "sty",
  Artifact: "art",
  Representation: "rep",
  AgeBranch: "age",
  AppearanceState: "ast",
  LocationRecipe: "lrec",
  Operation: "op",
  OperationPlan: "plan",
  Attempt: "atm",
  Job: "job",
  ScopeSnapshot: "snap",
  ValidationReport: "val",
  ChangeSet: "chg",
  Approval: "appr",
  LedgerEntry: "led",
  Reservation: "rsv",
  CapabilityProfile: "cap",
} as const;

export type RecordPrefixName = keyof typeof RECORD_PREFIXES;

// Additive migration: preserve all existing prefix_ulid identities while allowing
// native PostgreSQL UUIDs for new persisted MW2 records. Neither carries authority.
// One JSON string type avoids ambiguous same-type union branches in provider schemas.
export const OpaqueId = z.string().min(8).max(80).regex(/^(?:[a-z][a-z0-9]*_[0-9A-HJKMNP-TV-Z]{26}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$/, { message: "id must be a UUID or prefix_ulid; IDs are not authority" });

export type OpaqueId = string;

function encodeTime(now: number): string {
  let t = now;
  let out = "";
  for (let i = 0; i < 10; i += 1) {
    out = CROCKFORD[t % 32] + out;
    t = Math.floor(t / 32);
  }
  return out;
}

function encodeRandom(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  let out = "";
  // 16 bytes -> 26 crockford chars for ULID randomness portion (80 bits ~ 16 chars)
  // Standard ULID: 10 time + 16 random = 26
  let acc = 0;
  let bits = 0;
  for (const b of bytes) {
    acc = (acc << 8) | b;
    bits += 8;
    while (bits >= 5 && out.length < 16) {
      bits -= 5;
      out += CROCKFORD[(acc >> bits) & 31];
    }
  }
  while (out.length < 16) {
    out += CROCKFORD[0];
  }
  return out.slice(0, 16);
}

export function mintId(prefix: string): OpaqueId {
  if (!/^[a-z][a-z0-9]*$/.test(prefix)) {
    throw new Error("invalid id prefix label");
  }
  const ulid = encodeTime(Date.now()) + encodeRandom();
  return OpaqueId.parse(`${prefix}_${ulid}`);
}

export function mintRecordId(recordType: RecordPrefixName): OpaqueId {
  return mintId(RECORD_PREFIXES[recordType]);
}

/**
 * Never parse meaning from the prefix. This helper exists only for fixtures
 * and debug display. Authorization must not call it.
 */
export function displayPrefix(id: string): string | undefined {
  const i = id.indexOf("_");
  return i <= 0 ? undefined : id.slice(0, i);
}
