# Reference plates: the full prompt templates

These are the exact prompt structures the `references` stage builds in `pipeline/media/reference_plates.py`
(`plan_plates`). Every prompt is assembled by `_join`: parts joined with `. `, emptied parts dropped, one
trailing period. Every prompt **leads with the project's media-style sentence and its power words**
(`resolve_media_style_prefix`). A director note from `references/notes.json` is inserted per plate id where
shown as `{note}`.

Constants:

- `NAME_TAG` = `, top right corner, black text, written in apostrophes, '<Name>', with white background label`
- `REAL_PERSON` (live-action styles only) = `A real person photographed on set: natural human proportions,
  realistic skin tone and texture, a believable face; never a caricature, sculpture, puppet or figurine`
- `STYLE_NOTE` (appended when the moodboard is attached as a reference) = `The image stamped STYLE REFERENCE
  is a palette, light and texture guide only: never copy its content or its stamp.`

## People — base plate (`cast_<id>.png`)

Model: Soul 2 (`text2image_soul_v2`, `--aspect_ratio 3:4`; fallback Z Image). Text only, no references.

```
<style>. Full-body character reference of <name>, standing upright and facing the camera, arms relaxed at
the sides, head to feet in frame. <description>. <age face>. <age build>. <age height>. <age hair or cast
hair>. eyes <eyes>. skin <skin>. <age marks>. Fully clothed, wearing <clothing or "practical everyday clothes
that suit who they are and the story's world">. <REAL_PERSON if live action>. <note>. Even soft light, plain
light-grey studio background, no other people, no props. <NAME_TAG>
```

## People — age variant (`age_<id>.png`), edited from the base

Model: GPT Image 2.5 (`gpt_image_2_5`, `--variant flare --aspect_ratio 3:4 --quality medium`; fallback Nano
Banana 2.1). References: the person's base plate, plus the moodboard (style only) when present.

```
<style>. The same person as the reference image, <name>, at the <band or "other"> age of life. <face>.
<build>. <hair>. Keep their identity; change only age. Full body, standing upright, fully clothed, plain
light-grey background. <note>. <NAME_TAG> <STYLE_NOTE if moodboard attached>
```

## People — wardrobe/condition state (`state_<id>.png`), edited from the base

```
<style>. The same person as the reference image, <name>, same face, body and age. Change only the wardrobe
and condition: <state name>. <wardrobe>. <condition>. Full body, standing upright, plain light-grey
background. <note>. <NAME_TAG> <STYLE_NOTE if moodboard attached>
```

## Props — base plate (`prop_<id>.png`)

Model: Z Image (`z_image`, `--aspect_ratio 1:1`; fallback Soul 2). Text only.

```
<style>. Object reference of <name>. <description>. <note>. Centered on a plain neutral background, no
people, no text.
```

## Props — mode (`mode_<id>.png`), edited from the base

```
<style>. The same object as the reference image, <name>, now <mode name>. <appearance>. <note>. Same design
and materials, plain neutral background, no people, no text. <STYLE_NOTE if moodboard attached>
```

## Places — base plate (`loc_<id>.png`)

Model: Soul 2 (`--aspect_ratio 16:9`; fallback Z Image). Text only — unless the place names another place
(the rocks *below the lighthouse*), in which case it is **edited from that place's plate** with GPT Image
2.5 so the shared landmark is identical, and the prompt gains: `Where <other> is in view it is exactly the
<other> in the reference image: same design, materials and colours`.

```
<style>. Wide establishing view of <name>. <description>. <lighting>. <note>. Empty of people, no text.
```

## Places — sublocation (`subloc_<id>.png`), edited from the place's plate

```
<style>. <subloc name>, a place inside <place name> as seen in the reference image. <description>. <note>.
Same materials and lighting as the reference, wide view, empty of people, no text. <STYLE_NOTE if attached>
```

## Places — shot-spectrum tour (`loc_<id>_tour.png`), edited from the place's plate

One 3×3 sheet, then cut into `views/<loc>_<wide|medium|close>_<high|eye|low>.png`:

```
<style>. Shot-spectrum reference sheet of <name>, the same place as the reference image. A 3 by 3 grid of
nine equal views separated by thin white gutters: rows are wide, medium and close detail; columns are high
angle, eye level and low angle. Identical architecture, materials and lighting in every cell, empty of
people, no text or labels. <STYLE_NOTE if attached>
```

## Determinism and order

- Render order is first images before the edits made from them; a plate whose base is missing fails with
  `its first image is missing` and does not block the rest.
- A plate already on disk (decodable, over 10 KB — `is_reference_satisfied`) is never made again unless its
  id (or `all`) is in `redo`.
- People are always upright and clothed: their story wardrobe, or practical clothes that suit them.
