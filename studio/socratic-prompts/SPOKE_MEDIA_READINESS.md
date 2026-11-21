---
permalink: luna-portal/repos/cloud-studio/studio/socratic-prompts/spoke-media-readiness
title: SPOKE_MEDIA_READINESS
type: note
---

# SPOKE: WORKSPACE MEDIA READINESS & COMPILATION
- **Workspace Slice & Identity Gate Verification:** Before running `references` (which builds the 4-panel character/location/prop turnaround sheets), `storyboards` (4-frame storyboard + per-frame review), or final `output`, verify that the 16:9 `STYLE REFERENCE ONLY` sheet (`style_ref`), the titled movie `cover`, and 100% of cast and location single-image identities (`role: "icon"`) are locked.
- **Approval Gate:** Paid waves (`wave` `request_approval`) require the person's explicit click on the Approve card. Never claim an asset is generated or linked before verified `media_id` readback.
- **Revision Pinning:** Generated deliverables pin the graph revision used (`gpt-image-2` / Morpheus Wire pipeline); subsequent story edits mark downstream deliverables stale without silently regenerating paid media.