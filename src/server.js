import express from "express";
import { randomUUID } from "node:crypto";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";

const app = express();
app.disable("x-powered-by");
app.use(express.json({ limit: "1mb" }));
app.get("/health", (_req, res) => res.json({ status: "ok", service: "morpheuswire-chatgpt-plugin", version: "0.1.0" }));
app.get("/", (_req, res) => res.type("text/plain").send("Morpheus Wire ChatGPT App MCP service"));
function createServer() {
  const server = new McpServer({ name: "morpheuswire", version: "0.1.0" });
  server.tool("service_status", "Check Morpheus Wire cloud MCP service status. No account data is returned.", {}, async () => ({
    content: [{ type: "text", text: JSON.stringify({ status: "online", authenticated: false, capabilities: ["service_status"], note: "Project tools require Supabase OAuth and authorization before activation." }) }]
  }));
  return server;
}
app.all("/mcp", async (req, res) => {
  const server = createServer();
  const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined });
  try {
    await server.connect(transport);
    await transport.handleRequest(req, res, req.body);
  } catch (error) {
    console.error("MCP request failed", error);
    if (!res.headersSent) res.status(500).json({ jsonrpc: "2.0", error: { code: -32603, message: "Internal server error" }, id: null });
  } finally {
    res.on("close", () => { transport.close().catch(() => {}); server.close().catch(() => {}); });
  }
});
const port = Number(process.env.PORT || 3000);
app.listen(port, "0.0.0.0", () => console.log("Morpheus Wire MCP listening on", port));
