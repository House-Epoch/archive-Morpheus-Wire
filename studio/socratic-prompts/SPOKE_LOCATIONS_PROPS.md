---
permalink: luna-portal/repos/cloud-studio/studio/socratic-prompts/spoke-locations-props
title: SPOKE_LOCATIONS_PROPS
type: note
---

# SPOKE: LOCATION HIERARCHY & PROPS
- **Location Tree Hygiene (`locations` node):** Nest smallest-first using canonical `parent` links (`Region -> Master Location -> Sub-Zone`). Never create orphan duplicate location strings.
- **Required Spatial Facets:** What it is, era, interior/exterior, lighting, time of day, weather, materials, and signature landmarks that persist across return visits.
- **Single-Image Location & Prop Previews (`explore`):** Generate **1 single standalone preview image** titled with the location or plot-critical prop's name and **Yes / No** buttons (`fill_fields` `action: "explore"`, `node: "<Location>"`), applying the locked core aesthetic prompt. First & fresh previews use Z-Image; edits with `explore_id` use Nano Banana 2.1. When the person clicks **Yes**, lock the identity image via `media` (`action: "link"`, `role: "icon"`) and save spatial details via `fill_fields` `action: "write"`.
- **Props (`props` node & `semantic_relation`):** Record material, scale, and wear; bind ownership or placement via `held_by` and `positioned_at` across relevant `time_points`.