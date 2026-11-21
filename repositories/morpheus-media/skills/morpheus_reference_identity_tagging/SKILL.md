---
permalink: luna-portal/repos/morpheus-media/skills/morpheus-reference-identity-tagging/skill
title: SKILL
type: note
---

# Morpheus Reference Identity Tagging

## Purpose
Keep two copies of every reference, linked to the same Story Atom node (decided with Nik, 12 rule 18):
- the **TAGGED copy**, the subject's name burned in (bold white text in a solid black box, top right): the ONLY copy fed to
  generation, so every model sees whose image it is;
- the **CLEAN copy**, the image as made or uploaded: the ONLY copy shown in the UI and offered for download.

The style reference is tagged differently: a diagonal yellow band reading STYLE REFERENCE ONLY, so no model copies its
content.

## How it runs (code, not a prompt)
Tagging is a deterministic image step inside Morpheus Wire, not a paid generation. It runs automatically:
- when a reference, icon, state or sheet is linked (`link_node_media`, or a job's association at collection);
- when a style reference is linked (`role: "style_ref"`).
The service stores the tagged copy as its own media item (variant `tagged`, pointing at its clean copy), links it to the
same node, role, slot, workspace and time point, and keeps it out of every media list the person sees. The clean original
is never changed.

## Names
The label is the node's name from Story Atom. When the link carries no `label`, the service derives it from the node id
(`character_evan_mercer` → `Evan Mercer`). Pass `label` when the graph's name differs from the id.

## Generation inputs
Whenever a job names a clean reference as an input, the service sends its tagged copy instead. Reference sheets for
storyboards and clips are stitched from tagged copies. A job never receives a clean reference that has a tagged copy.

## Failure is flagged, never skipped
If the label cannot be made or stored (an unreadable image, a storage error), the clean link stands, a `tagging_failed`
flag goes to the Story Atom flag bucket, and that reference is not used for generation until it is tagged. Never fall back
to sending the clean copy, and never regenerate the image to get around a tagging failure.

## Reuse
A tagged copy is made once per clean copy and reused by every job. A new clean version (a rebuilt or edited reference)
gets its own tagged copy; the old pair stays in version history.

## Checks
- `list_node_media` with `tagged: true` shows both copies of a node's references.
- `get_media_delivery` refuses a tagged copy: downloads are clean copies only.
- Report a reference as ready for storyboards and video only when its tagged copy exists.

## Why two copies
A model given a clean portrait cannot tell which of five people it shows; the burned-in name tells it, and the same name
appears in the prompt's tag details, so every action and line is attributed to the right person. The person, on the other
hand, should never see production marks on their own images: what they browse, approve and download is the clean copy.


## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.