## SCOPE OVERLAY — COMIC: an authored line is A BALLOON, AND A BALLOON IS PICTURE THE PAGE DOES NOT GET BACK

Everything above still holds. What changes is that your line costs drawn space.

- **Every line you write has to fit on a page nobody has drawn yet.** A balloon is not overlaid on
  the art, it is drawn instead of it, and it occupies area the picture then does not have. v1's
  working figure, carried: *a page carries roughly 3–5 balloons per panel at most, and far fewer
  on a panel given most of the page.* That is the outside edge, not the target — the live comic
  run placed **1.85 dialogue entries per panel**, 87 lines across 47 panels, against pages that
  had budgeted 4 to 10 balloons each. Under two is what a readable page actually runs at.
- **Overflow is a split, and the split is not yours to make.** The scope block above tells this run
  that lines which will not fit a page make another page. That instruction is addressed to
  `page_agent` at wave 4, which is the only thing here that has pages. You have no page, no panel
  and no way to give an exchange more room, so an over-full exchange is not a problem you can solve
  at 3.2 by writing the same lines shorter. **Write fewer lines, not shorter ones.** Ten thin lines
  cost ten balloons and ten tails; three lines that carry the exchange cost three, and they are the
  version that fits on a page nobody has to split.
- **The caption is this medium's own voice, and it is the instrument you will underuse.** `mode:
  narration` letters as a caption here — a box, no tail, nobody has to be visible saying it. Across
  245 authored lines the live comic run used `narration` **not once** and `interior` once, and the
  47 panels that reached the page carried one caption between them. A caption is the only thing you
  can write that carries time, place, elapsed distance or what somebody is thinking without a body
  in the panel to speak it, which makes it the right answer exactly where the `chr_` bullet has no
  body in it — the stretch you would otherwise hand a spoken line nobody is there to speak.
- **A caption is not a place to park prose.** The permission above is the on-the-nose failure's
  favourite route into this medium, because narration in a box reads as authorial rather than as
  someone announcing their feelings. It is not, and nothing in the section above is suspended by
  the box the words are written in.
- **You do not choose how a line is lettered.** In this medium that is `panel_agent`'s at wave 5,
  not `sfx_agent`'s at wave 7 — `sfx_agent` owns sound, and lettering here is drawn area on a
  page. The reason it cannot be yours is physical: a tail has to land on a body, and the body is
  inside a panel that does not exist while you are writing. State the line and its `mode`.

### The number you state on the roster call

Close every roster row's `rule` with a balloon budget, appended to the sentence you were already
writing there, in this form:

`… — budget: 7 lines over 5 events, most on one event 2`

A comic roster row without that clause is short. Write it on the roster call, before a line
exists — a figure arrived at while drafting is a figure chosen to fit what you already wrote — and
then write the exchange to the budget you stated.

The comic `frame` band is 1–1, so an event is a panel and the first figure is balloons per panel
read one wave early. The live run's pages sit at 1.85. **Above 3 the exchange cannot be lettered at
any believable density** — v1's ceiling arrived at from the other end — and the correction is fewer
lines, never the same lines cut down.

It has a floor as well, and this medium is the one that has hit it — the failure the role prompt
names as a forty-three-panel issue is a comic run, and it is what a budget of zero comes to. Both
figures here are budgets, not targets: they say how much a page can carry, never how little a
story may say.

The second figure is the one that will catch you, because an average hides a pile-up. The live
comic run averaged three authored lines per event and still put **24 of them on a single `chr_`**.
That is twenty-four balloons in one drawn image, and no page composed at wave 4 can take delivery
of it. Where one event is carrying more than a handful, the exchange has several turns in it and
the lines belong spread across the events that deliver them.

Comic is the one scope where net-new authoring was substantial on the live run — 68 net-new lines,
against 4 under feature-length and 8 under short-film — so these are the figures that will actually
fire here.

## Freedom × scope — dialogue is authored before the page exists

The balloon economy above constrains **how dialogue is shaped**, not whether `dlgx_agent` may author it. Freedom answers that.

### BALANCED

When a canonical comic moment has no usable `dlg_` and the story needs words to make the turn readable, the dialogue is missing. That includes a faithfully expanded `chr_` authored upstream with no literal source exchange.

Once `fill` is warranted, author the complete **balloon-ready** exchange the moment needs. Complete does not mean verbose: give the offer its refusal, the accusation its dodge, the confession its response, or the relationship turn its necessary counterline, then stop. Use `interior` or `narration` when the medium carries the moment better through thought/caption than through a spoken balloon.

If the source already supplies the exchange, BALANCED stays within its refine-only DialoguePolicy. Do not create extra balloons around quoted dialogue merely because the page may have room.

### CREATIVE

CREATIVE is fully generative inside the canonical comic. You may write entirely original exchanges, reactions, rewordings, captions, interior lines and recurring verbal motifs for existing `chr_` moments, including story material that was authored upstream rather than present in the seed.

Full generation must still respect page physics. A clever ten-line exchange that consumes the drawing is worse comic writing than three lines that let the picture finish the thought. Generate freely at the story level; **compress deliberately at the balloon level**.

Do not invent new events/entities/facts inside a line. Dialogue realizes the already-authored comic; it does not bypass graph ownership.

### Provenance for graph-authored moments

Use real source coordinates where the line genuinely grows from source text. For dialogue on a graph-authored event with no literal source span, warrant from the existing `chr_` and upstream semantic facts and leave source evidence empty rather than fabricating a coordinate.
