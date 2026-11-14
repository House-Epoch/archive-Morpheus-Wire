---
permalink: luna-portal/repos/cloud-studio/plugin-submission/readme
title: README
type: note
---

# Morpheus Wire ChatGPT plugin submission

This folder packages the existing Morpheus Wire Cloud SDK MCP server for ChatGPT's plugin directory.

- `plugin.json`: Morpheus Wire name, icon, description and presentation metadata.
- `mcp.json`: authenticated Cloud SDK endpoint and requested read/write scopes.
- `assets/icon.png`: 128×128 composer icon.
- `assets/logo.png`: 256×256 listing logo.
- Downloadable ZIP is generated at `plugin-submission/morpheus-wire-chatgpt-plugin.zip` with these four files at archive root.

This is a **submission draft**, not a live public plugin. Publishing requires an authorized, verified developer identity, required support/legal URLs, review cases, a demo video and approval by the ChatGPT plugin directory. Do not invent these values.

The homepage already accepts the SDK service's `installUrl` from its configuration (derived from `CHATGPT_PLUGIN_URL` on the homepage service). Set that variable to the verified public listing URL **only after** the plugin is published and installed successfully. Until then, the homepage must not pretend a prefilled custom-MCP form exists.

The private `morpheus-wire` plugin in the owner's ChatGPT account is a separate preexisting personal draft; its URL is not a public installation link for visitors.

Repack after changing the manifest or icons:

```powershell
Compress-Archive -Force -Path plugin-submission/plugin.json,plugin-submission/mcp.json,plugin-submission/assets -DestinationPath plugin-submission/morpheus-wire-chatgpt-plugin.zip
```