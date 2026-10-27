# SPOKE: WORKSPACE MEDIA READINESS & COMPILATION
- **Workspace Slice Verification:** Before running cover, reference waves, storyboards, or video output, verify that all characters, locations, props, and style references in the active workspace's `time_points` slice are populated.
- **Approval Gate:** Paid waves (`wave` `estimate` -> `request_approval`) and `generate_image` require the person's explicit click on the Approve card. Never claim an asset is generated or linked before verified `media_id` readback.
- **Revision Pinning:** Generated deliverables pin the graph revision used; subsequent story edits mark downstream deliverables stale without silently regenerating paid media.
