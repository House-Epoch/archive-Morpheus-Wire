import { RECORD_REGISTRY, type RecordDefinition } from "./registry.js";

export type SqlRepresentation = {
  record: string;
  table: string;
  primary_key: "id";
  revision_column: "revision_id" | null;
  tenant_column: "account_id" | null;
  notes: string;
};

export function sqlRepresentation(def: RecordDefinition): SqlRepresentation {
  const tenant =
    def.scope === "platform" ? null : ("account_id" as const);
  const revisioned = ![
    "User",
    "LedgerEntry",
    "LegalAcceptance",
    "Operation",
  ].includes(def.name);
  return {
    record: def.name,
    table: def.table,
    primary_key: "id",
    revision_column: revisioned ? "revision_id" : null,
    tenant_column: tenant,
    notes:
      "SQL owns records and dependency edges. Object bytes live in private storage.",
  };
}

export const SQL_REPRESENTATIONS = RECORD_REGISTRY.map(sqlRepresentation);
