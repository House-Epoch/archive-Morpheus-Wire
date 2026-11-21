---
name: morpheus_product_showcase
description: Produce product showcases, commercials, and feature reels using variable-length
  beat picks (boards of 1 to 6 time points), prop/state grids, 3D spatial staging,
  and timeline assembly.
permalink: luna-portal/repos/morpheus-media/skills/product-showcase/skill
---

# Product Showcase & Commercial Production (`morpheus_product_showcase`)

Activate this skill when the creator wants to produce a product showcase, commercial spot, brand reveal, hardware/software feature tour, or e-commerce highlight reel (`output: "product_showcase"` or `custom`). Product showcases use the same Story Atom graph and Morpheus Wire media pipeline as narrative films, but organize sequential `time_points` around product features, callouts, hero angles, and lifestyle demonstrations rather than narrative film scenes.

## 1. Authoring & Arranging Product Beats (Variable-Length Picks & Per-Clip Duration)
- In Story Atom, author or refine the showcase beats directly with `story_atom_change` (Lane A) or from a brief/script (Lane B). Each `time_point` represents one visual beat or feature callout (`intro`, `hero_reveal`, `feature_callout`, `exploded_detail`, `lifestyle_use`, `cta`).
- Configure the workspace via `story_atom_workspace` with `output: "product_showcase"` and the target `aspect_ratio` (`"16:9"` for web/keynote, `"9:16"` for vertical social reels, `"1:1"` or `"4:5"` for feed placements).
- Like any board (1 to 6 time points), a `product_showcase` workspace arrangement supports **variable-length picks (`1..6` time points per pick)** and **explicit per-pick `duration_seconds`**:
  - Example arrangement pick: `{ id: "pick_hero", role: "intro", time_points: ["time_point_0001"], duration_seconds: 5, label: "Hero silhouette rim-lit reveal" }`.
  - Short callout shots can run `3` or `5` seconds (`1` time point), while multi-step feature demonstrations can span `2..4` time points at `6..15` seconds.

## 2. Hero Product Modeling, Prop Grids & 3D Spatial Staging
- Model the hero product as a canonical `props` node in Story Atom (`story_atom_change` -> `forms: { props: [{ name, appearance, material, condition, time_points }] }`), and model open/closed, lit/unlit, colorway, or exploded states via `story_atom_states` (`of_node: "prop_<slug>"`).
- Lock the workspace visual look first (`generate_style_reference` -> `link_node_media` with `role: "style_ref"`).
- Generate high-precision product references (`request_wave_approval` with `wave: "references"`):
  - `prop_base` and `prop_grid` establish multi-angle studio turnarounds and macro material callouts on Nano Banana 2.1.
  - `prop_mode` and `condition` capture active functional states so the product's geometry, logos, ports, and textures never drift across shots.
- When exact camera movement, turntable rotation, or tabletop/room staging is needed, load `morpheus_spatial_staging` and use `custom_world` and `custom_scene` to block the product in 3D and attach `grounding_frame` snapshots to each `time_point`.

## 3. Single-Beat & Multi-Beat Boards, Video Clips & Timeline Assembly
- For single-beat hero shots (`1` time point), compose a single-frame board (`compose_board_sheets` with `layout: "single"`) or multi-shot board (`layout: "shots"` for `2..4` time points).
- Review each frame with `review_results` and `submit_review`, verifying product proportions, industrial design details, material finish, and lighting continuity before calling `approve_storyboard`.
- Run the `output` wave (`request_wave_approval` with `wave: "output"`). Each clip job honors the pick's explicit `duration_seconds` from the workspace arrangement.
- For final polish, combine voiceover (`voiceover` route, automatically ducking background audio to 25%) and master music (`set_master_audio`) via `start_assembly` / `read_assembly`, or use `plan_timeline_edit` and `render_timeline_edit` to layer lower-third feature callout titles (`style: "lower_third"` / `"title"`), trim in/out points, and render smooth `crossfade` or `dip_to_black` transitions into the final MP4 deliverable.