---
aliases: [pin bump, story atom pin, vendor bump]
tags: [type/runbook, area/vendor, project/morpheus-wire, project/story-atom]
updated: 2026-09-03
---
# Vendor Pin Bump

Story Atom is pinned by `vendors/STORY_ATOM_REF` (one 40-char sha) and the
submodule gitlink. Both must agree; only a test reads the gitlink, so the
working tree looks fine when they do not.

## Steps

1. Land the change upstream on story-atom `main`. Never pin a branch tip or an
   unpushed sha.
2. ```bash
   git -C vendors/story_atom fetch origin main
   git -C vendors/story_atom checkout <sha>
   python scripts/bump_story_atom.py          # writes the pin file AND stages the gitlink
   python scripts/bump_story_atom.py --check  # must print: agreed
   ```
3. Compile the vendor with the image's interpreter (the build gate does this
   too, but know before you push):
   ```bash
   docker run --rm -v "$PWD/vendors/story_atom:/v:ro" python:3.12-slim python -m compileall -q /v/storyatom
   ```
4. Run the vendor-facing tests:
   ```bash
   python -m pytest tests/test_story_atom_vendor_pin.py tests/test_storyatom_packages.py tests/test_storyatom_package_smoke.py -q
   ```
   A shifted package trace hash is a real package-shape change. Diff the trace
   against the last blessed commit, confirm every moved leaf was intended, and
   record what changed next to the new hash. Never paste in a new hash blind.
5. Update [[Story Atom Runner]] if waves, subcommands or exit codes changed.
6. Confirm Railway has **no** `STORY_ATOM_REF` service variable.
7. After deploy, `GET /version` shows `storyAtomPinMatches: true` and the sha.

## Why each step exists

- The 3.11/3.12 f-string trap took down every `atom_outline` job once; the
  compile gate is the only check that catches it before production.
- A pin file ten commits behind the submodule shipped an old vendor for days;
  the `--check` catches it.
- A Railway variable silently beat the pin file once; step 6 catches it.

Related: [[Story Atom Runner]] · [[Deploy]]
