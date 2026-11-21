export type ContractFamily = "A" | "B" | "C" | "D" | "E" | "F" | "G" | "H";

export type RecordScopeKind = "account" | "project" | "production" | "platform";

export type RecordDefinition = {
  name: string;
  family: ContractFamily;
  scope: RecordScopeKind;
  owner: string;
  table: string;
  producers: string[];
  consumers: string[];
  depends_on: string[];
  invariants: string[];
};

export const RECORD_REGISTRY: readonly RecordDefinition[] = [
  {
    name: "User",
    family: "A",
    scope: "platform",
    owner: "identity",
    table: "users",
    producers: ["identity"],
    consumers: ["permission", "account"],
    depends_on: [],
    invariants: ["auth identity is not a story fact"],
  },
  {
    name: "Account",
    family: "A",
    scope: "account",
    owner: "identity",
    table: "accounts",
    producers: ["identity"],
    consumers: ["library", "ledger", "project"],
    depends_on: ["User"],
    invariants: ["account owns reusable resources, not project canon"],
  },
  {
    name: "LibraryResource",
    family: "A",
    scope: "account",
    owner: "library",
    table: "library_resources",
    producers: ["library"],
    consumers: ["project-canon"],
    depends_on: ["Account"],
    invariants: ["import copies or derives project-local canon with provenance"],
  },
  {
    name: "Project",
    family: "A",
    scope: "project",
    owner: "project-canon",
    table: "projects",
    producers: ["project-canon"],
    consumers: ["production", "media", "bible-ui"],
    depends_on: ["Account"],
    invariants: ["project owns story canon"],
  },
  {
    name: "Production",
    family: "A",
    scope: "production",
    owner: "production",
    table: "productions",
    producers: ["production"],
    consumers: ["spatial", "output"],
    depends_on: ["Project"],
    invariants: ["production points at a Bible snapshot and owns realization"],
  },
  {
    name: "ProjectSettings",
    family: "A",
    scope: "project",
    owner: "project-canon",
    table: "project_settings",
    producers: ["project-canon"],
    consumers: ["media", "production"],
    depends_on: ["Project"],
    invariants: ["target duration is planning intent, not a hidden frame quota"],
  },
  {
    name: "Source",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "sources",
    producers: ["knowledge"],
    consumers: ["harness", "bible-ui"],
    depends_on: ["Project"],
    invariants: ["original bytes or authored text are revisioned and checksummed"],
  },
  {
    name: "Extraction",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "extractions",
    producers: ["knowledge"],
    consumers: ["harness"],
    depends_on: ["Source"],
    invariants: ["anchors resolve to the retained source revision"],
  },
  {
    name: "Entity",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "entities",
    producers: ["knowledge"],
    consumers: ["dialogue", "spatial", "media"],
    depends_on: ["Project"],
    invariants: [
      "one Entity identity with entity_kind; no rival Cast/Wiki IDs",
      "unknown is valid; do not fabricate dates",
    ],
  },
  {
    name: "Claim",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "claims",
    producers: ["knowledge"],
    consumers: ["bible-ui"],
    depends_on: ["Entity"],
    invariants: ["conflicts remain visible until resolved"],
  },
  {
    name: "Relationship",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "relationships",
    producers: ["knowledge"],
    consumers: ["bible-ui"],
    depends_on: ["Entity"],
    invariants: ["narrative relationships may be cyclic"],
  },
  {
    name: "Event",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "events",
    producers: ["knowledge"],
    consumers: ["dialogue", "production"],
    depends_on: ["Entity"],
    invariants: ["strict-before cycles fail validation"],
  },
  {
    name: "Dialogue",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "dialogues",
    producers: ["knowledge"],
    consumers: ["cues", "comic", "video"],
    depends_on: ["Entity", "Event"],
    invariants: [
      "canonical Dialogue waits for speaker and Event identities",
      "null speaker is not silently converted to a cast member",
    ],
  },
  {
    name: "KnowledgeNotebookPage",
    family: "B",
    scope: "project",
    owner: "knowledge",
    table: "knowledge_notebook_pages",
    producers: ["harness"],
    consumers: ["harness", "bible-ui", "mcp"],
    depends_on: ["Source"],
    invariants: [
      "notebook is working knowledge, never canon",
      "each iteration is immutable and pinned to its run",
    ],
  },
  {
    name: "BibleEditProposal",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "bible_edit_proposals",
    producers: ["harness"],
    consumers: ["bible-ui", "project-canon"],
    depends_on: ["Entity"],
    invariants: [
      "a proposal changes nothing until an explicit approval applies it",
      "impact is enumerated with the proposal, never discovered afterwards",
    ],
  },
  {
    name: "BibleApproval",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "bible_approvals",
    producers: ["project-canon"],
    consumers: ["media", "spatial", "bible-ui"],
    depends_on: ["Entity", "Event", "MediaStyle"],
    invariants: [
      "approval pins an exact scope snapshot hash",
      "later canon revisions make the approval stale, never silently current",
    ],
  },
  {
    name: "MediaStyle",
    family: "B",
    scope: "project",
    owner: "project-canon",
    table: "media_styles",
    producers: ["knowledge"],
    consumers: ["media", "image", "video"],
    depends_on: ["Project"],
    invariants: ["style is revisioned; old outputs stay on old revisions"],
  },
  {
    name: "AgeBranch",
    family: "C",
    scope: "project",
    owner: "media",
    table: "age_branches",
    producers: ["media"],
    consumers: ["representation"],
    depends_on: ["Entity"],
    invariants: ["age plate has exactly one image input: the selected root plate"],
  },
  {
    name: "AppearanceState",
    family: "C",
    scope: "project",
    owner: "media",
    table: "appearance_states",
    producers: ["media"],
    consumers: ["representation", "spatial"],
    depends_on: ["AgeBranch"],
    invariants: ["state derives from selected age plate or explicit root"],
  },
  {
    name: "Artifact",
    family: "C",
    scope: "account",
    owner: "media",
    table: "artifacts",
    producers: ["media"],
    consumers: ["library", "production"],
    depends_on: ["Account"],
    invariants: ["content hash is not a permission API"],
  },
  {
    name: "Representation",
    family: "C",
    scope: "project",
    owner: "media",
    table: "representations",
    producers: ["media"],
    consumers: ["spatial", "output"],
    depends_on: ["Artifact"],
    invariants: ["publication is a pointer update after validation"],
  },
  {
    name: "LocationRecipe",
    family: "D",
    scope: "project",
    owner: "spatial",
    table: "location_recipes",
    producers: ["spatial"],
    consumers: ["media", "staging"],
    depends_on: ["Entity"],
    invariants: ["build geometry first; hero image is derived evidence"],
  },
  {
    name: "Scene",
    family: "D",
    scope: "production",
    owner: "spatial",
    table: "scenes",
    producers: ["spatial"],
    consumers: ["staging", "render"],
    depends_on: ["Production", "LocationRecipe"],
    invariants: ["MSR evaluates pinned input; it does not author narrative facts"],
  },
  {
    name: "Occurrence",
    family: "E",
    scope: "production",
    owner: "production",
    table: "occurrences",
    producers: ["production"],
    consumers: ["storyboard", "coverage"],
    depends_on: ["Production", "Event"],
    invariants: ["occurrence is production placement, not canon rewrite"],
  },
  {
    name: "Moment",
    family: "E",
    scope: "production",
    owner: "production",
    table: "moments",
    producers: ["staging"],
    consumers: ["storyboard", "comic"],
    depends_on: ["Scene"],
    invariants: ["failed capture does not pair old pixels with new metadata"],
  },
  {
    name: "StoryboardEntry",
    family: "E",
    scope: "production",
    owner: "production",
    table: "storyboard_entries",
    producers: ["production"],
    consumers: ["comic", "video"],
    depends_on: ["Moment"],
    invariants: ["committed timeline timing determines actual duration"],
  },
  {
    name: "DialogueCue",
    family: "E",
    scope: "production",
    owner: "production",
    table: "dialogue_cues",
    producers: ["production"],
    consumers: ["comic", "video"],
    depends_on: ["Dialogue", "StoryboardEntry"],
    invariants: ["cue timing edits do not rewrite Dialogue text"],
  },
  {
    name: "Animatic",
    family: "F",
    scope: "production",
    owner: "media",
    table: "animatics",
    producers: ["render"],
    consumers: ["video"],
    depends_on: ["StoryboardEntry"],
    invariants: ["video alone requires motion and animatic"],
  },
  {
    name: "ValidatedClip",
    family: "F",
    scope: "production",
    owner: "media",
    table: "video_outputs",
    producers: ["video"],
    consumers: ["video", "editor", "export"],
    depends_on: ["Animatic"],
    invariants: [
      "a clip is published only after full decode, duration and native audio checks against its segment packet",
      "continuation uses machine-validated clips; human clip-accept is not a gate",
    ],
  },
  {
    name: "ComicPage",
    family: "F",
    scope: "production",
    owner: "media",
    table: "comic_pages",
    producers: ["comic"],
    consumers: ["export"],
    depends_on: ["StoryboardEntry", "Dialogue"],
    invariants: ["comics branch from static timeline before animation"],
  },
  {
    name: "Composition",
    family: "F",
    scope: "production",
    owner: "media",
    table: "compositions",
    producers: ["editor"],
    consumers: ["export"],
    depends_on: ["Animatic"],
    invariants: ["composition owns placement, not source media bytes"],
  },
  {
    name: "Operation",
    family: "G",
    scope: "account",
    owner: "operations",
    table: "operations",
    producers: ["operations"],
    consumers: ["worker", "ui", "mcp"],
    depends_on: ["Account"],
    invariants: ["jobs do not own domain truth"],
  },
  {
    name: "LedgerEntry",
    family: "G",
    scope: "account",
    owner: "ledger",
    table: "ledger_entries",
    producers: ["ledger"],
    consumers: ["wallet", "admin"],
    depends_on: ["Account"],
    invariants: ["Stripe events are not credit grants until verified basis"],
  },
  {
    name: "CapabilityProfile",
    family: "G",
    scope: "platform",
    owner: "providers",
    table: "capability_profiles",
    producers: ["providers"],
    consumers: ["operations", "harness"],
    depends_on: [],
    invariants: ["unsupported capabilities stay visible, never fake success"],
  },
  {
    name: "LegalAcceptance",
    family: "H",
    scope: "account",
    owner: "consent",
    table: "legal_acceptances",
    producers: ["consent"],
    consumers: ["identity", "training"],
    depends_on: ["Account"],
    invariants: ["required terms are separate from optional consents"],
  },
] as const;

const byName = new Map(RECORD_REGISTRY.map((r) => [r.name, r]));

export function recordDefinition(name: string): RecordDefinition | undefined {
  return byName.get(name);
}

export function topologicalRecordOrder(): string[] {
  const incoming = new Map<string, number>();
  const outgoing = new Map<string, string[]>();
  for (const rec of RECORD_REGISTRY) {
    incoming.set(rec.name, incoming.get(rec.name) ?? 0);
    outgoing.set(rec.name, [...rec.depends_on]);
    for (const dep of rec.depends_on) {
      if (!byName.has(dep)) {
        throw new Error(`registry ${rec.name} depends on unknown ${dep}`);
      }
      incoming.set(dep, incoming.get(dep) ?? 0);
      incoming.set(rec.name, (incoming.get(rec.name) ?? 0) + 1);
    }
  }
  const ready = [...incoming.entries()]
    .filter(([, n]) => n === 0)
    .map(([name]) => name);
  const ordered: string[] = [];
  while (ready.length) {
    const name = ready.pop();
    if (!name) break;
    ordered.push(name);
    for (const rec of RECORD_REGISTRY) {
      if (!rec.depends_on.includes(name)) continue;
      const next = (incoming.get(rec.name) ?? 0) - 1;
      incoming.set(rec.name, next);
      if (next === 0) ready.push(rec.name);
    }
  }
  if (ordered.length !== RECORD_REGISTRY.length) {
    throw new Error("record registry has a dependency cycle");
  }
  return ordered;
}

export function assertSingleOwner(): string[] {
  const owners = new Map<string, string>();
  const errors: string[] = [];
  for (const rec of RECORD_REGISTRY) {
    const existing = owners.get(rec.name);
    if (existing && existing !== rec.owner) {
      errors.push(`${rec.name} has competing owners`);
    }
    owners.set(rec.name, rec.owner);
  }
  const names = RECORD_REGISTRY.map((r) => r.name);
  const dupes = names.filter((n, i) => names.indexOf(n) !== i);
  for (const d of dupes) errors.push(`duplicate record name ${d}`);
  return errors;
}
