---
type: guide
status: active
tags: [spatiallang, worlds, places, story, agents]
relatedTo: [AGENTS.md, docs/AGENT_SCENES.md, src/core/guide.ts]
---

# From a story slice to a world (agent guide)

One world per story. Each slice of the story adds the places it needs and reuses the places earlier
slices built; then you make the slice's scenes (`spatial_guide topic=scenes`). Design each place as a
complete, rational, working architectural space: include the functional rooms (such as a bar's kitchen
and back room/hallway, or an apartment's laundry/utility closet separate from the kitchen), connecting
doors, and storage fixtures (closets, cabinets, shelves) where items live and get put away when not in use.


## The loop

1. **Read the slice and list four things:** the places it happens in, the props the action touches
   or people move around (a go board, a bed, a door), the cast and where each one starts, and the
   beats in order.
2. **Pick the world:** `spatial_world action=list`. If the story already has a world, `use` it;
   otherwise `create` one named after the story. CLI: `spx world list | create <name> | use <id>`.
3. **Check each place:** `spatial_scope scope=/world/<area>/<place>` (CLI `spx scope <path>`).
   If it already has walls and props, reuse it and add only what is missing. Opening a path that
   does not exist creates it empty.
4. **Build a new place** with `spatial_apply` (CLI `spx apply <path> -f place.jsx`): walls and
   floor as `<Frame>`, doors and windows as `<Portal>`, props as `<Sticker>`.
5. **Fix until clean:** every write returns the place's lint. Fix every error (`PHYSICAL_OVERLAP`,
   `OUT_OF_BOUNDS`, `HALO_INTRUSION`, `UNREACHABLE_FRAME`) with another `spatial_apply`, then
   `spatial_close`.
6. **Look at it:** `spatial_camera_shots scope=<path> targets=[<prop ids>]` (CLI
   `spx shots <path> -t <id>`). Needs the studio running (`npm run dev`).
7. **Save a checkpoint:** `spatial_snapshot label="<slice> places"`.
8. **Make the scenes:** `spatial_guide topic=scenes`. Scene files go in
   `scenes/<story>/<slice>.scene.jsx`.

## A place

```jsx
<Scope id="/world/luxian/pavilion/mei" title="Mei's room" w={16} d={14} unit="1m" baseBiome="URBAN_CORE">
  <Frame id="suite_shell" x={0.3} y={0.3} w={15.4} d={13.4} fill="hardwood_oak" stroke="wall_drywall" heightZ={3.4}>
    <Portal id="suite_entry" edge="S" offset={7.7} width={2} type="DOOR_SLIDING" />
    <Portal id="canal_window" edge="N" offset={7.7} width={10} type="WINDOW_LATTICE" />
  </Frame>
  <Sticker id="featured_bed" type="FURN_BED_QUEEN" x={8} y={5} facing="S" label="Carved timber bed" />
  <Sticker id="tea_table" type="FURN_COFFEE_TABLE" x={6} y={12.4} facing="S" label="Low tea table" />
  <Sticker id="go_board" type="CUSTOM" x={6} y={12.4} facing="S" label="Go board" stackedOn="tea_table"
           meta={{ shape3d: "cube", scale3d: [0.45, 0.45, 0.08] }} />
</Scope>
```

- Coordinates are metres from the place's top-left corner: x to the right, y down (south). `w` and
  `d` are the place's width and depth.
- `fill` is the floor material, `stroke` the wall material (`stroke="none"` for no walls). A
  Portal sits on an edge (`N`, `S`, `E`, `W`) at `offset` metres along it.
- Real sizes: doors 0.9 to 1.1 m wide, beds about 2 m long, ceilings about 3 m.

## Props the scenes will use

- Give every prop a scene will name a short, stable id (`go_board`, `hidden_box`). Scenes reference
  it as `#go_board`, so keep the id when you change the place later.
- Doors and windows get tags too: a `<Portal>` takes the same optional `label`, `descriptor` and `calloutId`.
- Give it a `label` and optional `descriptor` (prompt metadata for generative video/image synthesis)
  and optional explicit `calloutId="A001"`: every visible surface gets an `A001`–`Z999` callout pill
  in 2K renders and appears in the `≤9.9pt` top-right legend (`legend.txt` / `tags.json`).
- For natural scatter and surface physics over an area, set `brush` on `<BrushRegion>` or `<Zone>`
  (`foliage_dense`, `foliage_scrub`, `canopy_trees`, `tall_grass`, `rock_talus`, `wet_asphalt`,
  `mud_track`, `water_pond`, `snow_drift`) with optional `density` and `seed`. The entire painted
  region receives one unified `A001`–`Z999` callout tag.
- The image model paints from these shapes, so every object should look like what it is. Use a
  built-in type whenever one is close (`spatial_guide topic=stickers` lists them with sizes): any
  table is a table type, sized with `w`, `d` and `h`, with your own `label`.
- When no type is close, use `type="CUSTOM"` with `w`, `d`, `h`, a `label`, and a form in `meta`:
  `meta={{ form: "planter" }}`. Forms: `table`, `counter`, `shelf`, `cabinet`, `planter`, `bench`,
  `stool`, `chair`, `banquette`, `shower`, `armchair`, `hanging_lamp`, `standing_lamp`, `lantern`, `crate`, `barrel`, `post`,
  `panel`, `railing`, `stall`, `awning`, `machine`, `plant`, `bush`, `palm`, `rock`, `instrument`,
  `vessel`, `flat`, `stairs`, `screen`, `cushion`, `laptop`, `case`, `fountain`, `streetlight`,
  `vehicle`. Pick the nearest by shape: a bar counter is `counter`, a seat built along a wall or a corner booth is `banquette`, a noticeboard or chalkboard is
  `panel`, a jukebox or a stove is `machine`. An object with no form draws as a plain block.
- Say what it is made of with `material` in `meta`, on any object: `meta={{ form: "counter",
  material: "dark_wood" }}`. Materials: `wood`, `dark_wood`, `light_wood`, `metal`, `iron`, `brass`,
  `copper`, `stone`, `concrete`, `brick`, `fabric`, `leather`, `glass`, `ceramic`, `paper`, `plastic`,
  `plant`, `white`, `black`, `red`, `green`, `blue`.
- An open-air place has no room to lean on, so build what surrounds it: the ground, the edges and
  barriers, the shop fronts or buildings along it as frames, the water or street beyond it, and what
  stands in the open. Fill the whole place, not one corner: a place with a handful of objects in it
  is not finished.
- A prop resting on another (a board on a table, a cup on a desk) gets `stackedOn="<table id>"`;
  without it the two lint as a `PHYSICAL_OVERLAP`.
- Anything that hangs or is mounted (a ceiling lamp, a wall clock) takes `z`, its height in metres
  above the floor; without it, it sits on the floor.
- Do not build people into places. The cast lives in scenes.

## Nested scale tiers & moving vehicle interiors

Scopes nest across 5 explicit scale tiers (`scale="macro" | "meso" | "micro-structure" | "micro-interior" | "vehicle-interior"`):
- A room inside a building is its own place nested under it (`/world/<town>/<building>/<room>`). In
  the parent, mark the Frame the room occupies with `scopeLink="/world/.../<room>"`. The room takes
  that slot's position and size; `spatial_fit` repairs a size mismatch. For a multi-floor building,
  start with `spatial_scaffold` and furnish each floor (`spatial_guide topic=loop`).
- For the cabin of a car, train, aircraft, or ship that moves during a scene, set
  `scale="vehicle-interior"` and `bindVehicle="<vehicleStickerId>"` on the child `<Scope>` (or parent
  slot `<Frame>`): the interior scope rides the vehicle's live 3D position and rotation automatically.

## Rules

- Never move or rebuild places that other slices use. A change that only one scene needs (a door
  open, a lamp lit, a prop moved) goes in that scene as `<Set>` or `<Move>`, so the world stays the
  same for every other scene.
- Do not stage sexual or intimate content involving anyone under 18. Skip that part of the slice
  and say so.
- If the engine gets something wrong that the JSX states correctly (a prop in the wrong place, a
  wall missing in renders), report it with the place path and prop id instead of working around it.
