# Spatial3D — MapCog v2 native inside Morpheus

**Source:** `MapCog.ai-prefix-form`  
**Mindmap:** `mapcog_v2.png` / `docs/mapcog_v2.md`  
**Sync script:** `scripts/sync_mapcog_spatial3d.py`

## Main idea (v2)

1. **Cheap LLM output** — condensed symbolic language (`!mc1 …`).
2. **Rich LLM input** — catalog + language in system prompt (cacheable).
3. **Mechanical expansion** — symbols → **geometry** + meshes (no second LLM).
4. **Geometry-first** — target unique meshes / parametric shell, **not** full
   scene preset shorthand (`@t` teahouse kit, `@c` city plate, …).

## Process

```
natural string / structure
        → emit_form()           # !mc1 @r:room(W,D,H) +mesh@x,z …
        → compile_form()        # rejects @t/@c/… kits by default
        → to_location_env()     # media3d buildings/paths for previs
        → orbit / spectrum grids
```

Public entry: `pipeline.spatial.spatial3d`.

### Disabled by default (scene kits)

| Shorthand | Was | Now |
|-----------|-----|-----|
| `@t` / `@tea` | full teahouse furniture kit | **rejected** on Spatial3D |
| `@c` / `@city` | city plate mega-preset | **rejected** |
| `@k` `@o` `@f` `@v` `@a` `@q` … | room/plate kits | **rejected** |

**Allowed root:** `@r` / `@room` / `@r:room(W,D,H)` / `@r:studio(…)` → blank shell.  
**Place geometry:** `+table@0,0 +chair@-1,0 +desk@…` (catalog static aliases).

Re-enable legacy kits only if needed:

```text
MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS=1
```

## What is in-process

| Package | Role |
|---------|------|
| `pipeline.spatial.worldform` | WorldForm parse/plan/compile, form catalog, building PCG |
| `pipeline.spatial.native3d` | Geometry kernel, softGL, act/place/camera |
| `pipeline.spatial.spatial3d` | **Product interface** (this package) |
| `pipeline.spatial.orbit_grid` / `spectrum_grid` | Location previs cameras |
| `pipeline.spatial.media3d` | Solid-lit skeleton render |

## Explicitly excluded (streamlined)

- `mapcog_service` HTTP API (Morpheus doctrine: no remote MapCog)
- `mapcog_delivery` SPA / viewer HTML product
- `worldagent` / `worldloom` orchestration agents
- Full city architect enrichment cascade as a separate product

## Re-sync from MapCog

```powershell
py -3 scripts/sync_mapcog_spatial3d.py
```

Then re-run:

```powershell
py -3 -c "from pipeline.spatial.spatial3d import health; print(health())"
```
