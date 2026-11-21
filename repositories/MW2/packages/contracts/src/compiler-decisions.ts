/**
 * Compiler-frozen values for WP01. Product-level commercial/legal gates stay open.
 * These are Specified engineering freezes, not user-approved commercial terms.
 */
export const CONTRACT_SCHEMA_VERSION = "1.0" as const;

export const COMPILER_DECISIONS = {
  id_encoding: {
    scheme: "uuid_with_legacy_prefix_ulid",
    note: "Prefixes are human labels only. Authorization and joins use the full opaque id string.",
  },
  timebase: {
    ticks_per_second: 24_000,
    playback_range: "half_open",
    seconds_rounding: "nearest_even",
    frame_rate_encoding: "rational",
  },
  spatial: {
    units: "meters",
    handedness: "right",
    up: "+Y",
    character_forward: "+Z",
    camera_forward: "-Z",
    position_tolerance_m: 0.001,
    rotation_tolerance_rad: 0.001,
    scale_tolerance: 1e-6,
    quaternion: "normalized",
    angles: "radians",
  },
  credits: {
    subunit: "millicredit",
    millicredits_per_credit: 1000,
  },
  upload_limits: {
    text_markdown_bytes: 8_000_000,
    still_image_bytes: 25_000_000,
    pdf_bytes: 40_000_000,
    pdf_pages: 200,
    still_image_types: ["image/jpeg", "image/png", "image/webp"],
    text_types: ["text/plain", "text/markdown"],
    pdf_types: ["application/pdf"],
  },
  limits_proposal: {
    projects_per_account: 50,
    productions_per_project: 100,
    note: "Soft product limits pending gate X14; not launch pricing.",
  },
  rig_profiles: {
    default_cast: "humanoid_v1",
    props_default: "unrigged",
    unsupported: ["arbitrary_creature", "cloth_sim", "hair_sim"],
  },
  third_workspace_label: {
    display: "Video",
    output_modes: ["video", "comic"],
    pending_rename: "Output",
  },
} as const;

export const TICKS_PER_SECOND = COMPILER_DECISIONS.timebase.ticks_per_second;
export const MILLICREDITS_PER_CREDIT =
  COMPILER_DECISIONS.credits.millicredits_per_credit;
