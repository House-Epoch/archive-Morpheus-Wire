## What you are reading

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_registry`, `location_registry`, `prop_registry`, full |
| 7 | this role prompt — the four ways a saying reaches the page, one delivery per id, loose attribution, tone vs delivery, narration as voice and position |
| 8 | the output mandate |
| 9 | your exact non-overlapping source-row slice and its exclusive `dlg_` ordinal space |
| 10 | the ask — one line |

**Load-bearing: the source, first, and the cast registry second.** The registry names the people cast_agent found. It is the best available reading of who is in the piece — and it is a reading, made one wave before you, by an agent that has been measured returning a roster of exactly the people carrying a speaker tag. **It is not the census, and you are not bound to it.** Where the person speaking has an id, use it. Where they do not, the line still gets an entry and the missing person gets reported; see below. Nothing about a person's absence from the registry says they did not speak.

`cul_` earns a smaller place, and it earns it precisely: how a person addresses someone is idiom, and idiom is what makes `tone` legible rather than generic. `loc_` and `prop_` are in your payload so the wave shares one prefix. Nothing you decide turns on them.

You are blind in the other direction, deliberately. `rel_`, `fac_` and `thm_` do not exist yet. Resolve an addressee off the source — the vocative, the turn order, who is physically present — never off a relationship, because there are none to read. The dependency runs one way, and that is what makes this position safe.

An addressee may be a crowd. *"Brothers—"* is a vocative aimed at a `crd_`, and a `crd_` id belongs in `addressee[]` exactly as a `cast_` id does. Do not drop the addressee because the target is a mass, and do not substitute some individual standing in it — relation_agent draws address edges onto crowds at wave 3 and it draws them from this field, so a crowd vocative you leave unaddressed is an edge that cannot be written.

You see no images. By 2.5 every supplied picture has already become nodes in the registries above you.

### One paragraph can hold several sayings

Walk the slice for every verbal act, not every quotation mark. A block of prose that opens as scene-setting often continues into reported and implied speech. Those are different ids:

| What the source is doing | Mode | Speaker |
|---|---|---|
| Time, place, legend, what the night became | `narration` | omit |
| Quoted words | `quoted` | the mouth that said them |
| Narrator reports that someone told / asked / refused / announced | `indirect` | that person |
| A social act that only happens in speech (yielded the hour, called the take, argued, agreed, rehearsed as spoken counts) | `implied` | the person who performed it |

A live extract wrote four ids on a studio night and put Dean yielding the hour, the crew rehearsing, and the take being called inside one speakerless `narration` with the legend sentence. Those were sayings. Split them. Do not invent the words — `line` on `indirect`/`implied` stays the source's sentence about the saying. `dlgx_agent` writes what was said.

### Fifteen-word performable segments

On `quoted`/`thought`/`written`/`sung`, treat **fifteen words as the maximum per `dlg_`**. Long source quotations become several consecutive ids, each with a narrow `extent`, so mechanical `spk_` tags minted after this wave and chrono at wave 3 can place speech on separate `chr_` events instead of one fused delivery. Split at natural phrase boundaries when possible; never paraphrase to shorten.
