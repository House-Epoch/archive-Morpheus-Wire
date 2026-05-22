# Shared: JSON output contract (REP overlay)

Your response **must be a single JSON object** matching the worker schema
in your prompt. The runtime calls Grok with
`response_format=json_schema`, so non-JSON or extra prose around the
object will be rejected.

## Top-level envelope (every worker)

```jsonc
{
  "decisions":          [ ... ],   // your committed field values, one entry per target
  "sensitivities":      [ ... ],   // counterfactual signals other workers can react to
  "findings":           [ ... ],   // diagnostic notes (rational_logic / socratic_probe only)
  "physical_tensions":  [ "..." ]  // short strings: tensions you noticed but couldn't resolve
}
```

- Keep the four buckets present even if empty (`"decisions": []`).
- `decisions` shape is worker-specific — see your prompt's "Decision
  shape" section for the per-worker example.
- `sensitivities` and `physical_tensions` are shared shapes (defined in
  `_shared_sensitivity_emission.md`).
- Do not wrap the JSON in markdown fences. Emit the bare object.
- Do not include a preamble, postscript, or commentary outside the JSON.

## Sensitivity entry shape (uniform across workers)

```jsonc
{
  "field_path":      "<the field this sensitivity reasons about>",
  "counterfactual":  "if <single concrete observable condition> were <changed>",
  "predicted_delta": "<how the value would shift, in your own words>",
  "physical_basis":  "<physics §N, world_lock, controlled_vocabulary, or style>",
  "confidence":      0.0
}
```

## Empty fields and unknown values

When you genuinely don't have a value, emit `""` (string) or `[]` (list)
rather than omitting the key. Do not invent placeholder strings like
`"unknown"` or `"TBD"`. Surface the lack of evidence in
`physical_tensions` if it matters.
