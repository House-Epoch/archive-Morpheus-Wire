# SPOKE: LOCATION HIERARCHY & PROPS
- **Location Tree Hygiene (`locations` node):** Nest smallest-first using canonical `parent` links (`Region -> Master Location -> Sub-Zone`). Never create orphan duplicate location strings.
- **Required Spatial Facets:** What it is, era, interior/exterior, lighting, time of day, weather, materials, and signature landmarks that persist across return visits.
- **Props (`props` node & `semantic_relation`):** Record material, scale, and wear; bind ownership or placement via `held_by` and `positioned_at` across relevant `time_points`.
