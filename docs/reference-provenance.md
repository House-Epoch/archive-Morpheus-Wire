# Reference snapshot provenance

The immutable snapshot remains sourced from House-Epoch/morpheuswire-local-electron commit cb9dec548d3a5b1b8a0c42ae9e2eae26a03913e6. reference/manifest.json and reference/electron/** are unchanged.

Equivalent current reference commit: 49b5ca9d144d03674e7d73a6c379886c85d8e656. Luna's review reports that every copied path was compared between that Electron main commit and the pinned snapshot commit, with no differences. This is supplied review evidence, not a new remote query or an original Electron checkout inspection by this patch pass. The two previously named source branches are no longer remote heads; commit/content provenance remains valid.

.gitattributes disables text, external filters, ident substitution and working-tree encoding for reference/electron/**. The Node Git integrity check computes each working file's raw Git blob hash and compares it to git hash-object --path=... --stdin with core.autocrlf=true forced for all 323 paths. It does not use -w, stage, commit or alter the index. Build independently checks original SHA256 and byte lengths for all 323 files.
