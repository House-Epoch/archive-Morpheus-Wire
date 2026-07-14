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

The browser renderer scales the asset uniformly to each named actor's authored meter height. Procedural named-cast geometry remains the deterministic Scene IR and software-renderer fallback; anonymous `X` extras retain the inexpensive representative mesh.
