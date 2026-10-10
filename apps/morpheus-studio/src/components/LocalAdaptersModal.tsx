import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  AlertCircle,
  XCircle,
  Loader2,
  RefreshCw,
  Zap,
  Film,
  Server,
  Terminal,
  X,
} from 'lucide-react';
import { toast } from 'sonner';

interface CLIAdapterItem {
  name: string;
  display_name: string;
  installed: boolean;
  path: string;
  authenticated: boolean;
  message: string;
  active: boolean;
  model: string;
  latency_ms?: number | null;
}

interface MediaMCPConfig {
  enabled: boolean;
  provider: string;
  transport: 'stdio' | 'sse';
  command?: string;
  endpoint?: string;
  image_tool?: string;
  video_tool?: string;
  timeout_seconds?: number;
}

interface AdaptersStatus {
  preferred_engine: string;
  adapters: Record<string, CLIAdapterItem>;
  media_mcp: MediaMCPConfig;
  media_mcp_status?: {
    enabled: boolean;
    transport: string;
    connected: boolean;
    message: string;
    tools?: string[];
    latency_ms?: number;
  };
}

interface LocalAdaptersModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const LocalAdaptersModal: React.FC<LocalAdaptersModalProps> = ({ isOpen, onClose }) => {
  const [activeTab, setActiveTab] = useState<'llm' | 'mcp'>('llm');
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [testingEngine, setTestingEngine] = useState<string | null>(null);
  const [testingMCP, setTestingMCP] = useState(false);
  const [status, setStatus] = useState<AdaptersStatus | null>(null);
  const [globalModel, setGlobalModel] = useState<any>(null);
  const [modelChoice, setModelChoice] = useState({ providerId: 'agy', modelId: 'gemini-3.8-flash', reasoningEffort: 'high' });

  // Form states for MCP
  const [mcpEnabled, setMcpEnabled] = useState(false);
  const [mcpTransport, setMcpTransport] = useState<'stdio' | 'sse'>('stdio');
  const [mcpCommand, setMcpCommand] = useState('npx -y @higgsfield/mcp-server');
  const [mcpEndpoint, setMcpEndpoint] = useState('http://localhost:3001/sse');
  const [mcpImageTool, setMcpImageTool] = useState('generate_image');
  const [mcpVideoTool, setMcpVideoTool] = useState('generate_video');

  const fetchStatus = async (live: boolean = false) => {
    if (typeof window === 'undefined' || !window.electronAPI?.getAdaptersStatus) {
      return;
    }
    setIsLoading(true);
    try {
      const data = await window.electronAPI.getAdaptersStatus(live);
      if (data && data.adapters) {
        setStatus(data);
        if (data.media_mcp) {
          setMcpEnabled(Boolean(data.media_mcp.enabled));
          setMcpTransport(data.media_mcp.transport || 'stdio');
          setMcpCommand(data.media_mcp.command || 'npx -y @higgsfield/mcp-server');
          setMcpEndpoint(data.media_mcp.endpoint || 'http://localhost:3001/sse');
          setMcpImageTool(data.media_mcp.image_tool || 'generate_image');
          setMcpVideoTool(data.media_mcp.video_tool || 'generate_video');
        }
      }
    } catch (err: any) {
      console.error('Failed to load adapters status:', err);
      toast.error('Could not query local adapters: ' + (err.message || String(err)));
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      void fetchStatus(false);
      void window.electronAPI?.getGlobalModelConfig().then((config) => {
        setGlobalModel(config);
        if (config) {
          setModelChoice({
            providerId: config.providerId || 'agy',
            modelId: config.modelId || 'gemini-3.8-flash',
            reasoningEffort: config.reasoningEffort || 'high',
          });
        }
      }).catch((error) => toast.error(String(error)));
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleSelectEngine = async (engine: string) => {
    if (!window.electronAPI?.setPreferredLLM) return;
    try {
      await window.electronAPI.setPreferredLLM(engine);
      toast.success(`Active LLM engine set to ${engine.toUpperCase()}`);
      void fetchStatus(false);
    } catch (err: any) {
      toast.error(`Failed to set engine: ${err.message || err}`);
    }
  };

  const handleTestLLM = async (engine: string) => {
    if (!window.electronAPI?.testLLM) return;
    setTestingEngine(engine);
    try {
      const res = await window.electronAPI.testLLM(engine);
      if (res.ok) {
        toast.success(`${engine.toUpperCase()}: Connection Verified! (${res.latency_ms}ms)`);
      } else {
        toast.error(`${engine.toUpperCase()}: ${res.message || 'Test failed'}`);
      }
      void fetchStatus(false);
    } catch (err: any) {
      toast.error(`Error testing ${engine}: ${err.message || err}`);
    } finally {
      setTestingEngine(null);
    }
  };

  const handleSaveMCP = async () => {
    if (!window.electronAPI?.configHiggsfieldMCP) return;
    setIsSaving(true);
    try {
      await window.electronAPI.configHiggsfieldMCP({
        enabled: mcpEnabled,
        transport: mcpTransport,
        command: mcpCommand,
        endpoint: mcpEndpoint,
        imageTool: mcpImageTool,
        videoTool: mcpVideoTool,
      });
      toast.success('Higgsfield MCP configuration saved!');
      void fetchStatus(false);
    } catch (err: any) {
      toast.error(`Failed to save MCP configuration: ${err.message || err}`);
    } finally {
      setIsSaving(false);
    }
  };

  const handleTestMCP = async () => {
    if (!window.electronAPI?.testHiggsfieldMCP) return;
    setTestingMCP(true);
    try {
      const res = await window.electronAPI.testHiggsfieldMCP();
      if (res.connected) {
        toast.success(`Higgsfield MCP Connected! (${res.latency_ms}ms, ${res.tools?.length || 0} tools found)`);
      } else {
        toast.error(`Higgsfield MCP probe: ${res.message || 'Connection failed'}`);
      }
      void fetchStatus(true);
    } catch (err: any) {
      toast.error(`MCP test error: ${err.message || err}`);
    } finally {
      setTestingMCP(false);
    }
  };

  const preferredEngine = status?.preferred_engine || 'auto';
  const saveGlobalModel = async () => {
    if (!window.electronAPI) return;
    setIsSaving(true);
    try {
      const saved = await window.electronAPI.setGlobalModelConfig({
        expectedRevision: globalModel?.configRevision ?? 0,
        providerId: modelChoice.providerId,
        modelId: modelChoice.modelId,
        reasoningEffort: modelChoice.reasoningEffort,
      });
      setGlobalModel(saved);
      toast.success('Global Story Atom model saved. Active runs keep their frozen model.');
    } catch (error) { toast.error(error instanceof Error ? error.message : String(error)); }
    finally { setIsSaving(false); }
  };

  return (
    <div className="modal-backdrop" style={{ zIndex: 1100 }}>
      <div
        className="modal-content"
        style={{
          maxWidth: '780px',
          width: '94%',
          maxHeight: '88vh',
          display: 'flex',
          flexDirection: 'column',
          backgroundColor: '#0d0f17',
          border: '1px solid rgba(255, 255, 255, 0.12)',
          borderRadius: '16px',
          boxShadow: '0 24px 64px rgba(0, 0, 0, 0.7)',
          overflow: 'hidden',
          color: '#e2e8f0',
        }}
      >
        {/* Header */}
        <div
          style={{
            padding: '20px 24px',
            borderBottom: '1px solid rgba(255, 255, 255, 0.08)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            background: 'linear-gradient(180deg, rgba(255,255,255,0.03) 0%, rgba(255,255,255,0) 100%)',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Zap size={20} style={{ color: '#38bdf8' }} />
              <h2 style={{ margin: 0, fontSize: '18px', fontWeight: 600, color: '#f8fafc' }}>
                Local Provider Configuration
              </h2>
            </div>
            <p style={{ margin: '4px 0 0 0', fontSize: '13px', color: '#94a3b8' }}>
              Choose the global provider and model used by new local Story Atom outline runs. Each run keeps its saved model identity.
            </p>
          </div>
          <button
            onClick={onClose}
            style={{
              background: 'transparent',
              border: 'none',
              color: '#94a3b8',
              cursor: 'pointer',
              padding: '6px',
              borderRadius: '8px',
            }}
            title="Close"
          >
            <X size={20} />
          </button>
        </div>

        {/* Tab switcher */}
        <div
          style={{
            display: 'flex',
            padding: '0 24px',
            gap: '16px',
            borderBottom: '1px solid rgba(255, 255, 255, 0.08)',
            backgroundColor: 'rgba(0, 0, 0, 0.2)',
          }}
        >
          <button
            onClick={() => setActiveTab('llm')}
            style={{
              padding: '12px 4px',
              background: 'none',
              border: 'none',
              borderBottom: activeTab === 'llm' ? '2px solid #38bdf8' : '2px solid transparent',
              color: activeTab === 'llm' ? '#38bdf8' : '#94a3b8',
              fontWeight: 500,
              fontSize: '13px',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <Terminal size={15} />
            LLM Reasoning
          </button>
          <button
            onClick={() => setActiveTab('mcp')}
            style={{
              padding: '12px 4px',
              background: 'none',
              border: 'none',
              borderBottom: activeTab === 'mcp' ? '2px solid #38bdf8' : '2px solid transparent',
              color: activeTab === 'mcp' ? '#38bdf8' : '#94a3b8',
              fontWeight: 500,
              fontSize: '13px',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <Film size={15} />
            Higgsfield Media MCP
            {mcpEnabled ? (
              <span
                style={{
                  fontSize: '10px',
                  backgroundColor: 'rgba(34, 197, 94, 0.2)',
                  color: '#4ade80',
                  padding: '2px 6px',
                  borderRadius: '10px',
                }}
              >
                Enabled
              </span>
            ) : null}
          </button>
        </div>

        {/* Body content */}
        <div style={{ padding: '20px 24px', overflowY: 'auto', flex: 1 }}>
          {activeTab === 'llm' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
              <div
                style={{
                  padding: '12px 16px',
                  backgroundColor: 'rgba(56, 189, 248, 0.08)',
                  border: '1px solid rgba(56, 189, 248, 0.2)',
                  borderRadius: '10px',
                  fontSize: '12px',
                  lineHeight: '1.5',
                  color: '#bae6fd',
                }}
              >
                <strong>Story Atom model for new runs</strong><br />
                {globalModel ? `Configured globally: ${globalModel.providerId} · ${globalModel.modelId} · ${globalModel.reasoningEffort} (revision ${globalModel.configRevision}). CLI permissions: ${globalModel.sandboxPolicy}, approvals ${globalModel.approvalPolicy}.` : 'No global Story Atom model is configured yet.'}
                <div style={{ marginTop: 10, display: 'flex', alignItems: 'center', gap: 10 }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span>New outline model</span>
                    <select
                      aria-label="Global Story Atom model"
                      value={`${modelChoice.providerId}:${modelChoice.modelId}:${modelChoice.reasoningEffort}`}
                      onChange={(event) => {
                        const [p, m, e] = event.target.value.split(':');
                        setModelChoice({ providerId: p, modelId: m, reasoningEffort: e });
                      }}
                      style={{ padding: '7px 9px', borderRadius: 7, background: '#111827', color: '#e2e8f0', border: '1px solid rgba(255,255,255,.18)' }}
                    >
                      <option value="agy:gemini-3.8-flash:high">Gemini 3.8 (antigrav cli) · High (Recommended)</option>
                      <option value="agy:gemini-3.8-flash:medium">Gemini 3.8 (antigrav cli) · Medium</option>
                      <option value="agy:gemini-3.8-flash:low">Gemini 3.8 (antigrav cli) · Low</option>
                      <option value="agy:flash:high">Antigravity CLI · Gemini 2.5 Flash · High</option>
                      <option value="agy:flash:medium">Antigravity CLI · Gemini 2.5 Flash · Medium</option>
                      <option value="agy:pro:high">Antigravity CLI · Gemini 2.5 Pro · High</option>
                      <option value="agy:pro:medium">Antigravity CLI · Gemini 2.5 Pro · Medium</option>
                      <option value="codex:gpt-6.1-sol:medium">Codex · GPT-6.1 Sol · Medium</option>
                      <option value="codex:gpt-6-luna:low">Codex · GPT-6 Luna · Low</option>
                    </select>
                  </label>
                  <button type="button" onClick={() => void saveGlobalModel()} disabled={isSaving} style={{ padding: '8px 12px', borderRadius: 8, border: '1px solid rgba(56,189,248,.35)', background: 'rgba(56,189,248,.12)', color: '#dff4ff', cursor: 'pointer' }}>
                    {isSaving ? 'Saving…' : 'Save global model'}
                  </button>
                  <span>This is one app-wide choice. Each run keeps its own frozen model revision.</span>
                </div>
              </div>

              {/* Mode auto cascade option */}
              <div
                onClick={() => void handleSelectEngine('auto')}
                style={{
                  padding: '14px 18px',
                  borderRadius: '12px',
                  border: preferredEngine === 'auto' ? '2px solid #38bdf8' : '1px solid rgba(255, 255, 255, 0.08)',
                  backgroundColor: preferredEngine === 'auto' ? 'rgba(56, 189, 248, 0.08)' : 'rgba(255, 255, 255, 0.02)',
                  cursor: 'pointer',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ fontWeight: 600, fontSize: '14px', color: '#f8fafc' }}>
                      Auto-Select Best Available (Recommended)
                    </span>
                    <span
                      style={{
                        fontSize: '10px',
                        backgroundColor: 'rgba(34, 197, 94, 0.2)',
                        color: '#4ade80',
                        padding: '2px 6px',
                        borderRadius: '4px',
                      }}
                    >
                      Smart Cascade
                    </span>
                  </div>
                  <p style={{ margin: '4px 0 0 0', fontSize: '12px', color: '#94a3b8' }}>
                      Legacy provider preference for other local reasoning features.
                  </p>
                </div>
                <input
                  type="radio"
                  name="llm_engine"
                  checked={preferredEngine === 'auto'}
                  onChange={() => void handleSelectEngine('auto')}
                />
              </div>

              {/* Individual CLI Cards */}
              {status?.adapters &&
                Object.values(status.adapters).map((adapter) => {
                  const isSelected = preferredEngine === adapter.name;
                  const isTesting = testingEngine === adapter.name;

                  return (
                    <div
                      key={adapter.name}
                      style={{
                        padding: '16px',
                        borderRadius: '12px',
                        border: isSelected ? '2px solid #38bdf8' : '1px solid rgba(255, 255, 255, 0.08)',
                        backgroundColor: isSelected ? 'rgba(56, 189, 248, 0.05)' : 'rgba(255, 255, 255, 0.02)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '10px',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <input
                            type="radio"
                            name="llm_engine"
                            checked={isSelected}
                            onChange={() => void handleSelectEngine(adapter.name)}
                          />
                          <span style={{ fontWeight: 600, fontSize: '14px', color: '#f8fafc' }}>
                            {adapter.display_name}
                          </span>
                          {adapter.installed ? (
                            <span
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: '4px',
                                fontSize: '11px',
                                padding: '2px 8px',
                                borderRadius: '6px',
                                backgroundColor: adapter.authenticated
                                  ? 'rgba(34, 197, 94, 0.15)'
                                  : 'rgba(234, 179, 8, 0.15)',
                                color: adapter.authenticated ? '#4ade80' : '#facc15',
                              }}
                            >
                              {adapter.authenticated ? (
                                <>
                                  <CheckCircle2 size={12} /> Connected
                                </>
                              ) : (
                                <>
                                  <AlertCircle size={12} /> Needs Login
                                </>
                              )}
                            </span>
                          ) : (
                            <span
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: '4px',
                                fontSize: '11px',
                                padding: '2px 8px',
                                borderRadius: '6px',
                                backgroundColor: 'rgba(239, 68, 68, 0.15)',
                                color: '#f87171',
                              }}
                            >
                              <XCircle size={12} /> Not Installed
                            </span>
                          )}
                        </div>

                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          {adapter.installed ? (
                            <button
                              type="button"
                              onClick={() => void handleTestLLM(adapter.name)}
                              disabled={isTesting}
                              style={{
                                padding: '5px 10px',
                                fontSize: '11px',
                                background: 'rgba(255, 255, 255, 0.06)',
                                border: '1px solid rgba(255, 255, 255, 0.15)',
                                borderRadius: '6px',
                                color: '#cbd5e1',
                                cursor: 'pointer',
                                display: 'flex',
                                alignItems: 'center',
                                gap: '4px',
                              }}
                            >
                              {isTesting ? <Loader2 size={12} className="btn-spinner" /> : <RefreshCw size={12} />}
                              {isTesting ? 'Testing...' : 'Test Connection'}
                            </button>
                          ) : null}
                        </div>
                      </div>

                      <div style={{ fontSize: '12px', color: '#94a3b8' }}>
                        <div>{adapter.message}</div>
                        {adapter.path ? (
                          <div style={{ fontFamily: 'monospace', fontSize: '11px', marginTop: '4px', opacity: 0.7 }}>
                            Binary: {adapter.path}
                          </div>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
            </div>
          ) : (
            /* Media MCP Tab */
            <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
              <div
                style={{
                  padding: '12px 16px',
                  backgroundColor: 'rgba(244, 63, 94, 0.08)',
                  border: '1px solid rgba(244, 63, 94, 0.2)',
                  borderRadius: '10px',
                  fontSize: '12px',
                  lineHeight: '1.5',
                  color: '#fecdd3',
                }}
              >
                <strong>Higgsfield Model Context Protocol (MCP):</strong> Renders cinematic frames and Seedance 2.5
                video clips via your active Higgsfield subscription instead of paid Replicate/Cloud APIs.
              </div>

              {/* Enable toggle */}
              <div
                style={{
                  padding: '14px 18px',
                  borderRadius: '12px',
                  backgroundColor: 'rgba(255, 255, 255, 0.03)',
                  border: '1px solid rgba(255, 255, 255, 0.08)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: '14px', color: '#f8fafc' }}>
                    Enable Higgsfield AI MCP Subscription
                  </div>
                  <div style={{ fontSize: '12px', color: '#94a3b8', marginTop: '2px' }}>
                    Route NativeFrameDirector and NativeVideoDirector directly to your MCP server.
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={mcpEnabled}
                  onChange={(e) => setMcpEnabled(e.target.checked)}
                  style={{ width: '18px', height: '18px', cursor: 'pointer' }}
                />
              </div>

              {/* Transport selection */}
              <div>
                <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
                  Transport Protocol
                </label>
                <div style={{ display: 'flex', gap: '12px' }}>
                  <button
                    type="button"
                    onClick={() => setMcpTransport('stdio')}
                    style={{
                      flex: 1,
                      padding: '10px',
                      borderRadius: '8px',
                      border: mcpTransport === 'stdio' ? '1px solid #38bdf8' : '1px solid rgba(255, 255, 255, 0.1)',
                      backgroundColor: mcpTransport === 'stdio' ? 'rgba(56, 189, 248, 0.1)' : 'rgba(255, 255, 255, 0.02)',
                      color: mcpTransport === 'stdio' ? '#38bdf8' : '#94a3b8',
                      cursor: 'pointer',
                      fontSize: '13px',
                      fontWeight: 500,
                    }}
                  >
                    Standard I/O (Command Subprocess)
                  </button>
                  <button
                    type="button"
                    onClick={() => setMcpTransport('sse')}
                    style={{
                      flex: 1,
                      padding: '10px',
                      borderRadius: '8px',
                      border: mcpTransport === 'sse' ? '1px solid #38bdf8' : '1px solid rgba(255, 255, 255, 0.1)',
                      backgroundColor: mcpTransport === 'sse' ? 'rgba(56, 189, 248, 0.1)' : 'rgba(255, 255, 255, 0.02)',
                      color: mcpTransport === 'sse' ? '#38bdf8' : '#94a3b8',
                      cursor: 'pointer',
                      fontSize: '13px',
                      fontWeight: 500,
                    }}
                  >
                    SSE / HTTP (Local or Remote Endpoint)
                  </button>
                </div>
              </div>

              {/* Dynamic input for transport */}
              {mcpTransport === 'stdio' ? (
                <div>
                  <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
                    Server Command Line
                  </label>
                  <input
                    type="text"
                    value={mcpCommand}
                    onChange={(e) => setMcpCommand(e.target.value)}
                    placeholder="npx -y @higgsfield/mcp-server or python -m higgsfield_mcp"
                    style={{
                      width: '100%',
                      padding: '10px 12px',
                      borderRadius: '8px',
                      border: '1px solid rgba(255, 255, 255, 0.15)',
                      backgroundColor: 'rgba(0, 0, 0, 0.3)',
                      color: '#f8fafc',
                      fontSize: '13px',
                      fontFamily: 'monospace',
                    }}
                  />
                  <span style={{ fontSize: '11px', color: '#64748b', marginTop: '4px', display: 'block' }}>
                    Spawns as child process and exchanges JSON-RPC 2.0 messages over standard I/O.
                  </span>
                </div>
              ) : (
                <div>
                  <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
                    Server-Sent Events / HTTP Endpoint
                  </label>
                  <input
                    type="text"
                    value={mcpEndpoint}
                    onChange={(e) => setMcpEndpoint(e.target.value)}
                    placeholder="http://localhost:3001/sse"
                    style={{
                      width: '100%',
                      padding: '10px 12px',
                      borderRadius: '8px',
                      border: '1px solid rgba(255, 255, 255, 0.15)',
                      backgroundColor: 'rgba(0, 0, 0, 0.3)',
                      color: '#f8fafc',
                      fontSize: '13px',
                      fontFamily: 'monospace',
                    }}
                  />
                  <span style={{ fontSize: '11px', color: '#64748b', marginTop: '4px', display: 'block' }}>
                    Connects to your local or tunneled Higgsfield MCP SSE endpoint.
                  </span>
                </div>
              )}

              {/* Tool Aliases */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', fontWeight: 500, marginBottom: '4px' }}>
                    Frame Tool Name
                  </label>
                  <input
                    type="text"
                    value={mcpImageTool}
                    onChange={(e) => setMcpImageTool(e.target.value)}
                    placeholder="generate_image"
                    style={{
                      width: '100%',
                      padding: '8px 10px',
                      borderRadius: '6px',
                      border: '1px solid rgba(255, 255, 255, 0.12)',
                      backgroundColor: 'rgba(0, 0, 0, 0.3)',
                      color: '#f8fafc',
                      fontSize: '12px',
                      fontFamily: 'monospace',
                    }}
                  />
                </div>
                <div>
                  <label style={{ display: 'block', fontSize: '12px', fontWeight: 500, marginBottom: '4px' }}>
                    Video Tool Name
                  </label>
                  <input
                    type="text"
                    value={mcpVideoTool}
                    onChange={(e) => setMcpVideoTool(e.target.value)}
                    placeholder="generate_video"
                    style={{
                      width: '100%',
                      padding: '8px 10px',
                      borderRadius: '6px',
                      border: '1px solid rgba(255, 255, 255, 0.12)',
                      backgroundColor: 'rgba(0, 0, 0, 0.3)',
                      color: '#f8fafc',
                      fontSize: '12px',
                      fontFamily: 'monospace',
                    }}
                  />
                </div>
              </div>

              {/* Probe / Connection Info */}
              {status?.media_mcp_status ? (
                <div
                  style={{
                    padding: '12px',
                    borderRadius: '8px',
                    backgroundColor: 'rgba(255, 255, 255, 0.02)',
                    border: '1px solid rgba(255, 255, 255, 0.08)',
                    fontSize: '12px',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
                    {status.media_mcp_status.connected ? (
                      <CheckCircle2 size={14} style={{ color: '#4ade80' }} />
                    ) : (
                      <AlertCircle size={14} style={{ color: '#facc15' }} />
                    )}
                    <span style={{ fontWeight: 600 }}>
                      {status.media_mcp_status.connected ? 'Server Responding' : 'Probe Status'}
                    </span>
                  </div>
                  <div style={{ color: '#94a3b8' }}>{status.media_mcp_status.message}</div>
                  {status.media_mcp_status.tools && status.media_mcp_status.tools.length > 0 ? (
                    <div style={{ marginTop: '6px', color: '#38bdf8', fontSize: '11px' }}>
                      Discovered Tools: {status.media_mcp_status.tools.join(', ')}
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          )}
        </div>

        {/* Footer */}
        <div
          style={{
            padding: '16px 24px',
            borderTop: '1px solid rgba(255, 255, 255, 0.08)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            backgroundColor: 'rgba(0, 0, 0, 0.25)',
          }}
        >
          <div style={{ display: 'flex', gap: '8px' }}>
            {activeTab === 'llm' ? (
              <button
                type="button"
                onClick={() => void fetchStatus(true)}
                disabled={isLoading}
                style={{
                  padding: '8px 14px',
                  fontSize: '12px',
                  background: 'rgba(255, 255, 255, 0.06)',
                  border: '1px solid rgba(255, 255, 255, 0.15)',
                  borderRadius: '8px',
                  color: '#cbd5e1',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                }}
              >
                {isLoading ? <Loader2 size={13} className="btn-spinner" /> : <RefreshCw size={13} />}
                Live Check All
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void handleTestMCP()}
                disabled={testingMCP}
                style={{
                  padding: '8px 14px',
                  fontSize: '12px',
                  background: 'rgba(255, 255, 255, 0.06)',
                  border: '1px solid rgba(255, 255, 255, 0.15)',
                  borderRadius: '8px',
                  color: '#cbd5e1',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                }}
              >
                {testingMCP ? <Loader2 size={13} className="btn-spinner" /> : <Server size={13} />}
                Test MCP Connection
              </button>
            )}
          </div>

          <div style={{ display: 'flex', gap: '10px' }}>
            {activeTab === 'mcp' ? (
              <button
                type="button"
                onClick={() => void handleSaveMCP()}
                disabled={isSaving}
                style={{
                  padding: '8px 18px',
                  fontSize: '13px',
                  fontWeight: 500,
                  background: '#38bdf8',
                  border: 'none',
                  borderRadius: '8px',
                  color: '#090a0f',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                }}
              >
                {isSaving ? <Loader2 size={13} className="btn-spinner" /> : null}
                Save MCP Config
              </button>
            ) : null}
            <button
              type="button"
              onClick={onClose}
              style={{
                padding: '8px 18px',
                fontSize: '13px',
                fontWeight: 500,
                background: 'rgba(255, 255, 255, 0.1)',
                border: 'none',
                borderRadius: '8px',
                color: '#f8fafc',
                cursor: 'pointer',
              }}
            >
              Done
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
