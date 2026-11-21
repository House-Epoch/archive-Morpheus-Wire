// morpheus-cloud-sdk: the app SDK service for ChatGPT and Claude. It serves the inline ui:// workspace
// (text/html+skybridge for ChatGPT, text/html;profile=mcp-app for Claude) on top of the shared core.
// Hosts that cannot mount it fall back to the same Markdown and receipt output as morpheus-cloud-mcp.
export const service = {
  role: 'sdk',
  name: 'morpheus-cloud-sdk',
  version: '0.4.0',
  defaultOrigin: 'https://morpheus-cloud-sdk-production.up.railway.app',
  // Only the ChatGPT and Claude callbacks (plus OAUTH_REDIRECT_URIS_JSON) may register.
  redirectPolicy: 'allowlist',
  uiFile: 'dist/widget.html',
};
