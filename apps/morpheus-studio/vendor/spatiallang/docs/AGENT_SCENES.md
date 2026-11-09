---
type: guide
status: active
tags: [spatiallang, scenes, cameras, agents]
relatedTo: [docs/USAGE.md, src/core/guide.ts, src/web/scenes/schema.ts]
---

# Making scenes in SpatialLang (agent guide)

Read this once, then write one `.scene.jsx` file per sequence. The engine places the camera for you:
name the shot type and who it is on, never camera coordinates.

## The loop

```bash
npm run dev                                   # studio on :3000, needed for every render
npx tsx src/cli.ts -w <world> scope <place>   # the place's layout, prop ids and coordinates
npx tsx src/cli.ts -w <world> scene apply -f scenes/<story>/<file>.scene.jsx
npx tsx src/cli.ts -w <world> preview <sceneId>   # ~20 s check; fix until [SPX OK]
npx tsx src/cli.ts -w <world> video <sceneId>     # final 2560x1440 MP4 (+ --iso per angle)
npx tsx src/cli.ts -w <world> storyboard <sceneId...>
```

In Git Bash set `MSYS_NO_PATHCONV=1` (otherwise `/world/...` becomes a Windows path). The studio is
found at `http://localhost:3000`; set `SPATIAL_URL` only if it runs elsewhere. Building the place a
scene happens in comes first: `spatial_guide topic=worlds`. MCP agents use the same steps: `spatial_scene`,
`spatial_preview`, `spatial_scene_video`, `spatial_storyboard`.

`preview` renders a small 4 fps pass, reports errors (bad refs, missing subjects) and checks every cut:
the shot's subject must be on screen in at least 60 % of the cut's frames. Read the warnings, fix the
JSX, run it again. Only then render the video. `video` checks the finished cut again and also checks
for jumps (one frame changing far more than the frames around it, outside a cut); it must end in
`[SPX OK]` too. Look at the `contact_sheet.png` as well.

## A scene

```jsx
<Scene id="og_05b_go_framed" title="Go, framed shots" at="/world/luxian/pavilion/mei" duration={22}>
  <Cast>
    <Actor id="mei" name="Mei" at={[5.45, 12.4]} facing="E" pose="SIT_CROSS_LEGGED" />
    <Actor id="min_ju" name="Min Ju" at={[6.55, 12.4]} facing="W" pose="SIT_CROSS_LEGGED" />
  </Cast>
  <Beat t={0} label="The board, late in the game">
    <Shot type="ecu" on="#go_board" side={200} push={0.2} />
    <Gaze actor="mei" at="#go_board" />
  </Beat>
  <Beat t={7} label="She studies the threat">
    <Shot type="ots" over="min_ju" on="mei" />
  </Beat>
  <Beat t={15} label="Her stone goes down">
    <Shot type="cu" on="mei" side={35} push={0.15} />
    <Pose actor="mei" base="PLACE_STONE_FLOOR" />
  </Beat>
</Scene>
```

The full proof scene is `scenes/orchids-gambit/go_framed.scene.jsx`; a long multi-scene example is
`scenes/orchids-gambit/sequence.scene.jsx`.

## Grammar

- Coordinates are the place's metres: `[x, y]`, y runs north to south. `facing` is N, S, E or W.
- Things are referenced as `#id` (a prop in the scene's place) or `/world/.../scope#id`.
- People are cast ids (`mei`); a body part is `mei:face`, `head`, `chest`, `hips`, `hands`, `lhand`
  or `rhand`.
- A prop's top surface is `#go_board:top` (the default whenever a shot is on a prop).

| Element | Attributes | Notes |
| --- | --- | --- |
| `<Actor>` | `id name at facing pose z ref calloutId descriptor` | `at` = `[x,y]` or `[x,y,z]`, a place ref, or `"@after"` (where the actor ended in the `after` scene) |
| `<Beat>` | `t label` | Everything inside starts at `t` seconds; the label names the cut in reports |
| `<Walk>` | `actor to via end speed z arc bank damping` | `end` = arrival time; omit to walk at normal pace |
| `<Fly>` | `actor ref to via end speed z arc bank damping` | 3D start-to-end flight for actors or vehicles with parabolic `arc`, turn `bank`, and `damping` |
| `<Pose>` | `actor base on dur` | `on="#chair"` snaps to the seat; seated poses sit on what is below them |
| `<Gaze>` | `actor at until` | `at` = a person or `#prop` (tracks head IK even over GLB clips) |
| `<Move>` | `ref to dur z arc bank damping` | Moves a prop or vehicle in 2D/3D for the scene only; the world copy stays put |
| `<Set>` | `ref field value from until` | Scene-only overrides: `state`, `on`, `at`, `variant`, `timeOfDay` |
| `<Shot>` | see below | One per beat; holds until the next beat's shot |

## Shots (the engine solves the camera)

`<Shot type="<type>" on="<who or #what>" ... />`

| type | Use it for | Extra |
| --- | --- | --- |
| `ecu` | a detail: eyes, a stone, a hand | |
| `cu` | a face | |
| `mcu` | head and shoulders | |
| `medium` | waist up | |
| `full` | the whole person | |
| `wide` / `establishing` | the room / the whole place | |
| `ots` | over a shoulder | `over="<near person>"`, `on` = the far one |
| `profile` | a side view | |
| `two` | two people in frame | `with="<second person>"` |
| `top` | straight down | |

Optional tweaks, all relative to the solved shot:

- `side={deg}` swings round the subject (0 = in front, 90 = their right side, 180 = behind).
  Each type already has a small default side so faces read in three-quarter view.
- `push={0.2}` dollies in 20 % across the beat; `orbit={25}` circles 25 degrees across the beat.
- `dist`, `height`, `lens` (mm) override the type's distance, height and lens.
- At the start of each cut the camera picks the first angle near the one asked for that is clear
  of other people and sees its subjects past the furniture, and holds that angle for the cut. It
  keeps tracking the subject as it moves. Walls come away when they are in the way; furniture never does,
  so the set holds from cut to cut. If furniture hides a subject, preview warns: try another `side` or type.

Other shot forms still work: `rig="<rig id>"` with `aim="mei:head"` (a camera rig made with
`spx rig`), `camera="<saved pin>"`, and `follow="mei" view="Chase"`.

## Poses

Anything in `public/animations/index.json`, for example: `IDLE_STAND`, `TALK`, `WAVE`, `BOW`,
`WALK`, `RUN`, `SIT_DOWN`, `SIT_CROSS_LEGGED`, `SIT_TALK`, `SIT_WORK`, `WRITE_BRUSH`, `POUR_TEA`,
`PICK_UP`, `PLACE_ON_COUNTER`, `PLACE_STONE_FLOOR`, `HAND_ON_BOARD`, `ASTONISHED_LOOK_DOWN`,
`LOOK_UP`, `LIE_DOWN`, `SLEEVE_DANCE_1..3`. People render as pill stand-ins: the pose sets their
height (standing, seated, lying), the cap's brim shows which way they face.

## Snapshots or video

`spatial_scene_snapshots` renders one tagged 1024x576 frame per beat and builds the storyboard, with no video. Use it
unless a moving driving video is needed; `spatial_scene_video` is many times heavier.

## Output rules (always on)

Every image and video carries a tag (`A001`) on each item the camera sees, and a `_clean` copy without
them sits beside it. No legend is drawn on any picture: what each tag
is comes in `legend.txt`, `tags.json` and each panel's prompt. Default size is 2560x1440. Renders land in
`.spatial/shots/`. Do not turn the tags off.

## Common fixes

| Preview says | Do |
| --- | --- |
| `SHOT_NO_SUBJECT` | the `on`/`over`/`with` id is not in the cast or the place; check `spx scope` |
| subject on screen 0 % | try another `side`, a wider type, or move the actor clear of furniture |
| actor floats or sinks | seated poses need a seat or the floor under the pelvis; place the actor on it |
| jump at N s | give walks an `end` time, start actors where the previous scene left them (`"@after"`), or put a cut there; if none fits, it is an engine bug: report it with the time |
