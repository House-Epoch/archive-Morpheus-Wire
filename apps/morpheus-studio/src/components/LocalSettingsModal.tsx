import React, { useEffect, useState } from 'react';
import {
  RotateCcw,
  Server,
  Settings,
  FolderOpen,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Power,
  X,
  FileCode,
  Zap,
} from 'lucide-react';
import { toast } from 'sonner';
import { HiggsfieldAuthorization } from './HiggsfieldAuthorization';

interface LocalSettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

interface LocalSettingsData {
  version?: number;
  app?: {
    name?: string;
    mode?: string;
    theme?: string;
  };
  servers?: {
    vitePort?: number;
    viteHost?: string;
    sidecarPort?: number;
    sidecarHost?: string;
    sidecarEnabled?: boolean;
    pythonPath?: string;
    relaunchTimeoutSeconds?: number;
  };
  llm?: {
    preferredEngine?: string;
    providerId?: string;
    modelId?: string;
    reasoningEffort?: string;
    timeoutSeconds?: number;
  };
  electron?: {
    windowWidth?: number;
    windowHeight?: number;
    minWidth?: number;
    minHeight?: number;
    devTools?: boolean;
  };
  workspace?: {
    databasePath?: string;
    defaultProjectsDir?: string;
  };
  _metadata?: {
    settingsPath?: string;
    resolvedPythonPath?: string;
    isWorkspaceOverride?: boolean;
  };
}

export const LocalSettingsModal: React.FC<LocalSettingsModalProps> = ({ isOpen, onClose }) => {
  const [settings, setSettings] = useState<LocalSettingsData | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isRelaunching, setIsRelaunching] = useState(false);

  const fetchSettings = async () => {
    setIsLoading(true);
    try {
      if (typeof window !== 'undefined' && (window as any).electronAPI?.getSettings) {
        const data = await (window as any).electronAPI.getSettings();
        setSettings(data);
      }
    } catch (err) {
      console.error('Failed to load local settings:', err);
      toast.error('Could not load file settings');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      fetchSettings();
    }
  }, [isOpen]);

  const handleSave = async () => {
    if (!settings) return;
    setIsSaving(true);
    try {
      if (typeof window !== 'undefined' && (window as any).electronAPI?.saveSettings) {
        await (window as any).electronAPI.saveSettings(settings);
        toast.success('File settings saved successfully', {
          description: settings._metadata?.settingsPath || '~/.morpheuswire/settings.json',
        });
      }
    } catch (err) {
      console.error('Failed to save settings:', err);
      toast.error('Failed to save file settings');
    } finally {
      setIsSaving(false);
    }
  };

  const handleRelaunchServers = async () => {
    setIsRelaunching(true);
    toast.info('Relaunching local servers...', {
      description: 'Restarting Vite dev server and checking ports',
    });
    try {
      if (typeof window !== 'undefined' && (window as any).electronAPI?.relaunchServers) {
        const res = await (window as any).electronAPI.relaunchServers();
        if (res?.ok !== false) {
          toast.success('Local servers relaunched successfully!', {
            description: `Active on port ${res?.vitePort || 5173}`,
          });
          fetchSettings();
        } else {
          toast.error('Server relaunch encountered an issue', {
            description: res?.error || 'Check local process permissions',
          });
        }
      }
    } catch (err) {
      console.error('Relaunch failed:', err);
      toast.error('Failed to execute relaunch servers script');
    } finally {
      setIsRelaunching(false);
    }
  };

  const handleRestartApp = async () => {
    if (typeof window !== 'undefined' && (window as any).electronAPI?.restartApp) {
      toast.info('Restarting application...');
      await (window as any).electronAPI.restartApp();
    } else {
      window.location.reload();
    }
  };

  const handleOpenFile = async () => {
    try {
      if (typeof window !== 'undefined' && (window as any).electronAPI?.openSettingsFile) {
        await (window as any).electronAPI.openSettingsFile();
        toast.info('Opened settings file directory in explorer');
      }
    } catch (err) {
      toast.error('Could not open file location');
    }
  };

  if (!isOpen) return null;

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(0, 0, 0, 0.75)',
        backdropFilter: 'blur(4px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 9999,
        padding: '16px',
      }}
    >
      <div
        style={{
          backgroundColor: '#0f172a',
          border: '1px solid #334155',
          borderRadius: '12px',
          width: '100%',
          maxWidth: '680px',
          maxHeight: '90vh',
          display: 'flex',
          flexDirection: 'column',
          boxShadow: '0 25px 50px -12px rgba(0, 0, 0, 0.5)',
          color: '#f8fafc',
          overflow: 'hidden',
        }}
      >
        {/* Header */}
        <div
          style={{
            padding: '16px 20px',
            borderBottom: '1px solid #1e293b',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            backgroundColor: '#1e293b40',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <div
              style={{
                width: '32px',
                height: '32px',
                borderRadius: '8px',
                backgroundColor: 'rgba(56, 189, 248, 0.15)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#38bdf8',
              }}
            >
              <Settings size={18} />
            </div>
            <div>
              <h2 style={{ margin: 0, fontSize: '16px', fontWeight: 600 }}>Local File Settings & Servers</h2>
              <p style={{ margin: 0, fontSize: '12px', color: '#94a3b8' }}>
                Manage local Electron parameters, server ports, and relaunch scripts
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            style={{
              background: 'none',
              border: 'none',
              color: '#94a3b8',
              cursor: 'pointer',
              padding: '6px',
              borderRadius: '6px',
            }}
          >
            <X size={18} />
          </button>
        </div>

        {/* Body Content */}
        <div style={{ padding: '20px', overflowY: 'auto', flex: 1, display: 'flex', flexDirection: 'column', gap: '18px' }}>
          {isLoading ? (
            <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', padding: '40px' }}>
              <Loader2 className="animate-spin" size={24} style={{ color: '#38bdf8' }} />
            </div>
          ) : (
            <>
              {/* Server Control Card */}
              <div
                style={{
                  backgroundColor: '#1e293b80',
                  border: '1px solid #334155',
                  borderRadius: '10px',
                  padding: '16px',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <Server size={16} style={{ color: '#38bdf8' }} />
                    <span style={{ fontWeight: 600, fontSize: '14px' }}>Local Server Controls</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <button
                      type="button"
                      onClick={handleRelaunchServers}
                      disabled={isRelaunching}
                      style={{
                        background: 'linear-gradient(135deg, #0284c7 0%, #0369a1 100%)',
                        border: '1px solid #38bdf8',
                        color: '#ffffff',
                        padding: '6px 14px',
                        borderRadius: '6px',
                        fontSize: '12px',
                        fontWeight: 600,
                        cursor: isRelaunching ? 'not-allowed' : 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '6px',
                      }}
                      title="Run relaunch-servers.ps1 to cleanly restart local servers"
                    >
                      {isRelaunching ? <Loader2 size={13} className="animate-spin" /> : <RotateCcw size={13} />}
                      <span>Relaunch Servers</span>
                    </button>
                    <button
                      type="button"
                      onClick={handleRestartApp}
                      style={{
                        background: 'rgba(239, 68, 68, 0.15)',
                        border: '1px solid rgba(239, 68, 68, 0.4)',
                        color: '#f87171',
                        padding: '6px 12px',
                        borderRadius: '6px',
                        fontSize: '12px',
                        fontWeight: 600,
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '6px',
                      }}
                      title="Restart entire Electron application and windows"
                    >
                      <Power size={13} />
                      <span>Restart App</span>
                    </button>
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '10px' }}>
                  <div style={{ backgroundColor: '#0f172a', padding: '10px 12px', borderRadius: '8px', border: '1px solid #1e293b' }}>
                    <div style={{ fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Vite Dev Server</div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', fontWeight: 600, color: '#4ade80' }}>
                      <CheckCircle2 size={14} />
                      <span>Port {settings?.servers?.vitePort || 5173}</span>
                    </div>
                  </div>

                  <div style={{ backgroundColor: '#0f172a', padding: '10px 12px', borderRadius: '8px', border: '1px solid #1e293b' }}>
                    <div style={{ fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Sidecar Engine</div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', fontWeight: 500, color: settings?.servers?.sidecarEnabled ? '#4ade80' : '#94a3b8' }}>
                      {settings?.servers?.sidecarEnabled ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
                      <span>{settings?.servers?.sidecarEnabled ? `Port ${settings?.servers?.sidecarPort || 8002}` : 'CLI Direct (Off)'}</span>
                    </div>
                  </div>

                  <div style={{ backgroundColor: '#0f172a', padding: '10px 12px', borderRadius: '8px', border: '1px solid #1e293b' }}>
                    <div style={{ fontSize: '11px', color: '#94a3b8', marginBottom: '4px' }}>Antigravity CLI</div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', fontWeight: 600, color: '#38bdf8' }}>
                      <Zap size={14} />
                      <span>Gemini 3.8 Flash</span>
                    </div>
                  </div>
                </div>
              </div>

              {/* Higgsfield Media Provider & Account */}
              <div
                style={{
                  backgroundColor: '#1e293b80',
                  border: '1px solid #334155',
                  borderRadius: '10px',
                  padding: '16px',
                }}
              >
                <div style={{ fontWeight: 600, fontSize: '14px', marginBottom: '12px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Zap size={16} style={{ color: '#38bdf8' }} />
                  <span>Higgsfield Media Provider</span>
                </div>
                <HiggsfieldAuthorization />
              </div>

              {/* Server Ports & Config */}
              <div
                style={{
                  backgroundColor: '#1e293b80',
                  border: '1px solid #334155',
                  borderRadius: '10px',
                  padding: '16px',
                }}
              >
                <div style={{ fontWeight: 600, fontSize: '14px', marginBottom: '12px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <FileCode size={16} style={{ color: '#38bdf8' }} />
                  <span>Port & Process Settings</span>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '14px', marginBottom: '14px' }}>
                  <div>
                    <label style={{ display: 'block', fontSize: '12px', color: '#cbd5e1', marginBottom: '4px' }}>
                      Vite Web Server Port
                    </label>
                    <input
                      type="number"
                      value={settings?.servers?.vitePort ?? 5173}
                      onChange={(e) =>
                        setSettings((prev) =>
                          prev
                            ? {
                                ...prev,
                                servers: {
                                  ...prev.servers,
                                  vitePort: parseInt(e.target.value) || 5173,
                                },
                              }
                            : null
                        )
                      }
                      style={{
                        width: '100%',
                        backgroundColor: '#0f172a',
                        border: '1px solid #334155',
                        borderRadius: '6px',
                        padding: '8px 10px',
                        color: '#f8fafc',
                        fontSize: '13px',
                      }}
                    />
                  </div>

                  <div>
                    <label style={{ display: 'block', fontSize: '12px', color: '#cbd5e1', marginBottom: '4px' }}>
                      Sidecar Engine Port
                    </label>
                    <input
                      type="number"
                      value={settings?.servers?.sidecarPort ?? 8002}
                      onChange={(e) =>
                        setSettings((prev) =>
                          prev
                            ? {
                                ...prev,
                                servers: {
                                  ...prev.servers,
                                  sidecarPort: parseInt(e.target.value) || 8002,
                                },
                              }
                            : null
                        )
                      }
                      style={{
                        width: '100%',
                        backgroundColor: '#0f172a',
                        border: '1px solid #334155',
                        borderRadius: '6px',
                        padding: '8px 10px',
                        color: '#f8fafc',
                        fontSize: '13px',
                      }}
                    />
                  </div>
                </div>

                <div style={{ marginBottom: '12px' }}>
                  <label style={{ display: 'block', fontSize: '12px', color: '#cbd5e1', marginBottom: '4px' }}>
                    Python Interpreter Path
                  </label>
                  <input
                    type="text"
                    value={settings?.servers?.pythonPath ?? 'auto'}
                    onChange={(e) =>
                      setSettings((prev) =>
                        prev
                          ? {
                              ...prev,
                              servers: {
                                ...prev.servers,
                                pythonPath: e.target.value,
                              },
                            }
                          : null
                      )
                    }
                    placeholder="auto (uses .venv/Scripts/python.exe)"
                    style={{
                      width: '100%',
                      backgroundColor: '#0f172a',
                      border: '1px solid #334155',
                      borderRadius: '6px',
                      padding: '8px 10px',
                      color: '#f8fafc',
                      fontSize: '13px',
                      fontFamily: 'monospace',
                    }}
                  />
                  {settings?._metadata?.resolvedPythonPath && (
                    <div style={{ fontSize: '11px', color: '#64748b', marginTop: '4px' }}>
                      Resolved: {settings._metadata.resolvedPythonPath}
                    </div>
                  )}
                </div>

                <div>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontSize: '13px', color: '#cbd5e1' }}>
                    <input
                      type="checkbox"
                      checked={Boolean(settings?.servers?.sidecarEnabled)}
                      onChange={(e) =>
                        setSettings((prev) =>
                          prev
                            ? {
                                ...prev,
                                servers: {
                                  ...prev.servers,
                                  sidecarEnabled: e.target.checked,
                                },
                              }
                            : null
                        )
                      }
                      style={{ borderRadius: '4px' }}
                    />
                    <span>Enable local background Python sidecar server on startup</span>
                  </label>
                </div>
              </div>

              {/* File Location Card */}
              <div
                style={{
                  backgroundColor: '#0b1120',
                  border: '1px dashed #334155',
                  borderRadius: '10px',
                  padding: '14px 16px',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                }}
              >
                <div>
                  <div style={{ fontSize: '11px', color: '#94a3b8', marginBottom: '2px' }}>Configuration File Path</div>
                  <div style={{ fontSize: '12px', fontFamily: 'monospace', color: '#cbd5e1', wordBreak: 'break-all' }}>
                    {settings?._metadata?.settingsPath || 'C:\\Users\\...\\.morpheuswire\\settings.json'}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleOpenFile}
                  style={{
                    backgroundColor: 'rgba(56, 189, 248, 0.1)',
                    border: '1px solid rgba(56, 189, 248, 0.3)',
                    color: '#38bdf8',
                    padding: '6px 12px',
                    borderRadius: '6px',
                    fontSize: '12px',
                    fontWeight: 500,
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    whiteSpace: 'nowrap',
                  }}
                >
                  <FolderOpen size={14} />
                  <span>Open Folder</span>
                </button>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div
          style={{
            padding: '14px 20px',
            borderTop: '1px solid #1e293b',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            backgroundColor: '#1e293b40',
          }}
        >
          <div style={{ fontSize: '12px', color: '#64748b' }}>
            Changes in file settings take effect on restart or relaunch.
          </div>
          <div style={{ display: 'flex', gap: '10px' }}>
            <button
              type="button"
              onClick={onClose}
              style={{
                backgroundColor: 'transparent',
                border: '1px solid #334155',
                color: '#94a3b8',
                padding: '6px 14px',
                borderRadius: '6px',
                fontSize: '13px',
                cursor: 'pointer',
              }}
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleSave}
              disabled={isSaving}
              style={{
                backgroundColor: '#0284c7',
                border: 'none',
                color: '#ffffff',
                padding: '6px 16px',
                borderRadius: '6px',
                fontSize: '13px',
                fontWeight: 600,
                cursor: isSaving ? 'not-allowed' : 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
              }}
            >
              {isSaving && <Loader2 size={13} className="animate-spin" />}
              <span>Save File Settings</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
