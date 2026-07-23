# Named cast mannequin

`named-cast-mannequin.glb` is the user-authored Meshy AI mannequin supplied for SpatialLang's named cast.

- Format: glTF 2.0 binary
- Meshes/primitives: 1 / 1
- Vertices/triangles: 611 / 1,054
- Skeleton: 24 joints
- Clips: `Walking`, `Running`
- Source height: approximately 1.65 m, grounded at Y=0
- Source forward axis: +Z, matching SpatialLang's actor-forward convention
- Textures/images: none
- SHA-256: `eb1a60970c243519b0afc203a4b758bba0449c8806d6d40c93e08694c813e27f`

The browser renderer scales the asset uniformly from its fixed 1.65 m bind height to each named actor's authored standing height. Posed bounds are used only for grounding and support contact, so sitting, kneeling, and lying figures are not enlarged back to standing height.

`public/named-cast-skeleton-preset.js` pins the rig signature and applies the seven catalog poses (`sit`, `run`, `walk`, `lean`, `idle`, `gst`, `war`) plus relation-derived `lay` and `kne`. Static poses use absolute local bone quaternions; `Walking` and `Running` use frozen clip samples. Indexed gesture/combat poses currently define slots 0-2 and fall back to slot 0 for an undefined index while preserving the authored index in Scene IR.

The indexed catalog is deterministic: `gst(0)` is a wave, `gst(1)` a point, and
`gst(2)` open arms; `war(0)` is guard, `war(1)` a strike, and `war(2)` a wide
guard. The aliases `cbt` → `war` and `knl` → `kne` are accepted for authored
content.

Targeted `sit=`, `lay=`, and `kne=` relations select a semantic support surface
(`seat`/`cushion`, `mattress`, `well`/`rim`, etc.) and apply calibrated contact
offsets. This keeps hips, knees, and feet above the support while preserving
the authored actor scale. At runtime the renderer validates the loaded GLB's
24-joint order and falls back deterministically if a different rig is supplied.

Procedural named-cast geometry remains the deterministic Scene IR and software-renderer fallback; anonymous `X` extras retain the inexpensive representative mesh.
