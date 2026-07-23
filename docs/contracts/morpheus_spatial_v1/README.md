# Morpheuse native spatial v1 fixtures

The active, service-free contract examples are:

- `native_health.json`
- `location_construct.json`
- `spatial_world.json`
- `act_frame_v2.json`
- `frame_grounding_pack.json`

Validate them with:

```powershell
.\venv\Scripts\python.exe -c "from pipeline.spatial.contracts_v1 import assert_all_valid; assert_all_valid()"
```

Any older request/response samples in a developer checkout describe retired
service experiments and are not loaded by `pipeline.spatial.contracts_v1`.
The product contract is persisted graph/construct/act data, not an HTTP API.
