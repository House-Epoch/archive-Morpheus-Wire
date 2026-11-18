# Morpheus Runtime

Runtime exposes the command interface used by Studio and outside agents. It owns request identity, policy, effect permits, lifecycle receipts and delivery progress. Story Atom, SpatialLang and Media own their respective project data.

Use the [Studio operator guide](<D:/Opstead/Repos/cloud-studio/LOCAL-AGENT-RUNTIME.md>) to start a local installation. From an installed client, set the runtime origin and project, run `morpheus capabilities --json`, then request the skill for the task through `skills.discover`. The project and credentials come from the authenticated host.

| If you need to… | Open |
|---|---|
| Find a command, supported role or effect class | [Public command catalog](src/hosts/catalog.mjs) |
| Integrate an external client | [SDK](src/hosts/sdk.mjs) · [CLI](src/hosts/cli.mjs) · [MCP](src/hosts/stdio.mjs) · [HTTP](src/hosts/http.mjs) |
| Trace a committed action or delayed notification | [Receipt and delivery handling](src/application/runs/outbox-delivery.mjs) · [Failure reports](src/observability/trace-and-report.mjs) |
| Install or upgrade the database | [Ordered migrations](migrations/) |
| Prepare or recover a shot | [Media command reference](docs/media-commands.md) |
| Qualify the installed agent interface | [Local qualification instructions](src/qualification/README.md) |

The [implementation RFC and acceptance matrix](<D:/Opstead/domains/business/Projects/MorpheusWire/Plans/PLAN-022-Story-House-Process-And-Generation/CURRENT.md>) record the candidate's observed behavior.
