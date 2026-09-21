import { describe, expect, it } from "vitest";
import { DialogueSchema, EntitySchema, EventSchema } from "./knowledge.js";

/**
 * The Station — original short-story fixture required by the handoff.
 * WP01 records identity and contradiction only; later packages fill spatial/output.
 */
const STATION = {
  account_id: "acct_01J00000000000000000000010",
  project_id: "proj_01J00000000000000000000011",
  may: "ent_01J00000000000000000000012",
  orin: "ent_01J00000000000000000000013",
  station: "ent_01J00000000000000000000014",
  lantern: "ent_01J00000000000000000000015",
  arrival: "evt_01J00000000000000000000016",
  orin_enters: "evt_01J00000000000000000000017",
  rev: "rev_01J00000000000000000000018",
};

describe("The Station fixture identities", () => {
  it("keeps May's conflicting ages as claims, not a fabricated birth date", () => {
    const may = EntitySchema.parse({
      id: STATION.may,
      revision_id: STATION.rev,
      schema_version: "1.0",
      project_id: STATION.project_id,
      entity_kind: "cast",
      tag: "may",
      display_name: "May",
      aliases: [],
      summary: "Traveler waiting under the glass roof.",
      descriptive_payload: {
        ages: [
          { years: 19, uncertainty: "established", source: "primary" },
          { years: 22, uncertainty: "disputed", source: "conflicting" },
        ],
      },
      provenance: { uncertainty: "disputed", source_refs: [] },
    });
    expect(may.descriptive_payload).not.toHaveProperty("birth_date");
  });

  it("binds Orin's late entrance to a distinct Event", () => {
    const event = EventSchema.parse({
      id: STATION.orin_enters,
      revision_id: STATION.rev,
      schema_version: "1.0",
      project_id: STATION.project_id,
      kind: "entrance",
      description: "Orin enters the hall partway through a later interval.",
      participant_entity_ids: [STATION.orin, STATION.may],
      provenance: { uncertainty: "established", source_refs: [] },
    });
    expect(event.participant_entity_ids).toContain(STATION.orin);
  });

  it("stores canonical rain-soaked dialogue against a committed Event and speaker", () => {
    const line = DialogueSchema.parse({
      id: "dlg_01J00000000000000000000019",
      revision_id: STATION.rev,
      schema_version: "1.0",
      project_id: STATION.project_id,
      speaker: { kind: "cast", speaker_entity_id: STATION.may },
      event_id: STATION.arrival,
      candidate: false,
      text: "The lantern still knows the way.",
      language: "en",
      provenance: { uncertainty: "established", source_refs: [] },
    });
    expect(line.speaker.kind).toBe("cast");
  });
});
