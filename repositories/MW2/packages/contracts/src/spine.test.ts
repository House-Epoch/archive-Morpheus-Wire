import { describe, expect, it } from "vitest";
import {
  AgePlateRequestSchema,
  CommandEnvelopeSchema,
  CONTRACT_SCHEMA_VERSION,
  DialogueSchema,
  DependencyEdgeSchema,
  RECORD_REGISTRY,
  REQUESTED_CAPABILITIES,
  TICKS_PER_SECOND,
  TypedErrorSchema,
  ValidationReportSchema,
  assertCanonicalDialogue,
  assertSingleOwner,
  canTransition,
  decideIdempotency,
  findDerivationCycle,
  mintRecordId,
  operationDefinition,
  reportIsPublishable,
  requestFingerprint,
  topologicalRecordOrder,
} from "./index.js";

const ids = {
  acct: "acct_01J00000000000000000000000",
  proj: "proj_01J00000000000000000000001",
  ent: "ent_01J00000000000000000000002",
  evt: "evt_01J00000000000000000000003",
  dlg: "dlg_01J00000000000000000000004",
  rev: "rev_01J00000000000000000000005",
  root: "art_01J00000000000000000000006",
  age: "age_01J00000000000000000000007",
  extra: "art_01J00000000000000000000008",
};

describe("compiler freezes", () => {
  it("uses a 24000 tick timebase", () => {
    expect(TICKS_PER_SECOND).toBe(24_000);
    expect(24_000 % 24).toBe(0);
    expect(24_000 % 25).toBe(0);
    expect(24_000 % 30).toBe(0);
    expect(24_000 % 60).toBe(0);
  });

  it("mints opaque prefix_ulid identifiers", () => {
    const id = mintRecordId("Project");
    expect(id.startsWith("proj_")).toBe(true);
    expect(id.length).toBeGreaterThan(20);
  });
});

describe("registry authority", () => {
  it("has a single owner per record and no duplicate names", () => {
    expect(assertSingleOwner()).toEqual([]);
  });

  it("topologically orders records without cycles", () => {
    const order = topologicalRecordOrder();
    expect(order[0]).toBeDefined();
    const index = new Map(order.map((name, i) => [name, i]));
    for (const rec of RECORD_REGISTRY) {
      for (const dep of rec.depends_on) {
        expect(index.get(dep)!).toBeLessThan(index.get(rec.name)!);
      }
    }
  });

  it("does not allow dialogue publication before Entity and Event", () => {
    const op = operationDefinition("dialogue.publish");
    expect(op?.requires).toEqual(expect.arrayContaining(["Entity", "Event"]));
  });
});

describe("command envelope", () => {
  it("accepts a valid derive_age_plate command", () => {
    const parsed = CommandEnvelopeSchema.parse({
      schema_version: CONTRACT_SCHEMA_VERSION,
      operation_type: "representation.derive_age_plate",
      scope: {
        kind: "project",
        account_id: ids.acct,
        project_id: ids.proj,
      },
      idempotency_key: "client_request_example",
      expected_revisions: [
        {
          record_type: "AgeBranch",
          id: ids.age,
          revision_id: ids.rev,
        },
      ],
      input: {
        root_plate_revision_id: ids.root,
        age_branch_id: ids.age,
      },
    });
    expect(parsed.operation_type).toBe("representation.derive_age_plate");
  });

  it("rejects client-supplied actor fields inside input", () => {
    const result = CommandEnvelopeSchema.safeParse({
      schema_version: CONTRACT_SCHEMA_VERSION,
      operation_type: "project.create",
      scope: { kind: "account", account_id: ids.acct },
      idempotency_key: "client_request_example",
      input: { actor: "usr_spoof" },
    });
    expect(result.success).toBe(false);
  });
});

describe("dialogue publication", () => {
  it("keeps unresolved candidates from becoming canonical", () => {
    const candidate = DialogueSchema.parse({
      id: ids.dlg,
      revision_id: ids.rev,
      schema_version: "1.0",
      project_id: ids.proj,
      speaker: { kind: "unknown" },
      candidate: true,
      text: "Hold the lantern.",
      language: "en",
      provenance: { uncertainty: "inferred", source_refs: [] },
    });
    expect(assertCanonicalDialogue(candidate)).toEqual([]);
  });

  it("refuses canonical dialogue without speaker and event", () => {
    const invalid = DialogueSchema.parse({
      id: ids.dlg,
      revision_id: ids.rev,
      schema_version: "1.0",
      project_id: ids.proj,
      speaker: { kind: "unknown" },
      candidate: false,
      text: "Hold the lantern.",
      language: "en",
      provenance: { uncertainty: "unknown", source_refs: [] },
    });
    expect(assertCanonicalDialogue(invalid).length).toBeGreaterThan(0);
  });

  it("accepts narrator-bound canonical dialogue", () => {
    const valid = DialogueSchema.parse({
      id: ids.dlg,
      revision_id: ids.rev,
      schema_version: "1.0",
      project_id: ids.proj,
      speaker: { kind: "narrator" },
      event_id: ids.evt,
      candidate: false,
      text: "Rain on the glass roof.",
      language: "en",
      provenance: { uncertainty: "established", source_refs: [] },
    });
    expect(assertCanonicalDialogue(valid)).toEqual([]);
  });
});

describe("age plates", () => {
  it("rejects a second image input", () => {
    const result = AgePlateRequestSchema.safeParse({
      root_plate_revision_id: ids.root,
      age_branch_id: ids.age,
      extra_image_revision_ids: [ids.extra],
    });
    expect(result.success).toBe(false);
  });
});

describe("dependencies and publication", () => {
  it("detects derivation cycles", () => {
    const a = {
      record_type: "Representation",
      id: ids.root,
      revision_id: ids.rev,
    };
    const b = {
      record_type: "Representation",
      id: ids.extra,
      revision_id: ids.rev,
    };
    const edges = DependencyEdgeSchema.array().parse([
      {
        kind: "derived_from",
        from: a,
        to: b,
        scope: { kind: "project", account_id: ids.acct, project_id: ids.proj },
      },
      {
        kind: "derived_from",
        from: b,
        to: a,
        scope: { kind: "project", account_id: ids.acct, project_id: ids.proj },
      },
    ]);
    expect(findDerivationCycle(edges)).toBeDefined();
  });

  it("does not treat not_tested mandatory checks as valid", () => {
    const report = ValidationReportSchema.parse({
      id: "val_01J00000000000000000000009",
      checks: [
        {
          check_id: "identity.isolation",
          method: "rubric",
          method_version: "1",
          outcome: "not_tested",
          evidence: "skipped",
          mandatory: true,
        },
      ],
    });
    expect(reportIsPublishable(report)).toBe(false);
  });
});

describe("lifecycle and money", () => {
  it("forbids succeeded from silently becoming a new run", () => {
    expect(canTransition("succeeded", "running")).toBe(false);
    expect(canTransition("running", "collecting")).toBe(true);
  });

  it("treats same idempotency key with a different payload as conflict", () => {
    const a = CommandEnvelopeSchema.parse({
      schema_version: CONTRACT_SCHEMA_VERSION,
      operation_type: "ledger.reserve",
      scope: { kind: "account", account_id: ids.acct },
      idempotency_key: "client_request_example",
      input: { millicredits: 1000 },
    });
    const b = CommandEnvelopeSchema.parse({
      schema_version: CONTRACT_SCHEMA_VERSION,
      operation_type: "ledger.reserve",
      scope: { kind: "account", account_id: ids.acct },
      idempotency_key: "client_request_example",
      input: { millicredits: 2000 },
    });
    const decision = decideIdempotency({
      existingKey: a.idempotency_key,
      existingFingerprint: requestFingerprint(a),
      key: b.idempotency_key,
      fingerprint: requestFingerprint(b),
    });
    expect(decision.kind).toBe("conflict");
  });
});

describe("typed errors", () => {
  it("rejects secret leakage", () => {
    const result = TypedErrorSchema.safeParse({
      code: "provider.auth",
      message: "Authorization Bearer abc failed",
      retryable: false,
      safe_user_message: "Generation is unavailable.",
    });
    expect(result.success).toBe(false);
  });
});

describe("requested capabilities", () => {
  it("pins the owner-chosen Seedance 2.0 Fast as the synthetic target", () => {
    const seedance = REQUESTED_CAPABILITIES.find(
      (c) => c.capability_id === "video.seedance.synthetic",
    );
    expect(seedance?.requested_model).toBe("bytedance/seedance-2.0-fast");
    expect(seedance?.evidence).toBe("probe_passed");
    expect(seedance?.note).toContain("8a876cb913d631d9a4d47b3f777df7326d5571f37c49ed020fdcf4103240b158");
    expect(seedance?.note).toContain("grok-imagine-video-1.5");
    const xai = REQUESTED_CAPABILITIES.find(
      (c) => c.capability_id === "video.xai.live_action_person",
    );
    expect(xai?.requested_model).toBe("grok-imagine-video-1.5");
    expect(xai?.note).toContain("fallback");
    const suno = REQUESTED_CAPABILITIES.find(
      (c) => c.capability_id === "audio.suno.generate",
    );
    expect(suno?.requested_model).toBe("none");
    expect(suno?.evidence).toBe("retired");
    expect(suno?.note).toContain("no API support");
  });
});
