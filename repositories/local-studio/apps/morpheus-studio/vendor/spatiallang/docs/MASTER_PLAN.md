# SpatialLang — Master Plan (verbatim source)

Source: Nik's planning session "Building an AI Map Designer" (Gemini, exported 2026-10-20). Content is reproduced verbatim from the export; only page headers/footers, references to interactive widgets that do not exist outside that chat, and closing follow-up questions were removed. Code blocks keep the PDF's line wrapping and may contain extraction artifacts (noted where truncated with `…` in the original). Where later sections change earlier ones, **later sections win** (e.g. §11 renames streets/hallways to `<Route>` and animation movement to `<Pathing>`; §12 adds `<Zone>`; §15 adds layers).

---

## 1. Core Paradigm, Perception Bundle, Tools, Stack, Phases

> **Nik's requirement (verbatim):** I need help creating a plan for specs for a program. I've tried rebuilding multiple times. I think finally I just have the simplest solution, which is to allow AI to just plan and draw in 2D. I'm thinking of using JSX, whatever JSX to deliver like a reactor style graphics, and then also like React style graphics, and copy kind of the model of Figma board for AI to have like a set amount of tools to deliver map building really quickly. Give it the tools and make it just like coding the website for it because they do that really well. So I want to make the experience very similar to that for it to build a map. It should have like a Figma grid zooming system so it can zoom in and out, get delivered through the model context protocol and CLI operation so any agent that touches it can operate it. And then basically what we want to do is give the agent a nice library of tools like a person tool, a home tool which pulls it up to basically define what's in it to make a floor plan, and it directly draws in the floor plan or not draws in, but directly designs the floor plans. Same thing for everything so it can be very specific. Zoom in to be more specific so if it's working, if it makes a large building or anything like that, it's a multiplex allowing it to go up and down levels and build each level individually. And yeah, like large scale map designer allowing it to build things out in scoped levels, providing it per tool touch the zoom of yeah, it's like a get this. So basically every tool should have a or every tool call should be getting a getting a section. And when you get that section, it provides the provides that area as a image zoomed in to the spec according to the patterning to have clean pixels so it can understand both a textual, a pixel textual kind of shorthand feed to the LLM through text, but also the image it can use to rationalize if it doesn't have image processing abilities. And then the list of available tools and list of currently in their items that it can use. I'm not sure. What's the best organized way for me to go about this?


**Plan (verbatim):**

```text
You hit on the exact reason 3D spatial engines stall out with LLMs: LLMs weren't trained on 3D coordinate math; they were
trained on millions of React/JSX DOM trees and SVG layouts. When you ask an agent to build a website, it succeeds immediately
because JSX gives it a declarative hierarchy (<Parent><Child/></Parent>), predictable bounding boxes, and scoped components.

Turning map and floorplan design into a "Figma-meets-React" 2D declarative workspace operated via MCP and CLI is the cleanest
architectural pivot you can make. Every "zoom" into a building or floor becomes nothing more than mounting a child JSX component in a
scoped viewport.

Here is the organized architectural blueprint to spec and build this so any LLM—vision-capable or text-only—can build massive, multi-
level maps without losing its spatial bearings.

1. The Core Paradigm: "Spatial JSX" (Semantic Zoom = Component Tree)

Instead of one giant, flat coordinate plane where the AI has to calculate global (X, Y) coordinates for a chair inside a house at (4520,
8910), treat every container like a React component with its own local (0,0) grid.

      Level 0 (World / Region Canvas): A macro grid (e.g., 100x100 tiles, where 1 tile = 10 meters). The AI places macro components:
      <Road/>, <Plot/>, <Building id="hq-1" type="multiplex"/>.

      Level 1 (Building / Multiplex Scope): When the AI "zooms into" <Building id="hq-1"/>, it isn't just magnifying pixels—it is
      opening that component's internal scope. Here, it manages a vertical stack of <Floor level="{1}"/>, <Floor level="{2}"/>,
      <Roof/>.

      Level 2 (Floorplan Scope): Entering <Floor level="{1}"/> opens a local grid (e.g., 40x30 tiles, where 1 tile = 0.5 meters). The
      AI places <Room/>, <Wall/>, <Door/>, <Stairwell/>.

      Level 3 (Room / Interior Scope): Entering <Room id="kitchen"/> lets it place <Prop type="counter"/>, <Person id="npc-
      1"/>, and <Path/> markers relative to the room's top-left corner.

[World Canvas] (100x100m Grid)
  └── <Building id="bldg_01" x={12} y={8} w={20} h={15}>
        ├── <Floor level={1}> (Local 20x15m Grid)
        │     ├── <Room id="lobby" x={0} y={0} w={10} h={10}>
        │     │     ├── <Prop type="desk" x={4} y={2} />
        │     │     └── <Person id="guard_1" x={5} y={3} facing="S" />
        │     └── <Stairwell id="stairs_main" x={10} y={0} w={4} h={4} connectsTo={[2]} />
        └── <Floor level={2}> (Local 20x15m Grid)
              └── ...

2. The "Universal Perception Payload" (Every Tool Call Returns This)

Your idea of having every tool call return a scoped snapshot of the current viewport is the secret sauce. In MCP, a tool response can
return an array of content blocks (both text and image base64).

Whenever an agent calls any tool (e.g., scope_into, apply_jsx, switch_floor), the server automatically responds with a 4-Part
Perception Bundle:

A. The Scoped JSX Tree (Structural Truth)

Only shows the active node and its immediate children (collapsing deeper children into self-closing tags so the context window never
bloats).

<Floor building="bldg_01" level={1} grid="20x10" unit="1m">
  <Room id="lobby" x={0} y={0} w={10} h={10} style="tile" />
  <Room id="office" x={10} y={0} w={10} h={10} style="carpet" />
  <Door id="d1" x={10} y={4} orientation="V" />
  <Person id="guard_1" x={3} y={3} role="security" />
</Floor>

B. The Pixel-Textual Shorthand Grid (For Text-Only / Fast Spatial Reasoning)

Even vision models struggle to count exact grid squares in an image. Including a compact ASCII/Unicode grid with coordinate rulers gives
every LLM instant, zero-hallucination spatial math:

        01234567890123456789
     00 ####################
     01 #.........#........#
     02 #.........#........#
     03 #..@......#........#       Legend:
     04 #.........+........#       # = Wall      . = Floor (lobby/office)
     05 #.........#........#       + = Door (d1) @ = Person (guard_1)
     06 ####################

C. The Clean-Pixel Visual Snapshot (For Vision-Capable Models)

Using Satori or an headless SVG-to-PNG renderer (resvg-js), your JSX components render directly into a crisp, high-contrast 2D top-
down schematic PNG with numbered grid lines and ID labels overlaid—just like a Figma artboard export.

D. Contextual Manifest (Available Tools + Active Inventory)

{
     "current_scope": "world > bldg_01 > floor_1",
     "floors_in_building": [1, 2, 3],
     "active_floor": 1,
     "available_components_at_this_zoom": ["<Room>", "<Wall>", "<Door>", "<Stairwell>", "<Prop>", "<Person>"],
     "entities_in_view": [
       {"id": "lobby", "type": "Room", "bounds": [0,0,10,10]},
       {"id": "office", "type": "Room", "bounds": [10,0,10,10]},
       {"id": "guard_1", "type": "Person", "pos": [3,3]}
     ]
}

3. The Minimalist Tool Library (MCP + CLI Parity)

Instead of 40 micro-tools (draw_line, move_wall_left, delete_door), give the AI 6 Figma-style navigation + JSX mutation tools.
Every MCP tool maps 1:1 to a CLI subcommand (mapc <command>) so Claude Code, Gemini CLI, Codex, or any MCP client can drive it
identically.


    Tool / CLI Command      Purpose               What It Does

    inspect_scope (mapc     Camera / Zoom /       Zooms into a target ID (bldg_01), switches floors (level=2), or pans a viewport
    scope)                  Pan                   window (x, y, w, h) on a large canvas. Returns the 4-Part Perception Bundle.

    apply_jsx (mapc         The "Write Code"      Accepts a JSX snippet to insert, update, or replace elements inside the current
    apply)                  Tool                  scope. Just like React: if an id exists, it updates props; if new, it mounts it.

    remove_nodes (mapc                            Deletes an array of element IDs (["wall_2", "guard_1"]) from the current scope
                            Clean Deletion
    rm)                                           and returns the updated Perception Bundle.

                            Domain Tools          Queries or stamps pre-built templates (type="home_2br", type="person_npc",
    use_prefab (mapc
                            (Home, Person,        type="stair_core") so the AI doesn't have to design every bathroom or character
    prefab)
                            etc.)                 from scratch.

                                                  Adds, clones, or reorders vertical floors inside a <Building> (action="clone",
    manage_levels (mapc     Multiplex /
                                                  from=1, to=2), automatically aligning vertical shafts like <Stairwell> and
    level)                  Verticality
                                                  <Elevator>.

    validate_layout                               Runs spatial lint checks on the current scope: checks for overlapping rooms,
                            Compiler / Linter
    (mapc check)                                  unreachable doors, unlinked stairs between floors, or out-of-bounds props.

4. Why "Compiler Feedback" Makes This Feel Like Coding a Website

When an AI writes React code, if it makes a mistake, TypeScript or ESLint tells it what broke. Your map engine should do the exact same
thing when apply_jsx is called:

      Collision Warnings: "Warning: <Room id="kitchen"> overlaps with <Room id="bath"> at tiles (8,2)-(10,5)."

      Vertical Alignment Checks: When switching from Floor 1 to Floor 2, the engine automatically renders Floor 1's <Stairwell> and
      <Elevator> footprints as locked ghost nodes on Floor 2 so the AI knows exactly where vertical connections come through the
      floor!

5. Recommended Tech Stack (Zero-Bloat, Fast Rebuild)

To avoid getting bogged down in heavy game engine boilerplate, keep the stack pure TypeScript:

    1. State & AST Layer: Store the entire world as a single clean JSON/JSX tree on disk (world.map.jsx or world.json). Every edit is
       instant and git-diffable.

    2. 2D Renderer (JSX-to-SVG-to-PNG):

            Write your map primitives (<Room>, <Wall>, <Person>) as actual React functional components that return <svg>
            elements!

            When the AI calls a tool, render the active scope to an SVG string using react-dom/server (renderToStaticMarkup), and
            convert that SVG to a crisp PNG buffer in ~5 milliseconds using @resvg/resvg-js.

    3. Interactive Figma Viewer (For You): A lightweight Vite + React web canvas using react-zoom-pan-pinch or tldraw/xyflow that
       watches the state file via WebSocket. As the AI runs CLI/MCP commands, you watch the map pop into existence live in your
       browser, and you can click any building to inspect its floors.

    4. Dual Interface Entrypoint: One core MapEngine class wrapped by:

            @modelcontextprotocol/sdk (Stdio / HTTP MCP Server)

            commander (CLI binary for bash-based coding agents)

6. Phased Implementation Plan (How to Build It Without Getting Stuck)

      Phase 1: The JSX Schema & ASCII/SVG Renderer (1–2 Days)

            Define the 8 core JSX tags (<World>, <Building>, <Floor>, <Room>, <Wall>, <Door>, <Prop>, <Person>).

            Build the function that takes a node ID and outputs: (1) the scoped JSX string, (2) the 2D ASCII grid, and (3) the rendered
            SVG/PNG image.

      Phase 2: The 6-Tool MCP + CLI Wrapper (1 Day)

            Wire inspect_scope, apply_jsx, and manage_levels into an MCP server and CLI script. Test it immediately by asking an
            agent: "Create a 3-story office building and design Floor 1 and Floor 2."

      Phase 3: The Spatial Linter & Ghost Floors (1 Day)

            Add overlap detection and automatic stairwell/perimeter "ghosting" when an agent moves up or down floors in a multiplex.

      Phase 4: The Live Figma-Style Web Board (1–2 Days)

            Put a simple pan/zoom React frontend over the state file so you can visually browse the world, toggle floor levels, and click
            elements to copy their IDs.

write the full Master Spec Document so you can hand it directly to a coding agent to scaffold?
```

## 2. 2D-to-3D Proxy Metadata & Relational Stacking

> **Nik's requirement (verbatim):** One of the things I'm seeing from this is really cool, but also stacking things and declaring relationships within metadata, and then the metadata itself, I would like it to add a x y z for the scaling of it. And it's just 2D, but through metadata, we will replace that with actual what's it called? 3D assets afterwards. So it only paints the picture, it only manages the picture in the metadata, and then when we take the metadata and the picture, we just replace things like so boxes become cubes, circles become either spheres, cones, or wherever it was declared in the metadata, which could be different. But yeah.


**Plan (verbatim):**

```text
Treating the 2D JSX canvas as a semantic proxy layer (or "2.5D Blueprint") solves the hardest problem in AI 3D scene
generation: the AI never has to compute 3D mesh intersections or camera matrices, yet the final output is a true, relationally-
locked 3D world.

In this architecture, the AI thinks it is simply drawing a clean 2D Figma floorplan with React components (<Box2D>, <Circle2D>), while
attaching declarative 3D Volumetric Metadata (scale3d, shape3d, assetId, and relations) as props. Later, your downstream 3D
compiler reads that exact JSX AST and hydrates every 2D shape into a 3D primitive (cube, sphere, cone, cylinder) or a full GLTF/USDZ
mesh, automatically computing Z-elevation from the stacking hierarchy.

Here is how to structure the 2D-to-3D Proxy Metadata & Relational Stacking Spec.

1. The 2D-to-3D Proxy Mapping Rule
Every element in the AI's toolset has a 2D Footprint (what is drawn on the Figma grid and ASCII view) and a 3D Hydration Metadata
payload (what it becomes in the 3D engine).


  2D JSX Footprint                                               scale3d={[x, y, z]}
                           shape3d Metadata Options                                          Downstream 3D Hydration Examples
  (What AI Draws)                                                Behavior

                           "cube" | "prism" | "wedge" |          [width, depth,
  <Box> (x, y, w, d)                                                                         Walls, desks, buildings, beds, cabinets
                           "mesh"                                height] in meters

                                                                                             Pillars (cylinder), trees/foliage
                           "cylinder" | "sphere" | "cone"        [diameterX,
  <Circle> (x, y, r)                                                                         (cone/sphere), characters (capsule), round
                           | "capsule" | "mesh"                  diameterY, heightZ]
                                                                                             tables

                           "extrude" | "wall_strip" |            [thickness, _,              Custom perimeter walls, winding roads,
  <Polygon> / <Path>
                           "pipe"                                heightZ]                    countertops, fences


Note on Coordinate Convention: Keep the 2D grid strictly X (left-right) and Y (top-down depth) so it matches standard 2D screen/SVG
math, and reserve Z strictly for vertical height/elevation in scale3d={[x, y, z]} and elevationZ. That way, the AI never confuses
2D Y with 3D height.

2. Declarative Stacking & Relational Metadata (No Z-Math Required)

Instead of forcing the AI to calculate that a table is 0.75m tall and a lamp on top of it must therefore be placed at Z = 0.75m, let the AI
declare stacking and relational bonds either via JSX Nesting or Metadata Attributes.

A. Implicit Stacking via JSX Nesting (stack="on_top")

When the AI puts a child inside a parent component with stack="on_top", the 2D view simply renders the child centered or positioned
inside the parent's 2D bounding box, while the 3D compiler automatically sets child.z = parent.z + parent.scale3d[2].

<Room id="office_1" x={0} y={0} w={10} d={8} scale3d={[10, 8, 3.0]}>

   {/* 2D Box on grid -> 3D Rectangular Desk (1.6m x 0.8m x 0.75m tall) */}
   <Box
     id="desk_main"
     x={4} y={2} w={1.6} d={0.8}
     meta={{
       shape3d: "cube",
       assetId: "mesh_mahogany_desk_01",
       scale3d: [1.6, 0.8, 0.75],
       material: "wood_dark"
     }}
   >
     {/* Stacked ON TOP of desk_main: Z is auto-calculated as 0.75m! */}
     <Circle
       id="desk_lamp"
       x={0.2} y={0.2} r={0.15}
       stack="on_top"
       meta={{
         shape3d: "cone",
         assetId: "prop_brass_lamp",
         scale3d: [0.3, 0.3, 0.45]
       }}
     />
     <Box
       id="monitor_1"
       x={0.5} y={0.1} w={0.6} d={0.15}
       stack="on_top"
       meta={{

         shape3d: "cube",
         assetId: "prop_ultrawide_monitor",
         scale3d: [0.6, 0.15, 0.4],
         facing: "S"
       }}
     />
   </Box>

</Room>

B. Explicit Relational Links (relations Metadata)

For objects that aren't inside each other—like a chair tucked under a desk, a painting mounted on a wall, or a character facing a terminal
—the AI declares a relations block inside meta:

<Circle
   id="exec_chair"
   x={4.8} y={3.0} r={0.35}
   meta={{
      shape3d: "cylinder",
      assetId: "mesh_leather_chair",
      scale3d: [0.7, 0.7, 1.1],
      relations: [
        { type: "tucked_under", target: "desk_main", offset: 0.2 },
        { type: "facing", target: "monitor_1" },
        { type: "grounded_to", target: "office_1.floor" }
      ]
   }}
/>

Supported relational primitives your compiler can resolve deterministically:

      on_top_of (target): Snaps object bottom (Z_min) to target's top (Z_max) and clamps (X, Y) within the target's 2D footprint.

      mounted_on (target, elevationZ): Snaps object flush against a <Wall> surface normal at a given height (e.g., windows, TVs, wall
      sconces).

      attached_to / snapped_to (target, edge): Magnetic edge snapping (e.g., nightstand flush against the "east" edge of a bed).

      facing (target | "N"|"S"|"E"|"W"): Computes the exact 3D Yaw rotation quaternion during 3D hydration so the AI never touches
      radians or Euler angles.

      connects_vertical (fromFloor, toFloor): Used on <Stairwell> and <Elevator> boxes to punch holes in ceiling meshes and
      align multi-floor multiplex stacks.

3. How the 2D View Represents Z-Stacking & 3D Shapes to the AI

Since the AI only sees the 2D PNG Snapshot and the Text/JSX Bundle during tool calls, how does it know two things are stacked on top
of each other versus colliding on the floor?

    1. Z-Order Badge & Outline Coding in the 2D Renderer:

            Floor-level items (stack="floor", Z = 0): Solid thick outlines in the 2D SVG snapshot.

            Stacked items (stack="on_top", Z > 0): Rendered on top of the parent shape with a subtle drop shadow and a tiny badge
            label like desk_lamp [Z: +0.75m | cone].

            Wall-mounted items (mounted_on): Drawn straddling the wall line with a bracket indicator.

    2. Collision Linter Understands Stacking:

            If <Box id="chair"> overlaps <Box id="desk"> at Z = 0 without a tucked_under or on_top relation, the linter flags a
            Floor Collision Error.

            If <Circle id="lamp" stack="on_top"> overlaps <Box id="desk">, the linter recognizes it is vertically stacked and
            validates that the lamp's footprint fits inside the desk's boundary!

4. The Two-Stage Pipeline: "2D Paint" -> "3D Hydrate"
This cleanly decouples your AI Map Builder (MCP/CLI) from your 3D Runtime:

STAGE 1: AI Map Designer (2D JSX + Metadata)
[AI Agent] ──(MCP / CLI)──> [2D Spatial JSX Engine]
                              ├── Validates 2D Bounds + Stacking Rules
                              ├── Outputs 2D SVG/PNG + ASCII to AI
                              └── Saves canonical `scene.spatial.jsx`
                                        │
                                        ▼
STAGE 2: 3D Hydration Compiler (Deterministic Post-Process)
                            [Hydration Pass (Three.js / Babylon / USD / Unreal)]
                              ├── 1. Extrudes <Floor> & <Wall> polygons to scale3d[2]
                              ├── 2. Resolves `stack="on_top"` into world Z coordinates
                              ├── 3. Resolves `facing` & `mounted_on` into 3D Quaternions
                              └── 4. Swaps <Box>/<Circle> with:
                                   • Greybox 3D Primitives (Cube/Sphere/Cone scaled to XYZ)
                                   • OR Final 3D Meshes (`assetId` scaled to `scale3d` bounding box)

Why this is a superpower for testing: You get an instant "3D Greybox Mode" for free. Even before you have 3D models for every prop,
the hydration compiler can read shape3d: "cube" | "sphere" | "cone" | "cylinder" and scale3d: [x, y, z] and immediately
generate a playable, accurately scaled 3D blockout of the entire multiplex building in Three.js in milliseconds. When a 3D asset is ready, it
swaps into that exact [x, y, z] bounding box.
```

## 3. Frames, Splines/Brushes, Stickers, Home Builder

> **Nik's requirement (verbatim):** Also, there's the flooring, so it needs a paintbrush or at least a spline tool so we can make the flooring or declare. Give it basically like framing options so you can create a frame and then it can change the fill and then make an outline. The outline equals walls or barriers or boundaries, and then the fill equals floor. From that fill, how we apply the fill is different because they will have predefined metadata to them such as floor type or if it's a street or if it's a spline or a line that it's making. Then the texture can also declare what it is. Is it dirt road? Is it asphalt street? Is it sidewalk? All that's within the metadata. And then also we need the home builder, like a home tool to make a home like floor plans and then declare what's in there, placing furniture, probably like set enum. It's playing with sticky notes basically, or not sticky notes but like icons and placing icons, like a toilet icon where a toilet will be, bathtub icon there, counter icons here or whatever. Not even icons but like stickers.


**Plan (verbatim):**

```text
Treating the entire map engine like a Figma / FigJam Board with Three Primitives—Frames (Fill = Floor, Stroke =
Walls/Barriers), Splines/Brushes (Paths with surface metadata like streets or rivers), and Stickers (Enum-typed 2D stamps that hydrate
into 3D furniture, appliances, and characters)—locks the whole mental model together.

When an LLM designs on a FigJam board, it doesn't calculate vertex geometry for a toilet or road bevels. It draws a Frame, sets
fill="tile_white" and stroke="wall_drywall", and drops a <Sticker type="TOILET"/> snapped to the north wall.

Here is how to spec the Frame (Fill/Stroke), Spline Brush, Home Builder, and Sticker Catalog into your 2D-to-3D JSX architecture.

1. The "Figma Frame" Rule: Fill = Floor, Stroke = Wall / Boundary
In Figma, a Frame is a container that has both a Fill (interior surface) and a Stroke (perimeter boundary), plus the ability to clip or hold
child frames. By mapping this 1:1 to <Frame>, the AI gets room creation, floor painting, and wall extrusion in a single component:


  Frame Property       2D FigJam / SVG Behavior                                   3D Hydration Compiler Behavior

                       Paints the 2D interior polygon with a clean
  fill                                                                            Generates the 3D Floor Mesh / Terrain Patch with the
                       color/pattern ("hardwood", "ceramic_tile",
  (SurfaceEnum)                                                                   matching PBR material and collision surface properties.
                       "grass", "concrete").

                       Draws the 2D perimeter outline                             Extrudes a 3D Wall / Barrier Mesh along the perimeter to
  stroke
                       ("wall_exterior", "wall_interior",                         strokeMeta.heightZ (e.g., 2.8m for drywall, 1.2m for fence,
  (BarrierEnum)
                       "fence_wood", "curb", "none").                             0.15m for curb).

                       Punches clean gaps in the 2D stroke line for doors,        Performs Boolean/CSG portal cutouts in the extruded 3D
  cutouts (Portals)
                       arches, or windows.                                        wall mesh and inserts the 3D door/window frame.


{/* A Home Frame where the outer stroke is brick exterior walls, and inner Frames are rooms */}
<Frame
  id="home_lot_01"
  x={10} y={10} w={16} d={12}
  fill="grass_lawn"
  stroke="fence_picket"
  strokeMeta={{ heightZ: 1.2, thickness: 0.1, skipEdges: ["S"] }}
>
  {/* House Footprint */}

  <Frame
    id="house_main"
    x={2} y={2} w={12} d={8}
    fill="subfloor_concrete"
    stroke="wall_brick_exterior"
    strokeMeta={{ heightZ: 3.0, thickness: 0.25 }}
  >
    {/* Bathroom Frame: Fill = Tile Floor, Stroke = Interior Drywall */}
    <Frame
      id="room_bath"
      x={0} y={0} w={4} d={3}
      fill="tile_hex_white"
      stroke="wall_drywall"
      strokeMeta={{ heightZ: 2.8, thickness: 0.12 }}
      portals={[
        { edge: "S", offset: 1.5, width: 0.9, type: "DOOR_HINGED" },
        { edge: "N", offset: 1.2, width: 1.0, type: "WINDOW_FROSTED", elevationZ: 1.2 }
      ]}
    />
  </Frame>
</Frame>

2. The Paintbrush & Spline Tool (<Spline> & <BrushRegion>)
For streets, winding dirt roads, sidewalks, rivers, or painted floor zones (like a tiled kitchen apron that transitions into living room
hardwood without a wall between them), the AI uses two vector painting tags:

A. <Spline> (Linear Paths: Roads, Sidewalks, Rivers, Utility Lines)

The AI provides an array of 2D waypoints points={[[x1,y1], [x2,y2], ...]} and a width. The surface and stroke enums tell the
3D compiler what kind of path it is:

{/* A curved 2-lane asphalt street with concrete sidewalks on both sides */}
<Spline
   id="main_street"
   points={[[0, 20], [25, 20], [40, 35], [80, 35]]}
   curve="catmull_rom"
   width={8.0}
   fill="asphalt_street_2lane"
   stroke="curb_concrete"
   meta={{
      layer: "ground_overlay",
      elevationZ: 0.0,
      sidewalkWidth: 1.5,
      sidewalkFill: "concrete_paver",
      lanes: 2,
      speedLimit: 35
   }}
/>

{/* A dirt trail branching off the street */}
<Spline
   id="forest_trail"
   points={[[40, 35], [42, 50], [55, 65]]}
   curve="bezier"
   width={2.5}
   fill="dirt_road_rutted"
   stroke="none"
   meta={{ elevationZ: 0.02, blendEdge: 0.5 }}
/>

B. <BrushRegion> (Freeform / Polygon Floor Paint)

When the AI wants to paint a zone inside a room or yard without building a wall around it (e.g., a gravel patio, a carpeted lounge zone
inside an open-plan office, or a puddle/mud patch), <BrushRegion> acts like a paintbrush polygon with stroke="none":

<BrushRegion
  id="patio_zone"

   polygon={[[2,8], [8,8], [8,11], [2,11]]}
   fill="stone_flagstone"
   stroke="edging_metal"
   meta={{ elevationZ: 0.05 }}
/>

3. The "Sticker" System (<Sticker>) — FigJam-Style Enum Stamps
Instead of making the AI invent geometry for every toilet, bathtub, stove, or sofa, give it a strict Enum Sticker Library.

In 2D, every <Sticker> renders as a recognizable architectural/FigJam icon inside its exact 2D bounding footprint (w, d) with a
directional arrow showing facing. In 3D, each Sticker enum maps directly to a known Default scale3d: [w, d, h], shape3d fallback,
and assetId.

How Stickers Work in JSX:

<Frame id="room_bath" x={0} y={0} w={4} d={3} fill="tile_hex_white" stroke="wall_drywall">

   {/* Toilet Sticker snapped flush to North wall */}
   <Sticker
      id="bath_toilet"
      type="PLUMBING_TOILET"
      x={0.8} y={0.1}
      facing="S"
      snap={{ edge: "N", flush: true }}
   />

   {/* Bathtub Sticker tucked into NE corner */}
   <Sticker
      id="bath_tub"
      type="PLUMBING_BATHTUB"
      x={2.2} y={0.1}
      facing="S"
      snap={{ corner: "NE" }}
   />

   {/* Vanity Counter Sticker with a Mirror Sticker mounted on the wall above it */}
   <Sticker
     id="bath_vanity"
     type="COUNTER_VANITY_SINGLE"
     x={0.1} y={1.5}
     facing="E"
     snap={{ edge: "W", flush: true }}
   >
     <Sticker
       id="vanity_mirror"
       type="DECOR_WALL_MIRROR"
       stack="mounted_above"
       meta={{ elevationZ: 1.1, scale3d: [0.8, 0.05, 1.0] }}
     />
   </Sticker>

</Frame>

The Built-In Sticker Enum Dictionary (With Auto-3D Defaults)

Because each Sticker has pre-baked defaults in your schema registry, the AI doesn't even have to type scale3d unless it wants to
override the size:


  Sticker                                                                    Default 2D              Default scale3d [x, y, z] &
                      Enum Examples (type="...")
  Category                                                                   Footprint (w × d)       shape3d Fallback

                      PLUMBING_TOILET, PLUMBING_BATHTUB,                                             Toilet: [0.5, 0.7, 0.8]
  Bathroom                                                                   Toilet: 0.5×0.7m |
                      PLUMBING_SHOWER_STALL,                                                         (cylinder+cube) | Tub: [1.7, 0.8,
  (PLUMBING_*)                                                               Tub: 1.7×0.8m
                      PLUMBING_SINK_PEDESTAL                                                         0.6] (prism)

  Sticker                                                                       Default 2D              Default scale3d [x, y, z] &
                      Enum Examples (type="...")
  Category                                                                      Footprint (w × d)       shape3d Fallback

  Kitchen             KITCHEN_COUNTER_RUN, KITCHEN_ISLAND,                      Counter: 0.6m deep      Counter: [w, 0.6, 0.9] (cube) |
  (KITCHEN_*)         KITCHEN_STOVE, KITCHEN_FRIDGE, KITCHEN_SINK               | Fridge: 0.9×0.8m      Fridge: [0.9, 0.8, 1.8] (cube)

                                                                                Queen Bed:
  Living/Bed          FURN_BED_QUEEN, FURN_SOFA_3SEAT,                                                  Bed: [1.6, 2.0, 0.65] (cube) |
                                                                                1.6×2.0m | Sofa:
  (FURN_*)            FURN_DINING_TABLE, FURN_DESK, FURN_CHAIR                                          Chair: [0.5, 0.5, 0.9] (cylinder)
                                                                                2.2×0.9m

  Structure           STRUCT_STAIRS_STRAIGHT, STRUCT_STAIRS_L,                  Stairs: 1.2×3.0m |      Stairs: [1.2, 3.0, 3.0] (wedge) |
  (STRUCT_*)          STRUCT_ELEVATOR, STRUCT_PILLAR_ROUND                      Pillar: r=0.3m          Pillar: [0.6, 0.6, 3.0] (cylinder)

                                                                                                        Person: [0.6, 0.6, 1.75]
  Actors/Life         ACTOR_PERSON_IDLE, ACTOR_PERSON_SEATED,                   Person: r=0.3m |
                                                                                                        (capsule) | Car: [2.0, 4.5, 1.45]
  (ACTOR_*)           ACTOR_DOG, ACTOR_VEHICLE_SEDAN                            Car: 2.0×4.5m
                                                                                                        (prism)

  Foliage/Ext         EXT_TREE_PINE, EXT_TREE_OAK, EXT_BUSH,                    Pine: r=1.5m |          Pine: [3.0, 3.0, 6.0] (cone) | Oak:
  (EXT_*)             EXT_STREETLIGHT, EXT_FIRE_HYDRANT                         Light: r=0.2m           [4.0, 4.0, 5.5] (sphere)


4. The home_builder Tool (Declarative Floorplan Generator + Sticker Kit)
You mentioned wanting a dedicated Home Tool (home_builder / mapc home) that pulls up a house scope, lets the AI define the floorplan
rooms and floors, and immediately equips it with the right room fills, wall strokes, and room-specific stickers.

When the AI calls home_builder, it can work in two ways:

    1. Declarative Program Mode (Fast Scaffolding): The AI passes a room manifest (floors: 2, rooms: ["living", "kitchen",
       "bath_1", "master_bed"], footprint: [12, 10]), and home_builder generates the initial subdividing <Frame> grid with doors
       connecting them and opens the scope on Floor 1.

    2. Scoped Interior Sticker Mode: Once inside a home or room scope, the Perception Payload automatically filters the
       available_stickers list to match that room's context (e.g., zooming into room_bath highlights PLUMBING_* and
       COUNTER_VANITY_* stickers, plus tile_* floor fills).

┌───────────────────────────────────────────────────────────────────┐
│ VIEWPORT: house_main > floor_1 > room_kitchen (5.0m x 4.0m)       │
│ Fill: "hardwood_oak" | Stroke: "wall_drywall" (H: 2.8m, T: 0.12m)│
├───────────────────────────────────────────────────────────────────┤
│     0.0   1.0   2.0   3.0    4.0   5.0                            │
│ 0.0 ╔═════╤═══════════╤═════╤═══════╗                             │
│ 0.5 ║ [F] │ [COUNTER] │[SNK]│ [STV] ║ Legend (Stickers):          │
│ 1.0 ╚═════╧═══════════╧═════╧═══════╝ [F]      = KITCHEN_FRIDGE   │
│ 1.5     .    .      .     .      .     ║ [SNK] = KITCHEN_SINK     │
│ 2.0     .  ┌───────────────┐     .     ║ [STV] = KITCHEN_STOVE    │
│ 2.5     .  │ [ISLAND_BAR] │      .     ║ [o]   = FURN_STOOL (x3)  │
│ 3.0     .  └─[o]──[o]──[o]─┘     .     ║ +     = DOOR_ARCHWAY     │
│ 3.5     .    .      .     .      .     ║                          │
│ 4.0 ══════════════+═════════════════╝                             │
└───────────────────────────────────────────────────────────────────┘

5. Summary of How Everything Layers Together
    1. Canvas / Terrain (<World>): Macro grid where <Spline> draws streets/rivers (asphalt_street, dirt_road, sidewalk) and
       <BrushRegion> paints biome zones (forest_floor, sand, parking_lot).

    2. Buildings & Multiplexes (<Building>): Vertical stack of <Floor level="{n}"> scopes.

    3. Frames (<Frame>): Any enclosed or semi-enclosed space. fill = floor material, stroke = wall/barrier type + 3D extrusion
       height, portals = doors/windows.

    4. Stickers (<Sticker type="ENUM">): FigJam-style 2D icons with pre-baked 3D dimensions (scale3d), primitive fallbacks (cube,
       sphere, cone, cylinder), wall-snapping (snap), and vertical stacking (stack="on_top").
```

## 4. Gap Fixes: Clearance, Ceilings, Walls, Telemetry, Repeaters, Custom, Pins

> **Nik's requirement (verbatim):** I really like this. All this looks really good. Outside that, what gaps do we have in terms of flexibility and application to this? As in, if I wanted to calculate, what are we not considering that would be easy wins as well as great introductions to customization /


 accuracy / representation?


**Plan (verbatim):**

```text
Right now, your core loop (Frames = Floors/Walls, Splines = Paths, Stickers = 3D Props, Scoped Zoom = Perception Bundle)
covers about 80% of static layout generation. Where systems like this usually hit a wall—and where you can score massive "easy wins"
for accuracy, calculation, and customization—is in how space behaves once it’s drawn.

If an AI builds a map or a house, you don’t just want a dead 3D diorama; you want the engine to calculate clearances, ceilings,
lighting, navigation paths, and camera angles automatically, and you want escape hatches so you aren't locked into rigid rectangles
or hardcoded stickers.

Here are the 7 highest-leverage gaps to add to your spec right now—each designed to cost almost nothing in 2D complexity while
multiplying what your 3D compiler and agents can do.

1. Clearance & "Use-Space" Halo Math (Preventing the "Locked Door" Problem)

      The Gap: Right now, a <Sticker type="PLUMBING_TOILET"/> only knows its physical bounding box (0.5m × 0.7m). An AI will
      happily place a toilet with 0.05m between the bowl and the opposite wall, or put a sofa directly blocking a door swing. Technically,
      the 3D boxes don't overlap, so a basic collision check passes—but the room is unusable.

      The Easy Win (clearance Metadata + 2D Dotted Halos): Every Sticker and Portal (DOOR_HINGED) gets a built-in clearance box
      (e.g., front: 0.6m in front of a toilet or sink; a 90° arc for a hinged door).

            In 2D: Rendered as a faint dashed outline in front of the sticker or door.

            In the Linter: Physical boxes cannot overlap physical boxes, and physical boxes cannot intrude into another object's
            clearance zone. The AI immediately sees: "Lint Warning: bath_vanity blocks the swing arc of door_1 by 0.25m."

2. The "Ceiling & Roof" Problem (Closing the 3D Box + Auto-Lighting)

      The Gap: <Frame> gives you fill (Floor) and stroke (Walls)—which generates an open-top dollhouse in 3D. When a camera or
      character goes inside the 3D room, there is no ceiling, no roof on the building, and no light sources unless the AI manually places 30
      ceiling lamps.

      The Easy Win (ceiling Prop on <Frame> + <Roof> on <Building>): Add a single ceiling prop to <Frame>:

      <Frame
         id="room_kitchen"
         x={0} y={0} w={5} d={4}
         fill="hardwood_oak"
         stroke="wall_drywall"
         ceiling={{
            type: "flat_drywall",               // or "vaulted", "exposed_beams", "open_sky"
            heightZ: 2.8,
            autoLight: "recessed_grid",         // Compiler auto-spawns 3D point/spot lights!
            lightTempK: 3500
         }}
      />

            Why this is huge: In 2D top-down view, ceiling lights clutter the floorplan. By making autoLight: "recessed_grid" |
            "central_chandelier" | "fluorescent_office" a declarative property on the Frame's ceiling, the 2D canvas stays 100%
            clean, while the 3D compiler automatically calculates an evenly-spaced grid of light fixtures at Z = 2.8m.

3. Wall-Thickness Alignment & Shared Walls (align: Inner vs. Center vs. Outer)

      The Gap: In 2D SVG, a stroke is 1 pixel wide. In 3D, an exterior brick wall is 0.25m thick and an interior drywall is 0.12m thick. If two
      4m × 4m rooms sit side-by-side at x=0 and x=4, do their walls double-up (0.24m thick) or eat into the room's interior floor area?

      The Easy Win (Centerline Deduplication + strokeAlign):

         1. Rule 1 (strokeAlign): Default exterior <Building> frames to strokeAlign="outer" (so a 10m × 10m interior floor stays a
            true 10m × 10m inside). Default interior <Frame> rooms to strokeAlign="center".

         2. Rule 2 (Co-linear Wall Deduplication): When the 3D compiler sees two adjacent <Frame> edges sharing the exact same line
            segment (e.g., Kitchen East wall at x=5 and Living Room West wall at x=5), it merges them into a single shared 3D wall
            with Material A (tile backsplash) on side A and Material B (painted drywall) on side B, and punches any portal
            (DOOR_ARCHWAY) cleanly through both!

4. Continuous Calculation Tools (Area, Cost/BOM, & NavMesh Reachability)

      The Gap: LLMs are notoriously bad at mental arithmetic when summing up polygons, checking if every room is reachable from the
      front door, or estimating how much space is left.

      The Easy Win (Auto-Calculated Telemetry in the Perception Bundle): Because your engine holds the exact 2D geometry, let the
      computer do the math and hand it to the AI in every tool response:

             Floor Area & Coverage %: "area_sq_m": 20.0, "occupied_by_stickers_pct": "34%" (tells the AI immediately if a
             room is too empty or overcrowded).

             A Pathfinding / Reachability Graph:* Automatically run a 2D grid flood-fill from the building's main entrance portal through all
             doors and stairs. If the AI forgets to put a door on a bedroom, the Perception Bundle flags: "unreachable_frames":
             ["room_guest_bed"].

             Instant Bill of Materials (BOM) / Asset Manifest: A single CLI command (mapc calc) outputs exact total linear meters of
             wall_drywall, square meters of hardwood_oak, and counts of every Sticker—ready for asset pre-loading or budget
             simulation.

5. "Smart Repeaters" (<LinearArray> & <GridArray>) for Fast Customization
      The Gap: If an AI wants to place 12 streetlights along a curved road, 8 pillars in a lobby, or 6 chairs around a conference table,
      forcing it to manually calculate 12 separate <Sticker x="{...}" y="{...}"/> tags wastes tokens and leads to crooked rows.

      The Easy Win (Declarative Repeater Wrappers): Let the AI wrap any <Sticker> in a <Repeat> component or attach a repeat
      prop to a <Spline> or <Sticker>:

             Along a Spline: <Spline "EXT_STREETLIGHT", "both", ... 0.5 15.0, id="main_rd" offset: repeatStickers="
             {{" side: spacing: type: }}/>

             Around a Parent Sticker: A dining table sticker with childrenRepeat={{ type: "FURN_CHAIR", pattern: "perimeter",
             count: 6, facing: "inward" }}.

6. Custom Ad-Hoc Stickers (The "Escape Hatch" for Anything Not in the Enum)

      The Gap: What happens when the AI needs a Pool Table, a Sci-Fi Cryo Pod, or a Custom L-Shaped Reception Desk that isn't in
      your 50-item Sticker Enum Registry? If the enum is strictly locked, the AI gets stuck.

      The Easy Win (type="CUSTOM" + Compound Primitives + Prompt Tag): Allow <Sticker type="CUSTOM"> where the AI defines:

         1. A 2D icon/label (label="CRYO", color="#00e5ff").

         2. Either a single shape3d ("capsule", scale3d: [1.2, 2.2, 1.4]) OR a mini compound assembly of 2–3 primitive shapes
            (e.g., cylinder base + sphere top).

         3. An assetPrompt / assetTag (assetPrompt: "futuristic glass cryo-stasis pod with glowing blue tubes") so a
            downstream 3D asset generator (or asset retriever) can later swap the greybox primitive with a generated 3D mesh!

7. First-Person / Isometric Camera Bookmarks (<Anchor> / <CameraPin>)
      The Gap: Once the 2D map is hydrated into 3D, where does the player spawn, where do NPCs patrol, and where should the 3D
      camera render preview shots from?

      The Easy Win (<Pin> Component for Cameras, Spawns, & Waypoints): Give the AI a lightweight <Pin> sticker that has zero
      physical collision in 3D, but compiles into runtime metadata:

      {/* Camera Bookmark: Lets the 3D engine render a 1st-person verification shot back to the AI! */}
      <Pin id="cam_lobby_entry" type="CAMERA_VIEW" x={5.0} y={9.0} elevationZ={1.65} facing="N" fov={75} />

      {/* Patrol Waypoints for an NPC */}
      <Pin id="wp_1" type="NAVMESH_WAYPOINT" x={2.0} y={2.0} next="wp_2" />

             Bonus Feedback Loop: Because <Pin type="CAMERA_VIEW"> defines an exact 3D eye position and target, your 3D
             hydration stage can render a quick 3D greybox screenshot from cam_lobby_entry and pass it back to the AI so it can inspect
             its own room in 3D perspective!

Summary Matrix: How These 7 Additions Upgrade the Engine

  Addition                    2D JSX Effort for AI                  What the Engine Calculates Automatically

  1. Clearance Halos          Zero (built into Sticker defaults)    Detects blocked door swings & cramped furniture before 3D build.

                              1 prop (ceiling={{ autoLight          Encloses 3D rooms, generates roofs, and places 3D light grids
  2. Declarative Ceilings
                              }})                                   automatically.

  Addition                   2D JSX Effort for AI                   What the Engine Calculates Automatically

  3. Wall Alignment &                                               Deduplicates shared walls between rooms & supports two-sided
  Merge                      Zero (strokeAlign defaults)            materials.

  4. Spatial Telemetry       Zero (returned in Perception
                                                                    Computes sq_m, % occupied, and A* door-to-room reachability.
  (calc)                     Bundle)

                             1 prop (repeatStickers /               Places chairs around tables or streetlights along curved splines with
  5. Smart Repeaters
                             pattern)                               exact math.

  6. CUSTOM Sticker                                                 Prevents enum lock-in; creates instant 3D greybox + prompt for 3D
                             <Sticker ... type="CUSTOM">
  Escape                                                            mesh lookup.

                             <Pin ...                               Defines 3D camera angles, player spawns, and NPC patrol waypoints
  7. <Pin> Anchors                                                  on the 2D board.
                             type="CAMERA_VIEW">
```

## 5. Multi-Level Buildings: Spatial Router & Portal Stitching

> **Nik's requirement (verbatim):** Awesome, I approve of all of those. Outside of that, what about something like multi-levels for buildings that have multiple levels? So we need obviously stairs or ascend/descend, and also pathing and being able to stitch or nest maybe, so we can build a building and nest it from the outside and then you can click into it. So we can treat that almost like a different page, like a different web page almost. And yeah.


**Plan (verbatim):**

```text
Treating every building and every floor like a Next.js / React Router web page (href="/world/bldg_01/floor_2")—where
doors, building entrances, and staircases are literally <Link> components that stitch two coordinate spaces together—is the cleanest
way to solve multi-level buildings and interior-exterior nesting.

When an AI codes a multi-page website, it doesn't put the entire application into one giant index.html. It creates separate page files
(World.jsx, HotelExterior.jsx, HotelFloor1.jsx, HotelFloor2.jsx) and connects them with <Link to="/hotel/floor-1"/>.

By applying that exact Web Router + Portal Stitching model to your 2D-to-3D engine, you unlock infinite scale, clean context windows,
and multi-floor pathing.

1. The "Spatial Router" Model: Buildings & Floors as Separate Pages

Instead of stuffing 50 buildings and 200 floors into one giant JSX file, your project directory looks just like a Next.js pages/ or app/ folder:

/map-project
 ├── world.jsx                           # Route: "/world" (Streets, Lots, Building Shells)
 └── /buildings
      └── /plaza_hotel                   # Route: "/world/plaza_hotel" (Building Shell & Level Stack)
           ├── shell.jsx                 # Exterior facade, roof, lot footprint, entry doors
           ├── basement_b1.jsx           # Route: "/world/plaza_hotel/b1" (level = -1)
           ├── floor_1.jsx               # Route: "/world/plaza_hotel/f1" (level = 1, Lobby)
           └── floor_2.jsx               # Route: "/world/plaza_hotel/f2" (level = 2, Rooms)

      From the Outside (/world): <Building d="{18}" id="plaza_hotel" src="./buildings/plaza_hotel/shell.jsx" w="
      {24}" x="{20}" y="{15}"/> is just a clean footprint on the street map with a front entrance portal.

      Clicking In (Human UI) or Routing In (AI Tool): Double-clicking plaza_hotel on the Figma board—or calling mapc route
      /world/plaza_hotel/f1—navigates into that "page." The canvas switches to a crisp 24m × 18m grid where (0,0) is the top-left
      corner of the hotel.

2. "Portal Stitching": How Exterior Doors & Stairs Connect Pages

When a character walks off the street through the front door of plaza_hotel, or walks up a staircase from floor_1 to floor_2, how
does the engine stitch those separate "pages" together into one continuous 3D world and pathfinding graph?

You use Paired Portal Anchors (stitchId)—which work just like <a href="/page#anchor"> in HTML!

A. Exterior-to-Interior Stitching (Street -> Lobby Floor 1)

On the /world page, the building shell declares an entry portal. On the /world/plaza_hotel/f1 page, the south wall has the matching
interior portal with the same stitchId:

// 1. Inside /world.jsx (Macro Street View)
<Spline id="main_st" points={[[0,35], [60,35]]} width={8} fill="asphalt_street_2lane" />

<Building
   id="plaza_hotel"
   route="/world/plaza_hotel"
   x={20} y={15} w={24} d={18}
   levels={[-1, 1, 2, 3]}
   entryPortals={[
      { stitchId: "hotel_main_entry", edge: "S", offset: 12.0, width: 2.4, connectsTo: "/world/plaza_hotel/f1#doo
   ]}
/>
// 2. Inside /buildings/plaza_hotel/floor_1.jsx (Interior Page)
<Floor id="f1" level={1} w={24} d={18} heightZ={3.5} fill="marble_white" stroke="wall_brick_exterior">
  {/* Automatically stitched to the street! */}
  <Portal
     id="door_lobby_main"
     stitchId="hotel_main_entry"
     edge="S" offset={12.0} width={2.4}
     type="DOOR_DOUBLE_GLASS"
     connectsTo="/world#hotel_main_entry"
  />
</Floor>

      What the 2D Renderer Does Automatically: When the AI is editing floor_1.jsx, the 2D snapshot draws a 2-meter "Ghost
      Context Border" around the outside of the building showing the sidewalk and main_st from /world.jsx, so the AI immediately sees
      where the street is relative to the lobby door!

3. Ascend / Descend Mechanics: Vertical Shafts (<VerticalConnector>)

Stairs, elevators, ramps, and ladders are special because they exist on two or more Floor Pages at the exact same (x, y)
coordinates.

Instead of a regular sticker, you give the AI a <VerticalConnector> component (or a Sticker with verticalStitch). When the AI places
a staircase on Floor 1 that ascends to Floor 2, the engine automatically stamps a locked "Arrival Ghost Portal" on Floor 2 at those
exact coordinates.

// On Floor 1 (/world/plaza_hotel/f1)
<VerticalConnector
   id="stairs_west_core"
   type="STAIRS_STRAIGHT"     // or "STAIRS_L", "STAIRS_U", "ELEVATOR", "RAMP", "LADDER"
   x={2.0} y={4.0} w={1.5} d={4.0}
   entryEdge="S"              // Enter at South end on Floor 1 (Z = 0.0m)
   exitEdge="N"               // Exit at North end on Floor 2 (Z = +3.5m)
   fromLevel={1}
   toLevel={2}
   ceilingCutout={true}       // Tells 3D compiler to cut a 1.5m x 4.0m hole in Floor 2's slab!
/>

What Happens Automatically on Floor 2 (/world/plaza_hotel/f2):

When the AI navigates up to Floor 2 (mapc route /world/plaza_hotel/f2), it doesn't have to guess where the stairs came up. The
Perception Bundle on Floor 2 already contains an auto-projected node:

{/* Auto-projected by engine from Floor 1 — locked position so AI builds hallways around it */}
<VerticalLanding
   id="stairs_west_core_landing"
   sourceId="stairs_west_core"
   fromLevel={1}
   x={2.0} y={4.0} w={1.5} d={4.0}
   arrivalEdge="N"             // AI knows characters step off the stairs facing North at (2.75, 4.0)!
   railingEdges={["E", "W", "S"]} // Auto-places 3D safety railings around the floor opening
/>

      Clearance & Pathing Protection: The Floor 2 linter automatically puts a Clearance Halo at the arrivalEdge="N" of the stairwell
      landing so the AI cannot accidentally build a bedroom wall right across the top of the stairs.

4. Multi-Level & Cross-Page Pathfinding (<NavPath>)

You mentioned wanting pathing across levels and nested buildings. Because every <Portal> (doors) and <VerticalConnector>
(stairs/elevators) acts as a graph edge between pages, your engine has a complete Hierarchical 3D Navigation Graph without ever

doing 3D voxel math!

[Street: (32, 35)]
   ──(2D A* on /world)──> [Portal: hotel_main_entry]
   ──(Stitch Transition)─> [Lobby Floor 1: (12, 18)]
   ──(2D A* on /f1)──────> [Stairs Entry: stairs_west_core (S) at Z=0m]
   ──(Ascend +3.5m Z)────> [Stairs Exit: stairs_west_core (N) on /f2 at Z=3.5m]
   ──(2D A* on /f2)──────> [Portal: door_room_204]
   ──(2D A* in Room 204)─> [Target: bed_queen_1]

You can expose this to the AI with a single tool or JSX tag:

      compute_path(from="/world#spawn_1", to="/world/plaza_hotel/f2#room_204"): The engine calculates the exact multi-
      page 2D/3D path across the street, through the front door, across the lobby, up the stairs, and into Room 204.

            It returns total walking distance (48.5m), vertical climb (+3.5m), list of portals traversed, and draws a dashed path line across
            every page the path touches!

            If any door is missing or a staircase isn't connected, it tells the AI the exact broken link: "Path blocked between
            /world/plaza_hotel/f1 and /world/plaza_hotel/f2: No <VerticalConnector> connects Level 1 to Level 2."

5. Onion-Skinning ("Ghost Reference Layers") for Multi-Level Alignment
In architecture (and Figma components), when you design Floor 2, you need to see where the exterior walls, structural pillars, plumbing
stacks, and stairs were on Floor 1.

      The ghostLevel Parameter: Whenever the AI calls inspect_scope(route="/world/plaza_hotel/f2", ghostLevel=1):

         1. In the 2D PNG Snapshot: Floor 1's exterior boundary, pillars, and plumbing walls are drawn at 20% opacity in cyan
            underneath Floor 2's active black/white floorplan.

         2. In the Contextual Manifest: A structural_anchors_below array lists the (x, y) coordinates of load-bearing walls, wet-
            walls (for stacking bathrooms vertically), and stair shafts from Floor 1.

while their Stitched Portals (hotel_main_entry and stairs_west_core) and 3D Hydration Stack connect them into a single
continuous path:

How This Completes Your Toolset
With Spatial Routing & Portal Stitching, your 6-tool MCP/CLI surface only needs one unified navigation concept:

      Every scope is a URL-like Route (/world, /world/plaza_hotel/f1, /world/plaza_hotel/f2/suite_201).

      Clicking a Building in the Web UI (or calling inspect_scope("/world/plaza_hotel/f1")) acts like clicking a link—opening that
      clean local 2D board.

      <Portal stitchId="..."/> stitches interiors to exteriors.

      <VerticalConnector fromLevel="{1}" toLevel="{2}"/> stitches floors vertically, cuts the ceiling slab, projects the landing
      onto the target floor, and links the multi-level A* pathfinder.
```

## 6. Biomes: Zero-Void Coverage & WorldEdge Relations

> **Nik's requirement (verbatim):** Love it. Now, biomes. So, we always want coverage. We don't want anything that's seen that's not touched, right? So, if it's making one city here, one city there, and you zoom out from the map, you're going to see a whole bunch of black in between, so we need it to cover everything. What's the best way to give it that ability? Or maybe we should point those boundaries out. So, if there's one there and one there, we should have either a flag or a rule that paints out or shows it of the relation. We should make a relationship probably between locations, and that relationship defines what's in between. So, it could be accessible or inaccessible. If it's accessible, there should be a path. If it's inaccessible, that means there's a blocker. So, what's the blocker? Is it water? Is it ocean? Is it mountain? Is it a canyon? Different relationships establish a context for the world to build off of based on the rules.


**Plan (verbatim):**

```text
The "Black Void Problem" is the #1 immersion killer in AI-generated worlds. If an agent places City_A at (100, 100) and
City_B at (800, 600), asking the LLM to manually paint 500,000 square meters of trees, hills, and rocks in between will blow up its
token limit and fail.

Instead, you solve this the exact way CSS flexbox and Voronoi tessellation work: Zero-Void Partitioning + Relational Edges
(<WorldEdge>).

In this system, a canvas is never allowed to have "null" space. The moment two or more locations exist on a map, the engine
mathematically divides 100% of the space between them and uses Declarative Relationship Rules (accessible vs. inaccessible) to
synthesize the exact corridor or barrier along their shared border.

Here is how to architect 100% Biome Coverage & Relational Topology into your 2D-to-3D JSX spec.

1. The Three-Tier "Zero-Void" Coverage Law

To guarantee that not a single pixel of the world is ever untouched black space when you zoom out, the <World> container enforces three
automatic layers:

    1. Layer 0: The Base Canvas Fallback (baseBiome) Every <World> or <Region> requires a mandatory root baseBiome prop (e.g.,
       baseBiome="OCEAN_DEEP", "TEMPERATE_GRASSLAND", or "ARID_DESERT"). Even an empty file is 100% covered from second zero.

    2. Layer 1: Voronoi Biome Seeding (Automatic Territorial Expansion) When the AI places a location (<Region
       biome="PINE_HIGHLANDS" id="city_north" x="{200}" y="{150}"/> and <Region biome="COASTAL_PLAIN"
       id="port_south" x="{700}" y="{650}"/>), it doesn't even need to draw their outer polygon boundaries unless it wants to.

            The engine runs a weighted Voronoi partition (perturbed with 2D Simplex noise so the borders look organic, not like straight
            geometric lines).

            city_north's "PINE_HIGHLANDS" biome automatically expands outward until it collides with port_south's "COASTAL_PLAIN"
            biome! 100% of the map is now claimed.

    3. Layer 2: The Relational Boundary Synthesizer (<WorldEdge>) Wherever two Voronoi territories touch, there is a Shared Border
       Line (the perpendicular bisector between Location A and Location B). What happens on that border—and on the line connecting the
       two cities—is governed entirely by the <WorldEdge> relationship the AI declares.

2. Declarative Location Relationships (<WorldEdge>)

Instead of drawing mountains, canyons, rivers, and highways by hand across miles of map, the AI simply writes a <WorldEdge> JSX tag
between two locations.

<World id="continent_01" w={1000} d={1000} baseBiome="OCEAN_DEEP">

   {/* Two Major Locations — Their Biomes Automatically Expand to Fill the Map */}
   <Region id="iron_citadel" x={250} y={250} radius={80} biome="ALPINE_TUNDRA" />
   <Region id="sun_oasis"    x={750} y={300} radius={90} biome="RED_ROCK_DESERT" />
   <Region id="harbor_town" x={500} y={800} radius={100} biome="LUSH_VALLEY" />

   {/* RELATIONSHIP 1: INACCESSIBLE -> Synthesizes a Mountain Range Barrier between them! */}
   <WorldEdge
      from="iron_citadel"
      to="sun_oasis"
      access="INACCESSIBLE"
      barrier="MOUNTAIN_RANGE"
      meta={{
        peakElevationZ: 180.0,
        width: 120.0,
        snowLineZ: 110.0,
        scatterStickers: ["EXT_ROCK_SPIRE", "EXT_PINE_DEAD"]
      }}
   />

   {/* RELATIONSHIP 2: ACCESSIBLE -> Synthesizes a Winding Trade Highway & Biome Blend! */}
   <WorldEdge
      from="iron_citadel"
      to="harbor_town"
      access="ACCESSIBLE"
      corridor=" PAVED_HIGHWAY"
      meta={{
        width: 12.0,
        curveStyle: "switchback_gentle",
        maxSlopeDeg: 8,
        roadsideStickers: ["EXT_STREETLIGHT", "EXT_GUARDRAIL"]
      }}
   />

   {/* RELATIONSHIP 3: GATED / CONDITIONAL -> Inaccessible Canyon with a Single Bridge! */}
   <WorldEdge

     from="sun_oasis"
     to="harbor_town"
     access="CHOKEPOINT"
     barrier="DEEP_CANYON"
     corridor="SUSPENSION_BRIDGE"
     meta={{
       canyonDepthZ: -65.0,
       canyonWidth: 85.0,
       bridgeWidth: 10.0,
       chokepointId: "bridge_of_sighs"
     }}
   />

</World>

3. How the Engine Compiles access Rules into 2D & 3D Geometry

When the engine parses <WorldEdge>, it translates the relationship into concrete Splines, Heightmaps, and Scatter Rules
automatically:


                                                  What the 2D Engine Generates on the             What the 3D Hydration Compiler
  access Mode       barrier / corridor Enum       Shared Boundary                                 Builds

                                                                                                  Carves a flat-graded roadbed
                    DIRT_TRAIL,                   Generates an A* terrain-hugging <Spline>
                                                                                                  (maxSlopeDeg) through the 3D
                    PAVED_HIGHWAY, RAIL_LINE,     directly from Location A's exit portal to
  ACCESSIBLE                                                                                      terrain heightmap, extrudes road
                    FOREST_CLEARING,              Location B's entry portal. Smoothly blends
                                                                                                  textures, and populates roadside
                    VALLEY_PASS                   Biome A into Biome B across the border.
                                                                                                  foliage/stickers.

                    MOUNTAIN_RANGE,
                                                                                                  Displaces the 3D heightmap
                    DEEP_CANYON,                  Generates a thick Barrier Spine along the
                                                                                                  vertically (+180m for mountains,
                    OCEAN_STRAIT,                 Voronoi boundary perpendicular to the line
  INACCESSIBLE                                    between A and B. Marks the entire border as     -65m for canyons, -20m + water
                    RAGING_RIVER, LAVA_RIFT,
                                                                                                  plane for rivers/straits) and scatters
                    DENSE_THICKET,                impassable (cost = ∞) in the NavMesh.
                                                                                                  cliff/rock/tree meshes.
                    CLIFF_ESCARPMENT

                    Any barrier
                    (RAGING_RIVER,                Draws the full impassable barrier along the     Builds the full 3D
                    DEEP_CANYON,                  border between A and B, except at one           canyon/river/mountain wall, then
  CHOKEPOINT                                      specific crossing coordinate where it stamps    punches the 3D bridge or tunnel
                    MOUNTAIN_RANGE) + Any
  (The Hybrid!)                                   a playable <Frame id="chokepoint_..."/>         portal right through the barrier so all
                    corridor (STONE_BRIDGE,                                                       traffic between A and B is forced
                                                  (a bridge, tunnel, or mountain pass) that the
                    MOUNTAIN_TUNNEL,              AI can zoom into and decorate!                  through that exact coordinate.
                    FERRY_DOCK)


4. The "Untouched Space" Linter & Auto-Fill Rule

What if the AI creates iron_citadel and sun_oasis, and forgets to declare a <WorldEdge> between them?

    1. Default Adjacency Rule: Every adjacent pair of Voronoi cells on the map automatically gets an implicit access="UNDECLARED"
       edge.

    2. Visual Warning in the Perception Bundle: On the 2D macro snapshot, any undeclared border between two regions glows with a
       dashed magenta question-mark line (?──?──?), and the Contextual Manifest outputs:

        "unresolved_borders": [
          {
            "between": ["iron_citadel", "sun_oasis"],
            "distance_m": 502.4,
            "border_length_m": 640.0,
            "prompt": "Declare <WorldEdge from='iron_citadel' to='sun_oasis' access='ACCESSIBLE | INACCESSIBLE | CH
          }
        ]

    3. Zero-Effort Auto-Synthesis (If AI Doesn't Care): If the AI runs mapc autofill (or sets autoResolveBorders={true} on
       <World>), the engine checks the two biomes and picks a natural transition automatically (e.g., ALPINE_TUNDRA meeting
       RED_ROCK_DESERT auto-generates a CLIFF_ESCARPMENT slope; two GRASSLAND towns auto-generate a DIRT_TRAIL corridor).

5. Deterministic "Sticker Scatter" Inside Biomes (No Empty Flat Floors)

Even when the ground is painted green for "PINE_HIGHLANDS" or tan for "RED_ROCK_DESERT", a flat painted floor still looks empty in 3D
unless there are trees, boulders, bushes, and grass clumps.

      You never want the AI placing 4,000 <Sticker type="EXT_TREE_PINE"/> tags by hand.

      Instead, each Biome Enum carries a Procedural Scatter Profile (Poisson Disk Sampling with a deterministic seed):

            PINE_HIGHLANDS: Automatically scatters EXT_TREE_PINE (density: 0.08/m²), EXT_BOULDER_GRANITE (0.02/m²), and
            EXT_FERN (0.25/m²) across the cell—automatically carving out clearings around every <Building>, <Frame>, <Spline>
            road, and <Sticker> clearance halo!

            If the AI zooms into a specific 20m × 20m wilderness patch to build a campsite, those procedural trees become real, selectable
            <Sticker> nodes in that viewport so the AI can delete or move specific trees if it wants to.

locations automatically recalculates the Voronoi Biome Territories, carves Corridor Splines (Highways/Bridges) or raises Topological
Barriers (Mountains/Canyons/Rivers) along their shared borders, and leaves zero black void anywhere on the canvas:

How This Completes the Entire Macro-to-Micro Zoom Hierarchy

Look at how seamlessly an AI agent can now build a massive world from top to bottom in 4 moves:

    1. Continent Level (/world): Drops 3 <Region> seeds and 3 <WorldEdge> tags (ACCESSIBLE, INACCESSIBLE, CHOKEPOINT). 100%
       of the world terrain, biomes, mountains, canyons, rivers, scatter foliage, and inter-city highways are instantly generated—
       zero black void.

    2. Chokepoint or City Level (/world/bridge_of_sighs or /world/harbor_town): The AI routes into the generated bridge or city,
       where the highway spline and canyon edges are already pre-mounted as context borders, and lays out city blocks and <Building>
       shells.

    3. Building Multiplex Level (/world/harbor_town/inn_01/f1): The AI routes into Floor 1, places <Frame> rooms (fill = floor,
       stroke = wall, ceiling = lights) and <VerticalConnector> stairs (which auto-project onto Floor 2).

    4. Room Interior Level (/world/harbor_town/inn_01/f1/tavern): The AI stamps <Sticker> enums (FURN_TABLE,
       ACTOR_PERSON_SEATED) with automatic clearance halos and scale3d metadata ready for 3D hydration.
```

## 7. Relations: Affordance Sockets (Sitting On)

> **Nik's requirement (verbatim):** Oh and the ability to define relation (sitting on things)


**Plan (verbatim):**

```text
In 3D engines, "sitting on a chair" or "lying on a bed" is fundamentally different from stacking a lamp on a table
(stack="on_top"). If you put a person on_top of a chair, they end up standing on top of the backrest at Z = 0.95m instead of sitting
on the cushion at Z = 0.45m with their legs tucked under a desk!

To make this effortless for an LLM in 2D JSX, you introduce Affordance Sockets (sockets + dock / pose)—the exact pattern used in
The Sims ("Smart Objects") and Unreal Engine Mesh Sockets, translated into declarative React props.

1. Why sitting_on Needs "Affordance Sockets" Instead of Simple on_top
When a human or pet interacts with furniture—or when a prop docks into a specific slot—three things happen simultaneously that the AI
shouldn't have to calculate by hand:

    1. Sub-Surface Z-Elevation (seatZ vs. totalHeightZ): A dining chair is 0.95m tall overall, but the seat cushion (socket="seat") is
       at Z = 0.45m. A bed is 0.90m tall at the headboard, but the mattress (socket="sleep_left") is at Z = 0.55m.

    2. Automatic Facing / Orientation Lock: If a sofa is facing "E" (East), anyone sitting in socket="seat_1" must automatically inherit
       facing="E"—unless they are seated at a desk and explicitly lookAt="monitor_1".

    3. Collision Exemption + Kinematic Pose Selection: Normally, an actor (ACTOR_PERSON) and a chair (FURN_CHAIR) occupying the
       same (x, y) grid square would trigger a Collision Error in your linter. Declaring relation="sitting_on" tells the linter: "This
       overlap is a valid Docked State—disable collision between person_1 and chair_1, and switch person_1's 3D rig to
       pose="SEATED"."

2. How the AI Writes It in JSX (Two Clean Ways)

Pattern A: Direct Nesting (Child Inside the Furniture Sticker)

Just like putting an <li> inside a <ul>, the AI can drop an <Actor> or <Sticker> directly inside a piece of furniture and specify dock or
relation:

{/* A 3-Seat Sofa facing North toward a TV */}
<Sticker id="living_sofa" type="FURN_SOFA_3SEAT" x={4.0} y={5.0} facing="N">

   {/* Person 1 sits on the left cushion -> Auto-snaps to (x,y), Z=0.45m, facing="N", pose="SEATED" */}
   <Sticker
      id="npc_alice"
      type="ACTOR_PERSON"
      relation="sitting_on"
      socket="seat_left"
      meta={{ pose: "SEATED_RELAXED", lookAt: "tv_main" }}
   />

   {/* A cat curled up on the right cushion */}
   <Sticker
      id="pet_cat"
      type="ACTOR_CAT"
      relation="lying_on"
      socket="seat_right"
      meta={{ pose: "CURLED_SLEEP" }}
   />

  {/* A throw pillow resting against the center backrest */}
  <Sticker
     id="pillow_01"
     type="DECOR_PILLOW"
     relation="leaning_on"
     socket="seat_center"
  />
</Sticker>

Pattern B: Relational Reference by ID (When Entities Are Siblings)

If the AI prefers a flat list of actors at the bottom of the room file, or if an actor is interacting with two objects at once (e.g., sitting on a
chair while using / typing at a desk), it uses the relations prop—Notice how the AI doesn't even need to type x and y for the person
if they are docked to a socket!

<Sticker id="office_desk" type="FURN_DESK" x={3.0} y={2.0} facing="S" />

<Sticker
   id="office_chair"
   type="FURN_CHAIR_SWIVEL"
   x={3.0} y={1.4}
   facing="S"
   relations={[
      { type: "tucked_under", target: "office_desk", clearance: 0.15 }
   ]}
/>

{/* No (x, y) needed! Engine resolves position from office_chair#seat_0 */}
<Sticker
   id="worker_bob"
   type="ACTOR_PERSON"
   relations={[
      { type: "sitting_on", target: "office_chair", socket: "seat_0" },
      { type: "operating", target: "office_desk", handsOn: "surface_center" }
   ]}
/>

3. Pre-Baked Socket Registry (Built Into Your Sticker Enums)

Because your Stickers are already a strict Enum Registry, every furniture and structural Sticker comes with pre-defined 3D Affordance
Sockets out of the box:

                                                                    Socket Local (dx, dy, dz) &
  Sticker Enum             Built-in socket Names                                                             Allowed relation Types
                                                                    Normal

  FURN_CHAIR /                                                      seat_0: (0, 0, +0.45m), facing           sitting_on, standing_on,
                           seat_0, backrest
  FURN_STOOL                                                        parent.facing                            leaning_on

                           seat_left, seat_center,                  [-0.65, 0, +0.45m], [0, 0,               sitting_on, lying_on
  FURN_SOFA_3SEAT
                           seat_right, arm_left, arm_right          +0.45m], [+0.65, 0, +0.45m]              (spans 2–3 seats)

                           sleep_left, sleep_right,
                                                                    sleep_*: (±0.4, +0.2, +0.55m) |          lying_on, sitting_on,
  FURN_BED_QUEEN           edge_sit_left, edge_sit_right,
                                                                    under_bed: (0, 0, 0.0m)                  hidden_under
                           under_bed

                                                                    surface_*: (dx, dy, +0.75m) |
  FURN_DESK /              surface_center, surface_left,                                                     on_top_of, tucked_under,
                                                                    under_knee_well: (0, +0.2,
  FURN_TABLE               surface_right, under_knee_well                                                    leaning_against
                                                                    0.0m)

  PLUMBING_TOILET          seat_0, tank_top                         seat_0: (0, +0.1, +0.42m)                sitting_on, on_top_of

                                                                    basin_recline: (0, 0, +0.12m)            inside_of, lying_in,
  PLUMBING_BATHTUB         basin_recline, rim_sit
                                                                    inside tub cavity!                       sitting_on


Look at PLUMBING_BATHTUB (basin_recline): Because a bathtub is a hollow cavity, putting a person at stack="on_top" (Z = 0.60m)
would float them in the air above the rim! With socket="basin_recline" (Z = 0.12m), the 3D compiler places them inside the tub basin
automatically.

4. The Full Relational Verb Dictionary (8 Universal Spatial Bonds)

By standardizing on 8 relational verbs, your engine can calculate the exact 3D (X, Y, Z) coordinates, rotation quaternion, collision
masks, and character poses for almost any real-world scenario:

    1. sitting_on (target, socket): Snaps pelvis/base to socket.z (e.g., +0.45m), locks yaw rotation to socket.facing, sets actor
       pose to SEATED, and suppresses actor-target collision.

    2. lying_on / lying_in (target, socket): Snaps horizontal spine along the socket vector (e.g., bed mattress, sofa cushions, bathtub
       basin), sets pose to SUPINE / RECLINED.

    3. on_top_of (target, offset): Standard rigid surface stacking (child.z = target.z + target.heightZ). Used for lamps on
       desks, plates on tables, boxes on crates.

    4. inside_of / contained_in (target, slot): Places item inside an enclosure or cavity at the container's inner floor Z (e.g., clothes
       inside a closet, food inside a fridge, person inside an elevator car).

    5. tucked_under / underneath (target): Places object on the floor (Z = 0) within the XY footprint of a raised surface, verifying that
       child.seatOrClearanceZ < target.undersideClearanceZ (e.g., chair under desk, storage bin under bed).

    6. leaning_against / mounted_on (target, edge, elevationZ): Aligns object back-plane flush against a vertical surface normal
       (e.g., ladder or broom leaning against a wall, TV mounted on drywall).

    7. holding / carrying (target, hand="left|right|both"): Attaches a prop sticker (ITEM_COFFEE_CUP, ITEM_CLIPBOARD) directly
       to an actor's hand socket in 3D without cluttering the 2D floor grid.

    8. operating / interacting_with (target): Orientates an actor (standing or seated) toward an appliance's active clearance halo
       and links IK hand targets (e.g., standing at a stove, typing at a terminal, using a sink).

5. How the 2D Perception Bundle Shows "Sitting On" to the AI

When an AI inspects a room in 2D, how does it visually distinguish a person standing next to a chair vs. sitting on a chair?

      In the 2D SVG/PNG Snapshot: A docked actor is drawn snapped concentrically inside the seat cushion's icon with a nested link
      badge (@npc_alice [SEATED -> chair_1.seat_0 | Z:+0.45m]) and a green posture ring instead of a red collision warning.

      In the ASCII Grid: A standalone chair is c, a standing person is @, and a seated person on a chair renders as a combined token (©
      or [@]) with a legend entry: [@] = npc_alice (sitting_on: chair_1).

tucked_under, operating) across different furniture sockets automatically recalculates the 3D Elevation (Z), Orientation Quaternion,

Kinematic Pose, and Linter Collision State:

How This Ties Everything Together

With Affordance Sockets & Relational Docking (sitting_on, lying_on, tucked_under, operating), your 2D-to-3D engine now
handles every scale of spatial design with the exact same declarative JSX philosophy:

    1. Macro World (<World> + <Region> + <WorldEdge>): Zero-void Voronoi biomes with ACCESSIBLE, INACCESSIBLE, and
       CHOKEPOINT borders that automatically synthesize highways, bridges, mountain ranges, and canyons.

    2. Spatial Router (/world/bldg_01/f1): Buildings and multi-story floors act like web pages linked by <Portal stitchId="..."/>
       and <VerticalConnector> stairs/elevators with automatic ceiling cutouts and ghost floor alignment.

    3. FigJam Room Framing (<Frame> + <Spline>): fill = floor material, stroke = extruded 3D wall with auto-merged shared walls,
       and ceiling = roof + automatic 3D lighting grids.

    4. Stickers & Affordance Sockets (<Sticker> + relations): Pre-scaled 3D assets with clearance halos and built-in sockets
       (seat_0, sleep_left, surface_center) so characters and props can sit, lie down, tuck under desks, and interact without the AI
       ever computing 3D coordinates or bone rotations.
```

## 8. Pose Operators

> **Nik's requirement (verbatim):** So people assets should have pose operators showing how they interact this can be to other objects too and so on.


**Plan (verbatim):**

```text
Giving people and objects Declarative Pose Operators (<PoseOp> / effectors) bridges the gap between a static
architectural floorplan and an actual living scene.

Instead of treating a person as a rigid cylinder that just sits on one chair, an actor becomes a Multi-Effector Connector. A person can
have their pelvis docked to a swivel chair, their leftHand holding a coffee mug on the desk, their rightHand operating a mouse, and
their gaze locked onto another person across the room—and the exact same Pose Operator system works for articulated objects too
(a refrigerator door swung open 65°, a monitor arm angled toward a chair, or a crane arm holding a crate).

Here is how to architect Pose Operators & Multi-Target Effector Chains in your 2D-to-3D JSX spec.

1. The Core Concept: Actors & Articulated Props Have "Effector Channels"

Every <Actor> (or articulated <Sticker>) exposes 6 standard Effector Channels that can bind to other objects' sockets in the room:


  Effector Channel     What It Controls in 3D                            How It Renders in the 2D FigJam View

                       Primary anchor & base posture (STAND, SIT,
  root / pelvis                                                          The main circular/capsule icon of the person on the 2D grid.
                       LIE, CROUCH, LEAN, KNEEL)

  leftHand /           3D Inverse Kinematics (IK) reach targets          Thin vector "reach lines" extending from the person's shoulders
  rightHand            (TOUCH, GRASP, POINT, TYPE, CARRY)                to the target object's socket with a [L] or [R] hand badge.

                       Head/neck yaw & pitch look-at vector
  gaze / head                                                            A dotted sightline cone (◁) pointing at the target Sticker or Actor.
                       (LOOK_AT, READ, WATCH)

                       Foot placement (FLOOR, FOOTREST, PEDAL,
  feet                                                                   Small anchor ticks under the desk or on a footrest socket.
                       CROSSED)

  hinge / state (For   Object-to-object or self-articulation (OPEN_90,   Draws the swung door arc, extended drawer, or cable spline in
  Objects!)            TILTED, EXTENDED, PLUGGED_INTO)                   2D.


2. How the AI Writes Pose Operators in JSX

The AI doesn't write bone matrices or IK angles. It writes a <Pose> block (or poseOps prop) inside the Actor or Sticker that reads like
natural English + React props:

A. Person-to-Multi-Object Interaction (Sitting + Typing + Holding Coffee + Looking at Coworker)

<Actor id="dev_sarah" type="ACTOR_PERSON" role="engineer">
  <Pose
    base="SEATED_WORK"
    pelvis={{ relation: "sitting_on", target: "chair_exec#seat_0" }}
    leftHand={{ op: "GRASP", target: "mug_01#handle", liftZ: 0.08 }}
    rightHand={{ op: "OPERATE", target: "desk_main#mouse_pad" }}

     feet={{ op: "REST_ON", target: "desk_main#under_footrest" }}
     gaze={{ op: "LOOK_AT", target: "npc_manager#head" }}
  />
</Actor>

      Notice what happens automatically:

         1. dev_sarah doesn't need manual (x, y, z) coordinates—her pelvis snaps to chair_exec#seat_0 (Z = 0.45m).

         2. Because leftHand has op="GRASP" on mug_01#handle with liftZ: 0.08, the 3D compiler lifts mug_01 8cm off the desk
            and welds it to Sarah's left hand IK target!

         3. If mug_01 was placed 4 meters away on the other side of the room, the Spatial Linter immediately catches it: "Reach Error:
            dev_sarah.leftHand cannot GRASP mug_01 (distance 3.4m exceeds max arm reach 0.75m)."

B. Person-to-Person Interaction (Handshake, Handoff, Conversation, Carry)

Pose Operators can target another Actor's effectors to create coupled multi-character interactions:

<Actor id="guard_a" type="ACTOR_PERSON" x={4.0} y={4.0} facing="E">
  <Pose
     base="STAND_ALERT"
     rightHand={{ op: "HANDOFF_TO", target: "guard_b#leftHand", item: "keycard_01" }}
     gaze={{ op: "LOOK_AT", target: "guard_b#head" }}
  />
</Actor>

<Actor id="guard_b" type="ACTOR_PERSON" x={4.9} y={4.0} facing="W">
  <Pose
     base="STAND_RECEIVE"
     leftHand={{ op: "RECEIVE_FROM", target: "guard_a#rightHand" }}
     gaze={{ op: "LOOK_AT", target: "guard_a#head" }}
  />
</Actor>

      The Engine's "Handshake Solver": When two actors reference each other's hands (HANDOFF_TO / SHAKE_HANDS), the 3D compiler
      calculates the exact midpoint in 3D space between guard_a and guard_b at chest height (Z = 1.15m) and snaps both IK hand
      targets + keycard_01 to that shared point!

C. Object-to-Object Pose Operators (Articulated Furniture, Doors & Appliances)

You mentioned "this can be to other objects too and so on." Furniture and appliances aren't always static blocks—drawers pull out, fridge
doors swing open, laptop lids tilt, and cables/pipes connect machines:

{/* A Fridge with its door swung open 75 degrees while an Actor reaches inside! */}
<Sticker id="kitchen_fridge" type="KITCHEN_FRIDGE" x={1.0} y={0.5} facing="S">
  <Pose
     state="OPEN"
     articulation={{ part: "door_right", op: "SWING", angleDeg: 75 }}
  />
</Sticker>

{/* A Monitor Arm clamped to a Desk and aimed directly at the Chair's headrest */}
<Sticker id="monitor_arm_1" type="TECH_MONITOR_ARM" stack="on_top" target="desk_main#edge_north">
  <Pose
     state="EXTENDED"
     articulation={{ part: "screen_head", op: "AIM_AT", target: "chair_exec#headrest", pitchDeg: -10 }}
  />
</Sticker>

3. The "Reach & Sightline Envelope" Linter (2D Math That Prevents Impossible Poses)

How do you make sure the AI never writes a broken pose (like reaching through a solid drywall to grab a cup, or sitting in a chair 2 meters
away from the desk it's trying to type on)?

Your 2D Linter runs 3 fast geometric checks on every <Pose> operator and shows the result in the 2D Perception Bundle:

    1. Arm Reach Radius Check (r <= 0.75m Seated / 0.90m Leaning): Every leftHand / rightHand operator draws a vector from the
       Actor's shoulder socket (x, y, z) to the target socket.

            Distance3D ≤ 0.70m: Comfort Zone (elbows relaxed).
                         ​

            0.70m < Distance3D ≤ 0.90m: Auto-Lean Triggered (the 3D compiler automatically tilts the character's spine forward
                                    ​

            15°–25° to make the hand reach!).

            Distance3D > 0.90m: Lint Error ("Target out of reach by 0.45m—move chair closer or move prop within the green Reach
                         ​

            Halo.").

    2. Line-of-Sight / Wall Occlusion Raycast: If gaze={{ op: "LOOK_AT", target: "tv_1" }} or rightHand={{ op: "GRASP",
       target: "..." }} crosses a solid <Frame stroke="wall_drywall"/> segment, the linter rejects it ("Occluded by wall_north").

    3. Articulated Sweep Clearance: If kitchen_fridge has articulation={{ part: "door_right", angleDeg: 75 }}, its 2D
       clearance halo dynamically expands to match the 75° open door so the AI knows where the open door physically sits in the room!

4. Visual Shorthand on the 2D FigJam Board ("Pose Vectors")

In the 2D PNG and ASCII snapshots returned to the AI, Pose Operators are rendered as crisp architectural symbols so the AI can see
every interaction at a glance:

      Body Orientation & Spine Lean: Capsule icon with a nose indicator and a shoulder bar.

      Hand Effector Vectors (──o [L], ──o [R]): Cyan lines connecting the left/right shoulders to the exact object socket they are
      touching or holding.

      Gaze Cone (- - >): Amber dashed ray from the head to the lookAt target.

Reach, and Two-Person Object Handoff) and adjust the Target Distance / Spine Auto-Lean to see how 2D Pose JSX compiles into 3D
IK effectors, object articulations, and reach-envelope validation:

Complete Master Summary of Your Architecture So Far

Every piece of your design now works under one unified "Figma-meets-React" declarative law:

    1. Zero-Void World (<World> + <Region> + <WorldEdge>): 100% Voronoi biome coverage with ACCESSIBLE, INACCESSIBLE, and
       CHOKEPOINT borders that automatically synthesize highways, bridges, mountain ranges, and canyons.

    2. Spatial Page Router (/world/bldg_01/f1): Multi-level buildings act like linked web pages stitched horizontally by <Portal
       stitchId="..."/> and vertically by <VerticalConnector> stairs/elevators (with auto ceiling cutouts and ghost floor overlays).

    3. Frames & Splines (<Frame> + <Spline>): fill = floor material, stroke = extruded 3D wall with auto-merged shared walls, and
       ceiling = roof + automatic 3D lighting grids.

    4. Stickers & Affordance Sockets (<Sticker>): Pre-scaled 3D assets with clearance halos and built-in sockets (seat_0,
       sleep_left, surface_center, basin_recline).

    5. Pose Operators (<Pose>): Multi-effector IK and articulation chains (pelvis, leftHand, rightHand, gaze, feet, articulation)
       that let people sit, lean, grasp objects, hand items to each other, and open/operate articulated furniture with automatic 2D reach-
       envelope linting.
```

## 9. MCP + CLI Operation

> **Nik's requirement (verbatim):** And this will be operated as a MCP and also a CLI interaction, so any external touch can operate.


**Plan (verbatim):**

```text
To guarantee that any external agent—whether it is a native MCP client (Claude Desktop, Cursor, Gemini, ChatGPT via
remote SSE/Streamable HTTP) or a terminal/bash coding agent (Gemini CLI, Claude Code, Codex, Kimi, or a shell script)—can touch
and operate the map identically, you build a Single Stateless Core Engine (SpatialRuntime) with 1:1 Protocol Parity across MCP and
CLI.

The rule is simple: MCP is just a JSON-RPC wrapper around the exact same command dispatcher that the CLI runs.

Here is the spec for how the Dual MCP + CLI Transport Layer, Stateless Route Addressing, and Universal Perception Return
Payload work together so any agent can pick up the board and build immediately.

1. The "Stateless Route" Rule (Why Any Agent Can Jump In Mid-Build)
If Agent A (say, Claude over MCP) builds a city street, and Agent B (say, Gemini CLI or Codex in bash) jumps in 10 seconds later to
furnish Floor 2 of the hotel, Agent B shouldn't fail because it doesn't share Agent A's in-memory session state.

      Every command takes an explicit route (or defaults to the workspace's active cursor in .spatial/state.json).

      Because the canonical source of truth is the on-disk .spatial.jsx route tree (plus a lightweight lock/transaction log), two agents
      can even work on two different floors of the same building in parallel without overwriting each other!

2. The 1:1 Command Matrix (MCP Tool ↔ CLI Subcommand)

Every operation is exposed as 8 core verbs. Whether an agent calls the MCP tool spatial_apply or executes npx spx apply in a
terminal, the arguments, validation, and return bundle are identical:


                                             CLI
  Operation        MCP Tool Name             Command        Key Arguments                          What It Does & Returns
                                             (spx)

                                                            route (/world/hotel/f2),               Mounts the target page/floor, renders the
  1. Navigate /                              spx route                                             2D snapshot + ASCII grid + active
                   spatial_route                            window ([x,y,w,d]),
  Zoom                                       <path>                                                stickers, and returns the Perception
                                                            ghostLevel (1)                         Bundle.

                                                                                                   Parses the JSX snippet (<Frame>,
                                             spx apply
  2. Write /                                                route, jsx (or --file), mode           <Spline>, <Sticker>, <Pose>), merges
  Mutate JSX       spatial_apply             <path> --
                                                            (merge | replace)                      by id, runs the spatial linter, and returns
                                             jsx '...'
                                                                                                   the updated Perception Bundle.

                                                                                                   Sets the <WorldEdge> relationship
                                                            access (ACCESSIBLE |
  3. World /                                 spx edge                                              between two regions, recalculates the
  Biome Edge       spatial_edge                             INACCESSIBLE | CHOKEPOINT),
                                             <from> <to>                                           Voronoi border & spline/mountain barrier,
                                                            barrier, corridor                      and verifies 100% biome coverage.

                                                                                                   Generates the multi-floor directory pages,
  4. Home /                                  spx            type (home | multiplex), floors
                                                                                                   exterior shell portals, and shared
  Multiplex        spatial_scaffold          scaffold       ([-1,1,2]), footprint ([w,d]),
  Scaffold                                                                                         <VerticalConnector> stair/elevator
                                             <path>         rooms
                                                                                                   shafts in one shot.

                                                                                                   Quick shorthand for agents that want to
                                                            type (PLUMBING_TOILET,
  5. Sticker &                               spx stamp                                             drop or move a single sticker, dock an
                   spatial_stamp                            ACTOR_PERSON), x, y, snap,
  Pose Stamp                                 <path>                                                actor (sitting_on), or apply a <Pose>
                                                            pose                                   without writing raw JSX.

                                             spx rm                                                Removes elements cleanly, updates any
  6. Delete                                                 route, ids (["wall_2",
                   spatial_rm                <path>                                                dependent sockets/relations, and returns
  Nodes                                                     "mug_1"])
                                             <ids...>                                              the refreshed Perception Bundle.

                                                                                                   Computes cross-page, multi-floor 2D/3D
  7. Path &                                  spx path       from (/world#spawn), to                A* navigation through stitched portals
                   spatial_path
  Reachability                               <from> <to>    (/world/hotel/f2#bed_1)                and stairs; flags any blocked doors or
                                                                                                   broken stair links.

                                                            format (threejs_json | gltf |          Runs the deterministic 2D-to-3D compiler
  8. Hydrate to                              spx hydrate                                           (extruding walls, ceilings, lights, sockets,
                   spatial_hydrate                          usd | svg_blueprint), greybox
  3D / Export                                [target]                                              IK poses, and Voronoi terrain) into a
                                                            (bool)                                 ready-to-render 3D scene package.


3. How the "Perception Bundle" Adapts to MCP vs. CLI Agents
Different external agents have different sensory capabilities:

      Multimodal MCP Agents (Claude, Gemini, ChatGPT, Cursor): Can directly view Base64 PNG images returned inside the MCP
      tool response array alongside text.

      Text-Only or Fast Bash CLI Agents: Need clean stdout text (or a local PNG file path they can optionally inspect) without drowning
      in Base64 strings in the terminal.

Your engine solves this automatically in the transport adapter:

A. What an MCP Agent Receives (Native Multimodal Array)

When an MCP client calls any spatial_* tool, the server returns a standard MCP multi-content array:

{
    "content": [
      {
        "type": "image",
        "mimeType": "image/png",
        "data": "<base64_clean_pixel_topdown_schematic_with_grid_and_pose_vectors>"
      },
      {
        "type": "text",
        "text": "=== ROUTE: /world/plaza_hotel/f1 (24m x 18m | Level 1) ===\n[ASCII Grid + Scoped JSX + Linter Wa
      }
    ]
}

B. What a CLI Agent Receives in Terminal (spx route /world/plaza_hotel/f1)

When a CLI agent runs a command in bash, dumping raw Base64 to stdout would ruin its context window. Instead, the CLI writes the
crisp PNG to .spatial/snapshots/plaza_hotel_f1.png and prints a structured, token-compact terminal readout (or --json if
requested):

$ spx apply /world/plaza_hotel/f1/office --jsx '<Actor id="dev_1" type="ACTOR_PERSON"><Pose base="SEATED_WORK"

[SPX OK] Route: /world/plaza_hotel/f1/office (6.0m x 5.0m | Floor: hardwood_oak | Wall: wall_drywall 2.8m)
[SNAPSHOT] Saved 2D schematic -> .spatial/snapshots/office_latest.png (600x500px, 1px = 0.01m)

=== 1. PIXEL-TEXTUAL SHORTHAND (0.5m Grid) ===
     0.0 1.0 2.0 3.0 4.0 5.0 6.0
0.0 ╔═══════════════+═══════════════╗    Legend:
0.5 ║ .    .   .     . .   .   .   . ║   ╔═╗ = wall_drywall (H:2.8m)
1.0 ║ .    ┌───────────┐   .   .   . ║   +   = DOOR_HINGED (clear)
1.5 ║ .    │ desk_1    │   .   .   . ║   [@] = dev_1 (SEATED -> chair_1#seat_0)
2.0 ║ .    └─────┬─────┘   .   .   . ║   ─o = rightHand -> desk_1#mouse_pad (0.52m OK)
2.5 ║ .    .     [@]   .   .   .   . ║
3.0 ╚═══════════════════════════════╝

=== 2. SCOPED JSX STATE ===
<Frame id="office" x={0} y={0} w={6} d={5} fill="hardwood_oak" stroke="wall_drywall">
  <Sticker id="desk_1" type="FURN_DESK" x={1.5} y={1.0} facing="S" />
  <Sticker id="chair_1" type="FURN_CHAIR_SWIVEL" x={2.2} y={2.2} facing="N" relations={[{type:"tucked_under", t
  <Actor id="dev_1" type="ACTOR_PERSON">
    <Pose base="SEATED_WORK" pelvis={{relation:"sitting_on", target:"chair_1#seat_0"}} rightHand={{op:"OPERATE"
  </Actor>
</Frame>

=== 3. SPATIAL LINTER & TELEMETRY ===
• Collisions: 0 Errors | Clearances: All valid | Reach Envelope: dev_1.rightHand = 0.52m (<= 0.70m Comfort)
• Coverage: 100% | Area: 30.0 m² (18% occupied) | Reachable from /world: YES (via hotel_main_entry)
• Open Sockets in Scope: ["desk_1#surface_left", "desk_1#surface_right", "desk_1#under_footrest"]


Router & Linter, the 4-Part Perception Generator, and the Downstream 3D Hydration Compiler pass data through a single unified
state tree:

5. Bonus: "Live Spectator UI" Mode for You While Agents Work

Because both the MCP server and the CLI binary read and write to the same .spatial/ project directory, you can run spx dev (or open
the MCP App UI view) in your browser on localhost:3000:

      Whenever any agent—whether it's Claude over MCP or a bash script running spx apply—touches a file, a WebSocket event fires.

      Your browser Figma board pans and zooms in real time to whichever route the agent is currently editing (or lets you freely browse
      Floor 1 while the agent works on Floor 2), and you can toggle between the 2D FigJam Schematic and the Live 3D Greybox
      Preview with one keystroke (Spacebar).
```

## 10. Animation + Speed/Efficiency/Fidelity/Coverage/Operation Upgrades

> **Nik's requirement (verbatim):** Before you do the spec, is there any gaps or any other suggestions that you have for this in terms of speed, efficiency, fidelity, coverage, and operation? Because also we would like to add the ability to animate as well. Actually, we want the ability to animate right off the bat.


**Plan (verbatim):**

```text
Adding Animation right off the bat is actually the ultimate validation of your 2D FigJam-to-3D architecture. Why? Because
LLMs fail miserably when asked to write 60fps 3D quaternion keyframe curves, but they are brilliant at writing declarative state
transitions, motion splines, and stage directions (just like Framer Motion in React or CSS @keyframes).

If you treat Time (T ) the exact same way you treated Elevation (Z )—as declarative JSX metadata attached to 2D shapes, sockets, and
paths—the AI can choreograph complex multi-character, multi-floor, and camera animations right on the 2D board.

Here is the complete breakdown of (A) how to build First-Class Animation into the 2D JSX Engine, followed by (B) the 5 high-impact
gaps across Speed, Efficiency, Fidelity, Coverage, and Operation we should lock in before generating your Master Spec.

Part 1: First-Class 2D-to-3D Animation (<Sequence> & <Track> Choreography)

Instead of asking the AI to specify (x, y, z) at t = 0.0s, 0.1s, 0.2s..., you give it Declarative Beat Clips (<Act> / <Track>) that
bind directly to the Affordance Sockets, Portals, and Pose Operators you already created!

1. The 4 Animation Primitives in JSX

An animation inside any scope is just a <Timeline> block with <Track> or <Cue> tags that reference element IDs and sockets:

<Timeline id="scene_heist_entry" duration={12.0} fps={30} loop={false}>

   {/* 1. LOCOMOTION TRACK: AI only names the start/end sockets! Engine A* paths & walks it */}
   <Track target="guard_a" start={0.0} end={5.5} action="WALK_PATH">
     <Waypoints from="office_chair#seat_0" via={["door_office"]} to="kitchen_fridge#front_halo" />
     <Gaze lockTo="mug_01" />
   </Track>

   {/* 2. COUPLED OBJECT + POSE INTERACTION: Open Fridge at t=5.5s -> Grab Item at t=6.2s */}
   <Track target="kitchen_fridge" start={5.5} end={6.5} action="ARTICULATE">
     <Keyframe part="door_right" fromAngle={0} toAngle={75} easing="easeOutCubic" />
   </Track>

   <Track target="guard_a" start={5.5} end={7.5} action="POSE_TRANSITION">
     <Pose
       base="STAND_LEAN"
       leftHand={{ op: "HOLD_OPEN", target: "kitchen_fridge#door_handle" }}
       rightHand={{ op: "GRASP", target: "milk_carton#body", attachToHandAt: 6.8 }}
     />
   </Track>

   {/* 3. CAMERA DOLLY & CUT TRACK: 2D Spline = 3D Camera Rail! */}
   <CameraTrack id="cam_shot_1" start={0.0} end={7.5} mode="DOLLY_SPLINE">
     <Rail splineId="cam_rail_hallway" elevationZ={1.65} />
     <LookAt target="guard_a#head" damping={0.15} />
   </CameraTrack>

</Timeline>

2. How the AI "Sees" Animation on a Static 2D Image (Motion Trails + Flipbook Strip)

How does an LLM verify an animation if the MCP/CLI tool returns a 2D snapshot?

    1. Vector Motion Trails ("Ghost Breadcrumbs"): On the main 2D PNG schematic, any animated actor or camera draws a dotted
       trajectory curve with timestamp ticks (t=0s ●───► t=2s ●───► t=5.5s ●) and ghosted pose silhouettes at keyframe beats.

    2. 4-Beat Contact Sheet (spx preview-anim): When the AI modifies a <Timeline>, the Perception Bundle can return a 2×2 Contact
       Sheet Image (t=0%, t=33%, t=66%, t=100%)—in either 2D schematic or 3D greybox camera view—so the AI sees the entire action
       arc in a single image token!

    3. Dynamic Collision Linter (4D Space-Time Check): The linter steps through t = 0..duration at 0.25s intervals. If two walking
       actors collide in a narrow doorway at t = 3.2s, or if an actor tries to walk through a door before its OPEN track triggers, the linter
       flags: "Temporal Collision at t=3.2s: guard_a hits closed door_office (opens at t=4.0s)."

Part 2: The 5 High-Impact Upgrades (Speed, Efficiency, Fidelity, Coverage & Operation)

Before we write the Master Spec, here are the 5 operational bottlenecks that usually slow down MCP/CLI spatial engines—and how to
solve each one cleanly:

1. SPEED: Batch Macro Operations & Dirty-Tile Sub-Rendering

      The Gap: If an AI has to make 15 separate MCP round-trips to build 4 rooms, 6 doors, and 10 stickers, latency balloons to 45+
      seconds just waiting on LLM turns.

      The Fix (spatial_batch + Sub-10ms Incremental SVG Caching):

            Multi-Route Batching: Allow spatial_apply (and spx apply) to accept a <Batch> wrapper containing edits across multiple
            routes + a <Timeline> in a single tool call.

            Dirty-Node Caching: Only re-compute Voronoi borders or A* navmeshes when a wall, portal, or region seed actually moves.
            Sticker edits re-render in less than 5 milliseconds.

2. EFFICIENCY: Token-Budget Delta Mode (--diff & Progressive Disclosure)

      The Gap: Returning the full ASCII grid, full JSX tree, full PNG, and 80-item Sticker catalog on every tiny edit wastes thousands of
      tokens.

      The Fix (Adaptive Perception Verbosity):

            verbosity="full" (Default on spatial_route zoom/navigation): Returns full PNG + full ASCII + full JSX + available
            Sticker catalog for that room type.

            verbosity="delta" (Default on spatial_apply / spatial_stamp mutations): Returns the updated cropped PNG around
            the changed area, a compact JSX Diff, and only changed linter/telemetry statuses—cutting token usage by 75% during rapid
            furnishing loops!

3. FIDELITY: Sub-Grid Local Snapping vs. Free-Angle Rotation

      The Gap: Pure integer grids look blocky and robotic (every chair at 0°/90°/180°/270°), while pure floating-point coordinates cause
      AI hallucinations (x=3.14159).

      The Fix (Dual Coordinate Mode: 0.25m Architectural Grid + Relational Local Offsets):

            Structural <Frame> walls snap to clean 0.25m increments.

            Stickers and Actors docked via relations or <Pose> can use semantic micro-modifiers (angleOffsetDeg: 15, jitter:
            "natural") so a dining room has slightly angled chairs and organic clutter without the AI doing trigonometry.

4. COVERAGE: The "Horizon Skirt" & Exterior Skybox/Atmosphere Envelope

      The Gap: Even with 100% Voronoi biome coverage on the <World> map, when a 3D camera looks horizontally out a 2nd-floor
      window or down a street, what is beyond the edge of the 1000m × 1000m map? And what is the lighting/weather state?

      The Fix (<Environment> Tag on <World>):

            Every <World> includes an <Environment 4}} NW"," fogDensity="{0.02}" horizon="INFINITE_OCEAN |
            DISTANT_PEAKS" sky="SUNSET_CLEAR" speed: wind="{{dir:"/>.

            The 3D compiler automatically wraps the outer boundary of the map in a procedural Horizon Skirt matching baseBiome and
            drives animated foliage sway + sky lighting during <Timeline> playback!

5. OPERATION: Transactional Snapshots (undo / checkpoint / fork) & Touch-to-Freeze Locks

      The Gap: What if you manually tweak a room in the web UI (or love how Floor 1 looks) and then tell an AI agent "Add an animation
      and remodel Floor 2"—and the clumsy agent accidentally overwrites Floor 1?

      The Fix (locked={true} / "Touch-to-Freeze" + Built-in State Checkpoints):

            Touch-to-Freeze (locked={true}): Any <Frame>, <Sticker>, or <Floor> you touch in the UI (or lock via CLI spx lock
            /world/hotel/f1) becomes read-only to the AI's structural mutations (the AI can route actors through it or dock poses to
            its sockets, but cannot delete or move locked walls/furniture).

            Instant Checkpoints (spx snapshot / spx rollback): Every MCP/CLI mutation automatically commits an in-memory/disk
            ring-buffer revision (rev_01, rev_02) so any agent—or you—can roll back a bad edit in 1 millisecond.

the 2D FigJam board drives A Actor Locomotion*, Timed Door/Fridge Articulation, IK Hand Grasp Transitions, and a 3D Camera
Dolly Spline simultaneously:

Complete Architectural Checklist Before Spec Generation

With Animation (<Timeline>, <Track>, <CameraTrack>, and 4D Temporal Linting) plus the 5
Speed/Efficiency/Fidelity/Coverage/Operation upgrades, your engine now covers:

    1. Zero-Void World & Biomes (<World>, <Region>, <WorldEdge>, <Environment>): 100% Voronoi coverage, procedural horizon
       skirt, and ACCESSIBLE / INACCESSIBLE / CHOKEPOINT border synthesis.

    2. Spatial Page Router (/world/bldg/f1): Next.js-style page files stitched horizontally via <Portal stitchId> and vertically via
       <VerticalConnector> stairs/elevators with ghost onion-skinning.

    3. Frames, Splines & Stickers (<Frame>, <Spline>, <Sticker>): fill = floor, stroke = auto-merged 3D walls, ceiling = roofs +
       auto-lighting, clearance halos, and CUSTOM sticker escape hatches.

    4. Affordance Sockets & Pose Operators (<Pose>): Multi-effector IK chains (pelvis, leftHand, rightHand, gaze, feet,
       articulation) for sitting, lying down, grasping objects, handoffs, and opening appliances.

    5. First-Class Animation (<Timeline>, <Track>, <CameraTrack>): Socket-to-socket A* walk tracks, synchronized object articulation,
       camera dolly splines, 2D motion trails, 4-beat contact sheets, and 4D temporal collision linting.

    6. Dual MCP + CLI Parity (spx): Batch execution, delta-token perception mode, touch-to-freeze locked nodes, and instant rollback
       checkpoints.
```

## 11. Vocabulary Lock: Scope / Route / Pathing

> **Nik's requirement (verbatim):** Okay, great. And then what about pathing and separating that from traveling? I'm not entirely sure because there's paths, which are these streets, walkways, paths, dirt paths, but there's also pathing in terms of traveling, and we don't necessarily want to have those confused or at least enforced on the other one. So I almost don't even want to call routes. We'll call path in terms of streets, sidewalks, and everything called routes. That way, even hallways are routes. That way, it doesn't imply that that is to be used for animation. And then we can use pathing for animation only, so it's very clear and non-confusing on touch.


**Plan (verbatim):**

```text
This is a critical vocabulary lock. In LLM prompt engineering, naming collisions are the #1 reason agents call the wrong tool
or confuse static geometry with runtime animation.

If you use the word "route" for URL page zooming, "path" for dirt trails, and "pathing" for character walking, the AI's weights will constantly
bleed those three concepts together.

By locking down Three Strictly Disjoint Nouns across your JSX tags, MCP tools, and CLI flags, an agent will never confuse Zooming
into a Building, Painting a Street/Hallway, and Animating a Character Walking:

1. The Disjoint Vocabulary Law (3 Words, 3 Separate Jobs)

                              Canonical
  Domain Concept                             JSX Component                  MCP / CLI Verb             What It Means (100% Exclusive)
                              Term

                                                                                                       Which "Figma Page / Component
  1. Viewport / Page          Scope                                                                    Level" the AI is currently viewing or
                                             <Scope                         spx scope <target>
  Hierarchy (Zooming          (never
                                             id="plaza_hotel/f1">           (spatial_scope)            editing (world > plaza_hotel >
  into a building or floor)   "route")
                                                                                                       f1 > lobby).

                                                                                                       Static physical ground/floor
  2. Physical Transit
                              Route                                                                    infrastructure built for circulation—
  Surfaces (Streets,                         <Route "HALLWAY" |             spx route-draw (or
                              (never                                                                   asphalt streets, sidewalks, dirt roads,
  sidewalks, dirt trails,                    type="STREET">                 inside spx apply)
                              "path")                                                                  bridges, and interior building
  hallways)
                                                                                                       hallways.

  3. Dynamic Movement                                                                                  Time-based animation trajectories
  & Motion (Characters        Pathing        <Pathing                       spx pathing                (T )—how a character, vehicle, or
                              (never
  walking, driving,                          actor="npc_1">                 (spatial_pathing)          camera actually travels through the
  camera motion)              "route")
                                                                                                       world during a <Timeline>.


2. Why Calling Physical Streets & Hallways <Route> Is Genius

When you unify outdoor streets/sidewalks/trails and indoor hallways/corridors under the single concept of <Route>, two awesome
architectural things happen:

    1. Indoor & Outdoor Circulation Become the Same Concept:

            Outdoors on /world, <Route kind="ASPHALT_STREET"/>, <Route kind="SIDEWALK"/>, and <Route
            kind="DIRT_TRAIL"/> are spline/strip surfaces painted on the ground.

            Indoors on /plaza_hotel/f2, <Route fill="carpet_runner" kind="INTERIOR_HALLWAY" stroke="wall_drywall"/>
            is the central corridor connecting the bedrooms and the stairs!

            Even if there is zero animation in the scene, <Route> defines the physical arteries of the map and tells the static linter: "Every
            <Frame> room must connect to a <Route> (hallway/street) or an adjacent accessible room."

    2. <Route> Does NOT Force <Pathing> (And <Pathing> Does NOT Force <Route>): They are completely independent layers,
       connected only by a Soft Preference Weight (Cost Multiplier) when the AI chooses to use it:

{/* 1. STATIC INFRASTRUCTURE: A Street & Sidewalk Route on the Map (No Animation Implied!) */}
<Route
   id="elm_street"
   kind="ASPHALT_STREET_2LANE"
   points={[[0, 20], [50, 20], [80, 35]]}
   width={8.0}
   sidewalks={{ side: "both", width: 1.5, fill: "concrete_paver" }}
/>

{/* 2. DYNAMIC ANIMATION: Three Different Pathing Modes in <Timeline> */}
<Timeline id="chase_scene" duration={10.0}>

   {/* Mode A: "prefer_routes" (Default Pedestrian) -> Walks on the sidewalk/hallway Routes */}
   <Pathing
      id="walk_citizen"
      target="npc_citizen"
      start={0.0} end={8.0}
      mode="PREFER_ROUTES"      // Uses sidewalks & hallways naturally (navCost = 0.3x)
      from="home_01#front_door"
      to="coffee_shop#entry"
   />

   {/* Mode B: "strict_routes" (Vehicles / Trains / Patrols) -> Locked strictly to the Route lane */}
   <Pathing
      id="drive_sedan"
      target="car_sedan_01"
      start={0.0} end={6.0}
      mode="STRICT_ROUTE"       // Must stay inside elm_street's right lane!
      routeId="elm_street"
      lane="right_forward"
   />

   {/* Mode C: "freeform / off_route" (Cut across grass, jump fence, ignore streets!) */}
   <Pathing
      id="sprint_rogue"
      target="npc_thief"
      start={1.0} end={7.0}
      mode="OFF_ROUTE_DIRECT"    // Ignores Routes completely! Runs straight across the lawn & mud
      waypoints={[[12, 8], [30, 18], [45, 28]]}
      avoid={["physical_walls", "deep_water"]}
   />

</Timeline>

3. Look How Clean This Separation Is on Touch:

      If the user/AI says: "Add a dirt road from the cabin to the lake and a hallway on Floor 2" → It touches only <Route> (Static 2D/3D
      floor & terrain geometry). Zero animation timeline is created or touched.

      If the user/AI says: "Have the guard walk from the desk, cut straight across the grass lawn (ignoring the sidewalk), and climb the
      stairs" → It touches only <Pathing> inside <Timeline>. It doesn't have to draw a fake road across the grass just to make
      someone walk there!

      If the user/AI says: "Zoom into the second floor of the hotel" → It calls spx scope /world/plaza_hotel/f2. The word route is
      never used for camera/viewport zooming, so there is zero ambiguity.

Hallways) independently from the Dynamic <Pathing> Layer, and switch an actor's <Pathing mode="..."> between PREFER_ROUTES,
STRICT_ROUTE, and OFF_ROUTE_DIRECT (cutting straight across the grass and rooms without needing a route):

Final Unified Nomenclature Table (Locked for the Master Spec)

With this change, every single term in your engine has one job and zero overlap:

    1. <Scope> (spx scope): Navigating/zooming the hierarchy (world → building → floor → room).

    2. <World> / <Region> / <WorldEdge> (spx edge): Macro 100% Voronoi biome coverage and inter-location relationships
       (ACCESSIBLE, INACCESSIBLE, CHOKEPOINT).

    3. <Route> (spx apply): Physical circulation surfaces—outdoor streets, sidewalks, dirt roads, bridges, and indoor hallways/corridors.

    4. <Frame> (spx apply): Bounded spaces where fill = floor material, stroke = 3D extruded wall/barrier, and ceiling = roof + auto-
       lighting.

    5. <Sticker> (spx stamp): Enum-typed 2D icons with clearance halos, pre-baked scale3d/shape3d metadata, and Affordance
       Sockets (seat_0, sleep_left, surface_center).

    6. <Pose> (spx stamp / spx apply): Static or keyframed multi-effector IK & articulation bindings (sitting_on, lying_on,
       leftHand="GRASP", rightHand="OPERATE", gaze="LOOK_AT", articulation="SWING").

    7. <Timeline> & <Pathing> (spx pathing): Time-based animation choreography (T )—character locomotion (PREFER_ROUTES,
       STRICT_ROUTE, OFF_ROUTE_DIRECT), timed pose transitions, and <CameraTrack> splines.
```

## 12. Zoning & PCG

> **Nik's requirement (verbatim):** Lastly, I think we need to do zoning so we can also have a PCG in the 3D side based off of zoning. That is also something that can be in the relational aspect between two large areas, but the zoning will allow us to have an whole section declared. Basically, what is this frame or the scope of this frame as in the zoomed cutout area that it's operating in, and then to declare a zone on it or put in and draw in zones by boxing or circling things. So just simple one-pixel out one-pixel outline preset, zero fill shapes called zones, and then it just has metadata for that so we can do separations like agriculture, city, residential, and then desert or even do biomes and stuff in the same sense so it can cover a larger area quickly by zooming out and doing zoning. And then I think that's kind of good actually. Zoning, so yeah, that's a pretty wide range and I'm sure there's some I missed too.


**Plan (verbatim):**

```text
Adding 1-Pixel Zero-Fill <Zone> Overlays as a declarative trigger for 3D Procedural Content Generation (PCG) completes
the entire macro-to-micro workflow.

Think of <Zone> like the SimCity / Cities: Skylines Zoning Marquee Tool combined with Unreal Engine 5's PCG Volume. When an AI
zooms out to a 1000m × 1000m map—or even inside a 50m × 50m floorplan—it shouldn't have to manually place 80 row-houses, 400
rows of corn, or 30 office cubicles. Instead, it draws a 1-pixel outline, zero-fill shape (shape="box" | "circle" | "polygon"), tags it
with a zoneType ("AGRICULTURE_CROP", "CITY_DOWNTOWN", "RESIDENTIAL_SUBURB", "BIOME_DESERT_DUNES"), and the 3D PCG
compiler populates the interior automatically—while respecting any explicit <Frame>, <Route>, or <Sticker> placed inside it!

Here is how <Zone> works across every scale of your engine, including the categories you might not have thought of yet.

1. The Visual & Structural Law of <Zone>

Unlike a <Frame> (which paints a physical floor fill and extrudes a physical 3D wall stroke), a <Zone> has zero physical collision on
its border.

      In the 2D FigJam Snapshot: It renders as a crisp 1-pixel colored dashed/solid outline with 0% interior fill and a clean corner
      pill tag ([ZONE: AGRICULTURE | Seed: 42]) so it never obscures the roads, buildings, or stickers underneath it.

      In the 3D PCG Compiler: It acts as a Bounding Volume + Rule Grammar that tells the 3D engine how to procedurally populate
      any unclaimed space inside that boundary.

<Scope id="valley_sector_01" w={800} d={600} baseBiome="TEMPERATE_GRASSLAND">

   {/* 1. Box Zone: High-Density City Core (PCG spawns grid streets, sidewalks & multi-story shells) */}
   <Zone
     id="zone_downtown"
     shape="box"
     x={100} y={100} w={250} d={200}
     zoneType="URBAN_COMMERCIAL_CORE"
     pcg={{

       seed: 104,
       lotSize: [24, 18],
       heightRangeZ: [12.0, 45.0],
       autoSubdivideRoutes: "GRID_ASPHALT_2LANE",
       density: 0.85
     }}
   />

   {/* 2. Circle Zone: Desert Oasis Biome Override */}
   <Zone
      id="zone_oasis_pocket"
      shape="circle"
      x={600} y={400} r={110}
      zoneType="BIOME_PALM_OASIS"
      pcg={{
        falloffBlend: 25.0,     // 25m smooth transition ring into surrounding grassland/desert!
        moisture: 0.9,
        scatter: ["EXT_PALM_TREE", "EXT_REED_CLUMP"]
      }}
   />

   {/* 3. Relational Zone Buffer: Agriculture Zone automatically hugging the East side of Downtown */}
   <Zone
      id="zone_farmland_east"
      shape="box"
      x={360} y={100} w={180} d={200}
      zoneType="AGRICULTURE_FARMLAND"
      relations={[
        { type: "buffers_between", from: "zone_downtown", to: "zone_oasis_pocket", transition: "FENCE_WOOD_RURAL"
      ]}
      pcg={{
        cropPattern: "FURROW_ROWS_NS",
        subPlots: 6,
        spawnStructures: ["BARN_RED", "SILO_GRAIN", "WINDMILL"]
      }}
   />

</Scope>

2. The "Explicit Beats PCG" Exclusion Law (Hero Overrides)
This is the most important rule for making PCG and manual AI design work together seamlessly:

        Rule: Any explicit <Frame>, <Building>, <Route>, or <Sticker> that the AI places inside a <Zone> automatically stamps a PCG
        Exclusion Mask (Frozen Claim) around its footprint + clearance halo.

        Example: The AI draws <Zone zoneType="RESIDENTIAL_SUBURB"/> over a huge 400m × 400m neighborhood. The PCG compiler
        automatically fills the zone with 40 procedural suburban houses and driveways. Then, the AI drops one explicit hero house
        (<Building id="hero_detective_house" x="{180}" y="{210}"/>) in the middle of that zone and zooms into it to design its
        interior floorplan and animations. The PCG engine automatically yields that lot to hero_detective_house while keeping the other
        39 procedural houses around it!

3. The Expanded Zoning Dictionary (Including the Hidden Gems You Might Have Missed)

Beyond City, Residential, Agriculture, and Desert/Biomes, you can use the exact same 1-pixel <Zone> primitive at both Macro
(World/City) and Micro (Building/Room) scales:


                   <Zone>                                                         What the 3D PCG Compiler Generates
  Scale                              Enum Examples (zoneType="...")
                   Category                                                       Automatically

                                     BIOME_DESERT_DUNES,
                                                                                  Overrides terrain shader, heightmap
  Macro            1. Ecological /   BIOME_PINE_FOREST,                           roughness/dunes, and scatters biome-specific trees,
  (World)          Biome Zones       BIOME_SWAMP_MANGROVE,                        rocks, and foliage with smooth falloffBlend edges.
                                     BIOME_VOLCANIC_ASH, BIOME_ALPINE_SNOW

  Macro            2. Urban &        URBAN_DOWNTOWN_HIGHRISE,                     Subdivides into blocks/lots, spawns procedural
  (World/City)     Civic Districts   RESIDENTIAL_SUBURB, RESIDENTIAL_SLUM,        <Route> streets/alleys, streetlights, parked cars, and
                                                                                  3D building shells.

                  <Zone>                                                          What the 3D PCG Compiler Generates
  Scale                             Enum Examples (zoneType="...")
                  Category                                                        Automatically
                                    INDUSTRIAL_FACTORY_YARD,
                                    COMMERCIAL_STRIP

                                    AGRICULTURE_CROP_ROWS,
                                    AGRICULTURE_ORCHARD,                          Generates crop furrow geometry, irrigation ditches,
  Macro           3. Resource &
                                    AGRICULTURE_PASTURE,                          perimeter fences, orchards in grid arrays, grazing
  (Rural)         Agriculture
                                    RESOURCE_QUARRY_PIT,                          livestock stickers, and barns.
                                    RESOURCE_LUMBER_CAMP

                  4. Transit,       TRANSIT_PARKING_LOT,                          Huge time-saver: Draw a box with
  Mid-Scale       Security &        LOGISTICS_CONTAINER_YARD,                     TRANSIT_PARKING_LOT and PCG automatically paints
  (Site)          Logistics         SECURITY_RESTRICTED_PERIMETER,                parking stall lines, driving lanes, wheel stops, and
                  (Easy to miss!)   CONSTRUCTION_SITE, MILITARY_COMPOUND          scatters parked cars at 60% occupancy!

                  5. Interior       INTERIOR_CUBICLE_FARM,                        If the AI builds a massive 50m office floor or
  Micro           Functional        INTERIOR_WAREHOUSE_RACKS,                     warehouse, it draws a 1px <Zone
  (Indoor         Zones (Works      INTERIOR_RESTAURANT_DINING,                   zoneType="INTERIOR_CUBICLE_FARM"/> inside the
  Floorplan!)     inside            INTERIOR_SERVER_RACKS,                        room and PCG fills it with aligned desk+chair clusters
                  buildings!)       INTERIOR_CLASSROOM_DESKS                      and walking aisles!

                  6. Sensory,
                  Weather &         ATMOS_FOG_BANK, AUDIO_REVERB_CAVE,            Attaches localized 3D fog volumes, spatial audio
  Runtime /
                  Nav Zones         AUDIO_CROWD_WALLA, NAV_AVOID_HAZARD,          ambiences, lighting color grades, or AI pathfinding
  Atmos
                  (Non-physical     LIGHTING_NEON_DISTRICT                        hazard weights to that exact 2D area.
                  overlays)


4. Relational Zoning: How Adjacent Zones React to Each Other

You mentioned: "That is also something that can be in the relational aspect between two large areas." When two <Zone> shapes touch or
overlap—or when the AI declares a <WorldEdge> or relations between two zones—the engine applies Boundary Transition
Grammars:

    1. Hard Urban-to-Rural Edge (URBAN_* touching AGRICULTURE_*): Automatically synthesizes a Peri-Urban Transition Belt (chain-
       link/wood fencing, drainage ditch, or utility poles along the 1-pixel border).

    2. Soft Biome Ecotone (BIOME_DESERT touching BIOME_FOREST): Uses a Signed Distance Field (SDF) feathering band
       (falloffBlend: 30m) where tall pine trees thin out into dry scrub brush, dry grass, and finally sand dunes—so you never see an
       ugly razor-sharp line between two biomes in 3D!

    3. Security / Gated Perimeter (SECURITY_RESTRICTED inside INDUSTRIAL_YARD): Automatically wraps the 1px zone outline in a
       security fence with floodlights and a single checkpoint gate along the nearest <Route>.

vs. what the 3D PCG Compiler synthesizes inside them, and see how dropping a Hero <Building> Override automatically carves out a
clean exclusion claim inside a procedural zone:

We Now Have the Complete 10-Pillar Architecture

Here is the final, locked architecture covering every single requirement from macro continents down to character finger poses:

    1. Disjoint Nomenclature Law: <Scope> (zoom viewport/page hierarchy), <Route> (physical streets, sidewalks, trails, and indoor
       hallways), and <Pathing> (dynamic animation trajectories).

    2. Zero-Void World & <WorldEdge> Topology: 100% Voronoi biome coverage + <Environment> horizon skirt, with ACCESSIBLE,
       INACCESSIBLE, and CHOKEPOINT borders that synthesize highways, bridges, mountain ranges, and canyons.

    3. 1-Pixel Zero-Fill <Zone> PCG Overlays: Box/Circle/Polygon 1px outlines (URBAN, RESIDENTIAL, AGRICULTURE, BIOME,
       PARKING_LOT, INTERIOR_CUBICLES) that trigger deterministic 3D PCG population while yielding to explicit Hero overrides.

    4. Next.js-Style <Scope> Page Router: Multi-level buildings as separate page scopes linked horizontally by <Portal stitchId> and
       vertically by <VerticalConnector> stairs/elevators with ghost onion-skinning.

    5. FigJam <Frame> & <Route> Primitives: fill = floor material, stroke = auto-merged 3D walls, ceiling = roofs + auto-lighting
       grids, and spline/corridor <Route> strips.

    6. Enum <Sticker> Library + Custom Escape Hatch: Pre-scaled 3D assets (scale3d, shape3d), automatic Clearance Halos,
       Smart Repeaters, and type="CUSTOM" prompt-tagged primitives.

    7. Affordance Sockets & Relational Docking: Built-in sockets (seat_0, sleep_left, surface_center, basin_recline) supporting
       sitting_on, lying_on, tucked_under, inside_of, and on_top_of.

    8. Kinematic <Pose> Operators: Multi-effector IK & articulation bindings (pelvis, leftHand, rightHand, gaze, feet, articulation)
       with 2D reach-envelope (<=0.70m comfort / <=0.90m auto-lean) validation.

    9. First-Class <Timeline> & <Pathing> Animation: Socket-to-socket locomotion (PREFER_ROUTES, STRICT_ROUTE,
       OFF_ROUTE_DIRECT), synchronized appliance articulation, <CameraTrack> dolly rails, 2D motion trails, and 4D temporal collision
       linting.

  10. Dual MCP + CLI Parity (spx): Stateless 1:1 tools, adaptive token-delta perception bundles (JSX + ASCII + Clean-Pixel PNG +
      Manifest), and locked touch-to-freeze protection.
```

## 13. Renderer Handoff Gaps

> **Nik's requirement (verbatim):** Nice. All right, I think that's basically it because now the renderer will take care of physics, it'll take care of the placements, it'll take care of fill, it will take care of turning the assets and things it gets into objects, and it'll take care of creating things. I think we have basically everything covered. Is there any more possible obvious gaps we got?


**Plan (verbatim):**

```text
Because you just made the cleanest architectural split possible—the 2D JSX Engine owns intent, topology, and metadata,
while the 3D Renderer owns physics, geometry instantiation, and runtime execution—you have eliminated 95% of the complexity
that kills spatial engines.

However, right at that handoff boundary between "2D JSX Metadata" and "3D Physics / Asset Renderer", there are 5 subtle "Day-2"
edge cases that will bite you the first time the renderer tries to hydrate a complex scene if we don't put a tiny metadata hook in the JSX
for them now.

Every single one of these is a zero-weight metadata addition (no extra drawing work for the AI), and after these, your architecture is
100% airtight:

1. The Physics Handoff: rigidbody Mode (static vs. dynamic vs. kinematic)

      The Gap: You noted that "the renderer will take care of physics." When the renderer turns a <Sticker> into a 3D object with a
      physics collider, how does it know whether an object should fall and roll when bumped (like a coffee mug or a soccer ball) versus
      stay bolted to the floor/wall (like a kitchen island, a toilet, or a structural pillar)? If everything has dynamic gravity enabled, the
      moment a character sits down or opens a fridge door, the furniture might tip over or jitter!

      The Easy Metadata Fix (physics Default in the Sticker Registry): Every Sticker enum gets a default physics mode that the AI
      can optionally override:

            "static" (Default for <Frame>, <Route>, PLUMBING_*, KITCHEN_COUNTER, STRUCT_*): Zero CPU physics cost; immovable
            collider.

            "kinematic" (Default for <Actor> and anything driven by a <Timeline> / <Pose>): Moved deterministically by animation
            or IK, pushes dynamic objects out of the way, never tips over.

            "dynamic" (Default for small props like ITEM_MUG, ITEM_BOX, DECOR_PILLOW): Has mass (kg), friction, and gravity in the 3D
            renderer—and when an Actor's <Pose "GRASP" leftHand="{{" op: }}/> grabs it, the renderer temporarily switches it from
            dynamic to kinematic (attached to the hand) and back to dynamic when dropped!

2. Multi-Story Roofs & Outdoor Upper Decks (Balconies, Courtyards, & Rooftops)

      The Gap: In a multi-level building (/world/hotel/f2), not every square meter of Floor 2 is indoors! What if Floor 2 is smaller than
      Floor 1 (a setback terrace), or has an outdoor balcony, an open interior courtyard, or an accessible rooftop helipad? If the renderer
      assumes every <Floor> is an indoor slice, it won't know where the roof mesh stops or where rain/sunlight enters.

      The Easy Metadata Fix (enclosure="indoor" | "outdoor_deck" | "atrium_void" on <Frame>):

            enclosure="indoor" (Default): Has interior walls, ceiling slab, and indoor auto-lighting.

            enclosure="outdoor_deck" (Balconies / Patios / Rooftops): Tells the renderer: "Put a railing stroke instead of a full wall,
            set ceiling="open_sky", and let exterior weather/sunlight hit this floor!"

            enclosure="atrium_void" (2-Story Lobby Overlook): Punches a clean vertical void through Floor 2's slab with a 1.1m
            glass/metal railing around the perimeter so someone on Floor 2 can look down into the Floor 1 lobby!

3. Terrain Elevation Under Buildings ("The Floating House Corner" Problem)

      The Gap: On the macro /world map, your <WorldEdge> and <Zone> PCG systems generate hills, slopes, and valleys in 3D. When
      the AI drops a flat <Building> or <Frame> onto a hillside, if the renderer just places it at Z = terrainHeight(center), half the
      building will float in mid-air and the other half will be buried in dirt!

      The Easy Metadata Fix (foundation="auto_level_pad"): Give <Building> and outdoor <Frame> a default foundation rule for
      the 3D renderer:

            "flatten_terrace" (Default): The 3D renderer automatically levels the terrain heightmap flat underneath the building's
            footprint + clearance halo with a smooth 2m sloped embankment around it.

            "concrete_plinth" / "stilts": Keeps the natural hillside slope and extrudes a concrete foundation skirt or wooden pier
            stilts downward from the building's Z = 0 floor into the sloped ground so nothing ever floats!

4. Reusable Prefab Instancing (<Prefab> / Component Cloning)

      The Gap: Suppose the AI designs one awesome hotel room (suite_template) with a bed, bathroom, desk, chair, and TV, and now
      needs 20 identical suites down the hallway on Floors 2, 3, and 4—or designs one suburban house and wants to stamp 12 of them
      with slight variations. Copying and pasting 50 lines of JSX 20 times bloats the file and slows down the AI.

      The Easy Fix (<UsePrefab> with mirror & override): Just like React components, any <Scope> or <Frame> can be saved as a
      reusable template and stamped anywhere with one tag:

      {/* Stamp the full suite, mirrored horizontally across the hallway, with one custom override! */}
      <UsePrefab
         id="suite_202"
         src="prefabs/standard_hotel_suite"
         x={12} y={0}
         mirror="X"
         overrides={{ "bed_main": { meta: { material: "linen_blue" } } }}
      />

            Bonus for your 3D Renderer: Because the renderer sees 20 <UsePrefab src="standard_hotel_suite"/> nodes, it can
            use GPU Instanced Meshes (THREE.InstancedMesh) automatically—rendering 20 fully furnished hotel rooms in a single
            draw call!

5. Audio, Trigger Zones & Gameplay/Story Hooks (onEnter / ambient)

      The Gap: Since your renderer handles animation (<Timeline>), characters walking (<Pathing>), and cameras, what triggers an
      animation or sound when a character walks into a room or crosses a bridge?

      The Easy Fix (triggers & audio Metadata on <Frame> and <Zone>): Allow any <Frame>, <Portal>, or <Zone> to carry a
      lightweight event hook in its metadata:

      <Zone
         id="ambush_trigger"
         shape="circle" x={45} y={30} r={6}
         zoneType="EVENT_TRIGGER"
         meta={{
            ambientAudio: "sfx_wind_canyon_loop",
            onActorEnter: { playTimeline: "scene_bridge_ambush", openPortal: "gate_north" }
         }}
      />

      It costs nothing in the 2D view (just a 1px circle), and gives your 3D runtime an instant event system to chain animations and audio
      together.

That’s 100% Coverage
There are no remaining structural gaps. Every single layer has a clear owner:

      AI in 2D JSX (spx CLI & MCP): Manipulates <Scope>, <WorldEdge>, <Zone>, <Route>, <Frame>, <Sticker>, <UsePrefab>,
      <Pose>, <Timeline>, and <Pathing>.

      2D Engine & Linter: Returns the 4-Part Perception Bundle (Scoped JSX + ASCII Grid + Clean-Pixel PNG + Telemetry/Lint
      Warnings) and validates clearances, reach envelopes, 100% biome coverage, and A* connectivity.

      3D Renderer / Hydrator: Turns Fills into floors, Strokes into walls, Zones into PCG, Foundations into leveled terrain, Stickers into
      instanced 3D assets with static/dynamic/kinematic physics, and Timelines/Poses into live 3D animation.
```

## 14. Agent Interaction Loop

> **Nik's requirement (verbatim):** To do this, I think the agent actually needs a loop, right? So it needs an interaction loop for it. And also, how does it receive its data? I think we already talked about a little bit of this before, especially like every request is like a get, and a get returns an image of the targeted area. But also the loop in terms of how it cleanly opens and closes and can iterate, come back, and keep going until it's satisfied. What's the best engineering graphing, or not even graph, graphing loop that we can use to interact with


**Plan (verbatim):**

```text
To prevent an AI agent from getting lost when zooming between a continent, a 3-story building, a bathroom, and an animation
timeline—and to cut tool calls in half—the best engineering pattern is a Call-Stack Work-Queue Loop (Push / Mutate-and-Perceive /
Pop) paired with Write-Returns-Read (Implicit GET).

Here is why standard agent loops fail on spatial tasks, and how this 3-part engineering loop makes any LLM build and self-correct like a
senior engineer.

1. The "Implicit GET" Rule: Every Write Automatically Returns the Target View

In traditional APIs, an agent has to do two steps: POST /edit → GET /view. That doubles latency and wastes turns.

      The Engineering Rule: Every tool call in your engine—whether it is spx scope (opening a view) or spx apply (writing JSX)
      —acts as a GET for the targeted area.

      The moment an agent writes JSX to /world/hotel/f1/lobby, the engine executes the mutation, runs the 5-pass spatial linter,
      renders the clean-pixel PNG + ASCII grid of /world/hotel/f1/lobby, and returns that 4-Part Perception Bundle as the direct
      response to the write call.

      The agent immediately sees the visual + textual result of its edit in the very next token turn—zero extra GET calls required.

2. The Navigation & Completion Loop: A "Scope Call-Stack" (push → iterate → commit & pop)

When an agent is asked to "Build a town with a 2-story hotel and furnish the lobby and suite," how does it know what it has finished, what
still needs furnishing, and where to return when it closes a room?

You give the engine a Stateful Work-Queue & Scope Stack—just like a CPU call stack or a Depth-First Search (DFS) tree traversal—
returned inside every Perception Bundle:

How the Stack Loop Works:

    1. Macro Pass (/world): The agent creates <Building 2]} floors="{[1," id="hotel_01"/>.

            Because hotel_01 has floors={[1, 2]} that are currently empty shells, the engine automatically pushes
            ["/world/hotel_01/f1", "/world/hotel_01/f2"] onto the pending_scopes queue in the Perception Bundle!

    2. spx open (Push onto Stack): The agent calls spx scope /world/hotel_01/f1 (or simply spx next to pop the next unfinished
       scope from the work queue).

            The engine pushes /world/hotel_01/f1 onto the active stack: Stack: [/world -> /world/hotel_01/f1].

            The agent subdivides Floor 1 into <Frame id="lobby"/> and <Frame id="kitchen"/>. Those two rooms now appear as
            unfurnished_children in the queue.

    3. Inner Iteration Loop (apply ↔ lint until 0 errors):

            The agent scopes into lobby, stamps <Sticker> furniture and <Pose> actors.

            Suppose apply #1 returns a Linter Warning in the Perception Bundle: "Error: sofa_1 blocks door_main swing halo by 0.3m."

            The agent stays in the lobby loop, calls spx apply to shift sofa_1 to x={4.5}, and gets back status: "CLEAN (0
            errors)".

    4. spx close (Commit & Pop Back to Parent):

            Once the current scope passes linting (0 errors), the agent calls spx close (or spx pop).

            The engine marks /world/hotel_01/f1/lobby as COMMITTED ✅, pops the camera back up to the parent
            (/world/hotel_01/f1)—showing the newly furnished lobby baked into the Floor 1 overview—and points the agent to the next
            unfinished item in the queue (kitchen or f2)!

3. The "Definition of Done" Gate (How the Loop Knows When to Stop)
How does an agent know when the entire map is truly finished versus stopping prematurely when Floor 2 is still empty or two biomes
have an undeclared border?

Every Perception Bundle includes a completion_ledger header at the very top of the text payload:

{
    "active_scope": "/world/hotel_01/f1/lobby",
    "scope_stack": ["/world", "/world/hotel_01/f1", "/world/hotel_01/f1/lobby"],
    "current_scope_status": {
       "lint_errors": 0,
       "lint_warnings": 0,
       "coverage_pct": 100.0,
       "can_close": true
    },
    "global_work_queue": {
       "completed_scopes": ["/world", "/world/hotel_01/f1/lobby"],
       "pending_empty_scopes": [
         "/world/hotel_01/f1/kitchen (0 stickers)",
         "/world/hotel_01/f2 (no rooms framed)"
       ],
       "unresolved_world_edges": [],
       "broken_portals_or_stairs": [],
       "ready_for_final_hydrate": false
    }
}

Look at what that global_work_queue does for the LLM's reasoning:

      The agent never forgets that it left Floor 2 empty while it was deep inside the Floor 1 bathroom, because pending_empty_scopes
      reminds it on every turn.

      The agent cannot hallucinate that it is done until lint_errors == 0, pending_empty_scopes == [], and
      ready_for_final_hydrate == true.


agent Pushes (open) down the hierarchy from /world → /hotel/f1 → /lobby, Iterates (apply + self-corrects a lint collision) via the
Implicit-GET Perception Bundle, and Pops (close) back up the stack until the Global Work Queue hits 100% completion:

Summary of the 4-Command Loop Control Surface

To make this loop effortless for any MCP or CLI agent, you only need 4 loop-control behaviors baked into your existing tools:

    1. spx open <scope> (or spx next): Pushes the target scope onto the stack (or automatically opens the next unfinished scope in
       pending_empty_scopes) and returns its zoomed-in Perception Bundle.

    2. spx apply <jsx> (Implicit GET): Mutates the current scope, runs the linter, and immediately returns the updated Perception
       Bundle (image + ASCII + lint errors). If lint_errors > 0, the agent stays in the loop and calls apply again until clean.

    3. spx close (Commit & Pop): Validates that lint_errors == 0, marks the current scope as COMMITTED ✅, pops the camera
       back up to the parent scope (or auto-advances to the next sibling in the queue), and returns the parent's updated Perception
       Bundle.

    4. spx status / completion_ledger: Included automatically in every response so the agent always sees its breadcrumb stack
       ([/world -> /hotel_01 -> /f1 -> /lobby]) and the exact list of remaining unfinished scopes before calling spx hydrate.
```

## 15. Layers L0-L6 & Seams

> **Nik's requirement (verbatim):** Okay, great. Last thing I think can be very beneficial is applying layers. I think there is a lot of seams and gaps for that, so yeah, let's look into it.


**Plan (verbatim):**

```text
You just caught the biggest practical pain point of any 2D CAD, Figma, or game-level editor: Visual & Context Clutter vs.
Seam Alignment.

If an AI is trying to place plumbing stickers in a bathroom, but the 2D snapshot and JSX readout are cluttered with ceiling light grids,
<Pathing> animation splines, <Zone> wireframes, and roof overhangs, the image turns into spaghetti and the AI hallucinates coordinates.
Conversely, if you split those into separate layers without Cross-Layer Seam Rules, the AI will accidentally move a wall on the
Architecture Layer and leave the wall-mounted TV and electrical sockets floating in mid-air on the Props Layer!

Here is how to architect a 7-Layer Orthogonal Stack (L0–L6) with Context Masking and Cross-Layer Seam Binding so the AI gets
Photoshop/Figma-grade layer isolation without ever breaking spatial alignment.

1. Crucial Distinction: Level (Vertical Floors) vs. Layer (Functional Channels)

First, lock the naming so the AI never confuses vertical floors with functional layers:

       Level (level={1}, level={2}): Physical vertical stories of a building (Floor 1, Floor 2, Basement).

       Layer (L0–L6): Functional channels within any <Scope> (just like Photoshop, AutoCAD, or Figma layers) that can be soloed,
       muted, locked, or dimmed during any MCP/CLI call.


  Layer       Canonical
                                  JSX Primitives Assigned Automatically                            Default Role
  ID          Name

  L0          TERRAIN_BIOME       <Region>, <WorldEdge>, base heightmap & biome scatter            Macro ground, water, mountains, canyons

                                                                                                   Procedural urban/crop/biome/interior
  L1          ZONING_PCG          <Zone> (1px zero-fill outlines & PCG rules)                      bounds

  L2          ROUTES_INFRA        <Route> (streets, sidewalks, trails, indoor hallways)            Static circulation surfaces & lanes

                                  <Frame> (fill floor, stroke walls), <Portal>,                    Walls, doors, windows, stairs, structural
  L3          SHELL_STRUCT                                                                         pillars
                                  <VerticalConnector>

                                  <Sticker>, <UsePrefab> (furniture, appliances, custom            Physical 3D objects, sockets & clearance
  L4          STICKERS_PROPS
                                  items)                                                           halos

                                  <Actor>, <Pose>, <Timeline>, <Pathing>,                          Characters, IK poses, walk trajectories,
  L5          LIFE_ACTORS                                                                          cameras
                                  <CameraTrack>

                                  ceiling props, <Roof>, <Environment>, lighting, audio
  L6          CEILING_ATMOS                                                                        Roofs, ceiling lights, fog, skybox, triggers
                                  triggers

Zero-Effort Assignment: The AI doesn't even have to type layer="L3" on every tag—every JSX component (<Zone>, <Route>,
<Frame>, <Sticker>, <Actor>) automatically routes to its native layer (L0–L6), while still allowing custom sub-layers (e.g.,
subLayer="plumbing" or subLayer="quest_1_variation").

2. Where the "Seams and Gaps" Happen Between Layers (And How the Engine Solves Them)

When you separate a map into layers (L0 through L6), 4 classic seam failures occur if layers don't talk to each other. Here is how your
compiler closes every single seam automatically:

Seam 1: Cross-Layer Anchor Drift (Moving a Wall on L3 Breaks Props on L4 & Actors on L5)

       The Seam Problem: The AI solos L3 (SHELL_STRUCT) and shifts the North wall of the bedroom outward by 2.0m. What happens to
       the window (L3), the wall-mounted TV (L4), the bed snapped to the North wall (L4), and the person lying on the bed (L5)? In a naive
       layer system, they get left behind floating in the middle of the room!

       The Fix (Cross-Layer Dependency Graph): Because snap={{ edge: "N", flush: true }} and relations={[{ type:
       "sitting_on", target: "..." }]} bind Across Layers (L5 → L4 → L3), moving a parent wall on L3 automatically cascades
       the transform delta (Δx, Δy) down to every child attached on L4, L5, and L6—even if those layers are currently hidden in
       the viewport!

Seam 2: Surface Material Bleed (Where L2 Routes, L3 Frame Floors, and L0 Biomes Meet)

       The Seam Problem: On L0, there is grass. On L2, an asphalt street <Route> crosses it. On L3, a house <Frame> sits next to a
       driveway. In 3D rendering, if two flat surfaces sit at Z = 0.00m across different layers, they Z-fight (flicker horribly) or leave harsh
       jagged pixel seams!

       The Fix (Deterministic Layer Priority + Curb/Threshold Bevels): Your 3D Hydration Compiler enforces a strict CSG Stencil &
       Micro-Elevation Hierarchy:

       L3 (Interior Floors: + 0.15m slab) > L2 (Sidewalks: + 0.10m, Streets: + 0.02m) > L1 (PCG Zones) > L0 (Base
          ​                                             ​                                                         ​                       ​

       Furthermore, wherever an L3 <Portal> (front door) meets an L2 <Route> (sidewalk), the engine automatically synthesizes a 3D
       threshold/step or curb ramp across the layer seam!

Seam 3: "Blind Editing" Collisions (Placing a Sticker on L4 Inside a Hidden Pillar on L3)

       The Seam Problem: To get a clean view, the AI mutes L5 (Actors) and dims L3 (Walls) while editing L4 (Stickers). What if it
       places a dining table right on top of a structural pillar on L3, or blocks a <Pathing> trajectory on L5?

      The Fix ("Ghost Masking" + Always-On Cross-Layer Linting):

         1. Visual Context Masking (activeLayer vs. contextLayers): When the AI targets L4 (STICKERS_PROPS), L4 renders in
            100% crisp high-contrast color, L3 (Walls/Doors) automatically renders as a 25% opacity monochrome blueprint
            background so the AI sees the room boundaries without clutter, and L5/L6 are hidden from the image.

         2. Omniscient Linter: Even when L5 (Pathing) is visually hidden from the PNG snapshot, the Spatial Linter still checks all
            active layers (L0–L6) and warns: "Cross-Layer Warning: <Sticker id="table_1"> (on L4) blocks <Pathing
            id="walk_guard"> (on hidden L5 at t=3.2s)."

Seam 4: Variant / State Overlay Layers (Day/Night, Before/After Destruction, Furnish Presets)

      The Seam Problem: What if you want the exact same building structure (L3), but two different furnishing or story layouts
      (L4_heist_setup vs. L4_aftermath, or L4_empty_for_sale vs. L4_furnished) without duplicating the entire building file?

      The Fix (<LayerVariant>): Allow L4 (Stickers) and L5 (Actors/Animation) to have named Variant Layers on top of the
      shared L3 architectural shell! Switching --variant aftermath swaps the furniture and actor poses while keeping 100% of the
      walls, stairs, and portals intact.

3. How the AI Controls Layers via MCP & CLI (--layers Filter)

Every perception and mutation command accepts a lightweight layer filter so the AI only receives the exact JSX and visual pixels it cares
about for that turn:

# Example 1: Architect Pass — Only show & edit Walls/Portals (L3) over Routes (L2)
$ spx scope /world/hotel_01/f1 --active-layer L3 --context-layers L2

# Example 2: Interior Decorator Pass — Edit Stickers (L4) with Ghosted Walls (L3); hide Animation (L5) & Ceilin
$ spx apply /world/hotel_01/f1/lobby --active-layer L4 --context-layers L3 --jsx '<Sticker id="sofa_1" ... />'

# Example 3: Director Pass — Choreograph Actors & Pathing (L5) over Ghosted Walls & Furniture (L3,L4)
$ spx pathing /world/hotel_01/f1 --active-layer L5 --context-layers L3,L4

      Massive Token & Vision Win: When --active-layer L5 is set during animation choreography, the Scoped JSX text block only
      outputs <Actor>, <Pose>, <Timeline>, and <Pathing> tags—collapsing 200 lines of <Frame> walls and <Sticker> furniture into
      a compact context_sockets summary list!

Context Opacity controls, and trigger a Live Wall Shift on L3 to watch how Cross-Layer Seam Binding automatically pulls attached L4
furniture and L5 seated actors along with the wall:

Everything Is Now Accounted For (11 Core Pillars)

With the 7-Layer Orthogonal Stack (L0–L6), Context Masking, and Cross-Layer Seam Binding added, here is your complete, end-to-
end engineering specification inventory:

    1. Disjoint Nomenclature: <Scope> (viewport hierarchy), <Route> (physical streets, sidewalks, trails, indoor hallways), and
       <Pathing> (time-based animation movement).

    2. 7-Layer Orthogonal Stack (L0–L6) & Seam Solver: L0 Terrain/Biomes, L1 1px PCG Zones, L2 Routes, L3 Structural
       Frames/Stairs, L4 Stickers/Sockets, L5 Actors/Poses/Pathing, L6 Ceiling/Lighting/Triggers—with automatic cross-layer transform
       cascading, stencil elevation priority (zero Z-fighting), and --active-layer / --context-layers token/vision filtering.

    3. Agent Call-Stack Loop & Implicit GET: Stateful open (push) → apply (mutate + implicit GET perception bundle) → lint self-
       correction → close (commit & pop) with a global completion_ledger work queue.

    4. Zero-Void World & <WorldEdge> Topology: 100% Voronoi biome coverage + <Environment> horizon skirt + ACCESSIBLE,
       INACCESSIBLE, and CHOKEPOINT border synthesis.

    5. 1-Pixel Zero-Fill <Zone> PCG Overlays: Box/Circle/Polygon 1px boundaries (URBAN, RESIDENTIAL, AGRICULTURE, BIOME,
       PARKING_LOT, INTERIOR_CUBICLES) with explicit Hero Exclusion Masks.

    6. Multi-Level <Scope> Router & Portal Stitching: Separate floor/building files stitched horizontally by <Portal stitchId> and
       vertically by <VerticalConnector> stairs/elevators with ghost onion-skinning.

    7. FigJam <Frame> & <Route> Primitives: fill = floor, stroke = auto-merged 3D walls, ceiling = roofs + auto-lighting, enclosure
       = indoor/balcony/atrium, and foundation = terrain leveling.

    8. Enum <Sticker> Library, Prefabs & Physics Handoff: Pre-scaled scale3d/shape3d assets, Clearance Halos, <UsePrefab>
       GPU instancing, static/kinematic/dynamic physics defaults, and CUSTOM escape hatch.

    9. Affordance Sockets & Relational Docking: Built-in sockets (seat_0, sleep_left, surface_center, basin_recline) supporting
       sitting_on, lying_on, tucked_under, inside_of, and on_top_of.

  10. Kinematic <Pose> Operators: Multi-effector IK & articulation chains (pelvis, leftHand, rightHand, gaze, feet, articulation)
      with 2D reach-envelope (<=0.70m comfort / <=0.90m auto-lean) validation.

  11. First-Class <Timeline> & <Pathing> Animation: Socket-to-socket locomotion (PREFER_ROUTES, STRICT_ROUTE,
      OFF_ROUTE_DIRECT), appliance articulation, <CameraTrack> splines, 2D motion trails, and 4D temporal collision linting.

```