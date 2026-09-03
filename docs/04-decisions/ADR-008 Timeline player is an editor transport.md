---
aliases: [ADR-008, timeline player, clip play-through]
tags: [type/decision, area/web, project/morpheus-wire, status/accepted]
updated: 2026-09-03
---
# ADR-008 Timeline player is an editor transport

**Status:** accepted 2026-09-03 (owner request; the one permitted exception to
[[ADR-005 Studio design is frozen]] because it fixes broken behaviour).

## Context

The timeline's clip preview and the Video tab each carried their own
play-through logic: a boolean in `TimelineBar`, a two-value mode in
`DetailPanel`, and two different controls for the same idea. Play-through
claimed to be playing while the browser had blocked autoplay, resuming a paused
clip jumped back to its trim start, the "next" arrow was bounded by the frame
count instead of the clip count, the header button text wrapped over the
tools at narrow widths, and a blocked `play()` logged an error to the console
on every attempt.

## Decision

1. **One playback preference, shared.** `videoPlaybackMode`
   (`single` | `playthrough`) and `videoRepeat` live in the store. The Video
   tab and the timeline player read and write the same values.
2. **One control.** `PlaybackModeToggle` is the camera that extends into two
   cameras joined by an arrow, exactly the Video tab's control, rendered by
   both surfaces (compact in the timeline header and transport). `RepeatToggle`
   sits beside it and repeats the current clip in either mode.
3. **Editor transport.** The clip player has previous / play-pause / next,
   a clock, and a sequence scrubber whose blocks are the clips in timeline
   order, weighted by duration, with the playhead inside the active block;
   clicking a block jumps to that clip. Keyboard: Space or K play/pause,
   arrows step clips, R toggles repeat, Escape closes.
4. **Decisions are pure.** `lib/clipPlayback.ts` decides what happens when a
   clip ends (repeat, advance, wait for a rendering clip, stop) and computes
   sequence progress; both surfaces call it, and it is unit-tested.
5. **The player tells the truth.** A blocked autoplay surfaces as the paused
   state with the glass play button, never as "Playing through". Resume
   continues from the paused position. `DualClipPlayer` exposes
   `pause`, `seek`, `isPlaying`, `onTimeUpdate` and `onAutoplayBlocked`.

## Consequences

- The timeline header's text button is replaced by the compact toggle; the
  modal header gains the toggle, repeat, and status; a transport row appears
  under the stage. No other Studio surface changes.
- The Video tab keeps its look and gains the repeat toggle.
- Play-through never skips a clip that is still rendering: it waits and
  resumes when the clip lands, as before.

Related: [[Studio Frontend]] · [[ADR-005 Studio design is frozen]]
