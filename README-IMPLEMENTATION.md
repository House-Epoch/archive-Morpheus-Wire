# Morpheus Wire ChatGPT App

Initial isolated cloud MCP scaffold. The only exposed tool is a public service status probe. No user account data, Supabase project tools, OAuth, or Apps SDK widgets are implemented yet.

GET /health and POST /mcp are available after deployment. Before enabling project operations, implement OAuth resource-server verification, user binding, RLS, and project ownership tests. Electron repository is out of scope.
