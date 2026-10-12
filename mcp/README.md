# Local Morpheus Wire MCP

The Morpheus MCP server is a local standard-I/O process for MCP clients such as
Claude Desktop and Claude Code. It reads local Morpheus project directories and
invokes the local pipeline; it does not expose an HTTP endpoint or require a
hosted Morpheus service, account, or database.

## Local tools

- `morpheus_get_project_context` reads the selected local project's source,
  Story Atom state, entities, and current operation status.
- Story Atom tools inspect and update the project's local narrative records.
- `morpheus_direct_framing` records framing direction in the project context.
- `morpheus_dispatch_pipeline_stage` invokes local authoring stages. Paid media
  remains subject to the Studio's explicit approval card and provider route.
- `morpheus_stream_realization` reports operation events from the selected
  project's local state.
- Audio, reference, frame, video review, and export tools operate on local
  project files and configured command-line providers.

## Configure a local MCP client

Use the included `claude_desktop_config.json` as a starting point. Ensure
`python` resolves to the same local environment used by Morpheus Studio, then
restart the MCP client. The server communicates over its child-process
standard input and output; no port or web address is configured.

Provider authentication belongs to each installed provider CLI. Morpheus does
not store hosted account credentials or provider subscription keys in the MCP
configuration. Paid image, video, and voice operations require the creator's
explicit approval in Morpheus Studio.
