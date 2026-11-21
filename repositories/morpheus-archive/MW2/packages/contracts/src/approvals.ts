import { z } from "zod";

export const ApprovalGate = z.enum(["G1", "G2", "G3", "GE", "GS"]);

export const ApprovalGateDefinition = z
  .object({
    gate: ApprovalGate,
    authorizes: z.string(),
    required_before: z.array(z.string()),
  })
  .strict();

export const APPROVAL_GATES = [
  {
    gate: "G1",
    authorizes:
      "Bible, style, reference/image interpretation, location blockout/hero-image scope, and itemized spend",
    required_before: [
      "representation.generate_reference",
      "location.capture_hero",
    ],
  },
  {
    gate: "G2",
    authorizes:
      "Selected cast/prop references and location result into model/texture/rig work",
    required_before: ["representation.model_from_image", "representation.rig"],
  },
  {
    gate: "G3",
    authorizes:
      "Staged storyboard and either video motion/animatic/generation or static comic-page plan",
    required_before: [
      "output.approve_static_timeline",
      "output.render_animatic",
      "comic.plan_pages",
    ],
  },
  {
    gate: "GE",
    authorizes: "Scoped agent edits with affected uses and incremental spend",
    required_before: ["change.execute"],
  },
  {
    gate: "GS",
    authorizes:
      "Grants, wallet adjustment, diagnostic access, legal agreement, publication, deletion, deployment",
    required_before: [
      "ledger.grant",
      "account.close",
      "mcp.grant",
      "legal.accept",
    ],
  },
] as const;

export const CapabilityEvidenceStatus = z.enum([
  "documented",
  "probe_passed",
  "unsupported",
  "unknown",
  "retired",
]);

export const REQUESTED_CAPABILITIES = [
  {
    capability_id: "model.meshy.image_to_3d",
    requested_model: "meshy-7",
    evidence: "unknown" as const,
    gate: "X01",
    note: "Do not silently substitute a newer Meshy model.",
  },
  {
    capability_id: "video.seedance.synthetic",
    requested_model: "bytedance/seedance-2.0-fast",
    evidence: "probe_passed" as const,
    gate: "X01",
    note: "Owner decision 2026-09-20 locks bytedance/seedance-2.0-fast, replacing Seedance 2.5 Lite. Pinned Replicate version 8a876cb913d631d9a4d47b3f777df7326d5571f37c49ed020fdcf4103240b158; probe in verification/reviews/seedance-2-0-fast-probe.json. xAI grok-imagine-video-1.5 is the live-action/person-visible fallback, not a silent Seedance substitute.",
  },
  {
    capability_id: "video.xai.live_action_person",
    requested_model: "grok-imagine-video-1.5",
    evidence: "documented" as const,
    gate: "X02",
    note: "Owner 2026-09-20: live-action/person-visible fallback from Seedance 2.0 Fast. Model identity documented; combined continuation inputs unproven; sequential dispatch remains gated.",
  },
  {
    capability_id: "audio.suno.generate",
    requested_model: "none",
    evidence: "retired" as const,
    gate: "X05",
    note: "Owner confirmed 2026-09-20: Suno is completely removed because there is no API support. Not planned, not an adapter, not a later route. Users import audio (D-AUDIO, 2026-09-19).",
  },
  {
    capability_id: "image.openai.comic",
    requested_model: "gpt-image-2",
    evidence: "documented" as const,
    gate: "X06",
    note: "Preferred image/comic path; no silent swap.",
  },
] as const;
