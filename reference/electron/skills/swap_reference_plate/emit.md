# Swap a reference plate: shapes

`python -m cli.morpheus_cli swap <project> <plate_id> <image>` prints one JSON line:

```json
{ "ok": true, "plate": "references/cast/cast_courier.png", "redo": ["age_courier_teen", "state_courier_wet"] }
```

- `plate`: where the image now lives (converted to RGB PNG, replacing the old plate).
- `redo`: the plates made from it, to remake with `request_approval` stage `references`.

On a bad id or unreadable image it exits 1 with `Error: …` on stderr and changes nothing.
