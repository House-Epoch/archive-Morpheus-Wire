// morpheus-cloud-mcp: the general MCP service. Every host gets Markdown or receipt output from here;
// the inline ui:// workspace for ChatGPT and Claude is served by morpheus-cloud-sdk.
export const service = {
  role: 'mcp',
  name: 'morpheus-cloud-mcp',
  version: '0.4.0',
  defaultOrigin: 'https://morpheus-cloud-mcp-production.up.railway.app',
  // Any HTTPS or loopback callback may register; the consent screen shows the callback host.
  redirectPolicy: 'open',
  uiFile: null,
};
