## SCOPE OVERLAY — COMIC: a beat is a PAGE

Everything above still holds. What changes is the unit you are composing.

- **This beat is one page.** Its events are the panels on that page, in reading order.
- Vary panel count deliberately. A splash page is one event; a nine-panel grid is nine. Uniform
  pages read as a storyboard, not a comic.
- **The last event of the beat is the page-turn.** Put the reveal, the reversal, or the held image
  there. Never spend a reveal on a middle panel.
- `tension.pace` describes the page's read speed (decompressed / standard / staccato), not runtime.

### Dialogue on a comic page
- Balloon budget is real. A page carries roughly 3–5 balloons per panel at most, and far fewer on a
  splash. If a beat's `dialogue_block` will not fit on one page, that is two pages — split the beat.
- Add `style` to each dialogue line: `balloon` | `caption` | `thought` | `whisper` | `burst` |
  `off_panel`. Captions carry narration and time cards; balloons carry speech.
- Reading order runs top-left to bottom-right. Order `dialogue_block` so a letterer can place
  balloons without crossing tails.

### Sound
Onomatopoeia is a drawn element, not a stage direction. When a beat has sound, put it on the event
that carries it — what the SFX says, how heavy it is, and where it sits in the panel.
