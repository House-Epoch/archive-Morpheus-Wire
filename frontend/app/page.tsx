'use client';

import { useState, useCallback, useEffect } from 'react';
import {
  Image as ImageIcon,
  Video,
  MessageSquare,
  Volume2,
  Check,
  Copy,
  Download,
  Terminal,
  Zap,
  LayoutGrid,
  History,
  Settings,
  FileText,
  Sparkles,
  Activity,
  Clock,
  ChevronRight,
  X,
  LogOut,
} from 'lucide-react';
import { useAuth, LoginForm } from '@/components/auth';

// Types
type GeneratorType = 'image' | 'video' | 'dialogue' | 'sound';
type Status = 'idle' | 'staging' | 'generating' | 'completed' | 'error';
type ProgressStatus = 'pending' | 'running' | 'completed' | 'error';
type SidebarView = 'main' | 'history';

interface GeneratorConfig {
  id: GeneratorType;
  label: string;
  icon: typeof ImageIcon;
  cost: number;
  description: string;
}

interface HistorySession {
  id: string;
  created_at: string;
  input_type: string;
  input_preview: string;
  generators_run: string[];
  status: string;
  total_cost: number;
}

const GENERATORS: GeneratorConfig[] = [
  { id: 'image', label: 'Image Prompts', icon: ImageIcon, cost: 0.0045, description: 'Visual poetry' },
  { id: 'video', label: 'Video Prompts', icon: Video, cost: 0.0035, description: 'Motion choreography' },
  { id: 'dialogue', label: 'Dialogue', icon: MessageSquare, cost: 0.0028, description: 'Voice scores' },
  { id: 'sound', label: 'Sound', icon: Volume2, cost: 0.0035, description: 'Sonic landscapes' },
];

const STAGING_COST = 0.0008;

// Components
const PaneHeader = ({ title, icon: Icon, actions }: { title: string; icon?: typeof ImageIcon; actions?: React.ReactNode }) => (
  <div className="h-10 border-b border-white/5 bg-[#0B0F19] flex items-center justify-between px-4 select-none shrink-0">
    <div className="flex items-center gap-2 text-slate-400">
      {Icon && <Icon className="w-4 h-4" />}
      <span className="text-xs font-semibold tracking-wide uppercase">{title}</span>
    </div>
    {actions && <div className="flex items-center gap-2">{actions}</div>}
  </div>
);

const IconButton = ({ icon: Icon, active, onClick }: { icon: typeof ImageIcon; active?: boolean; onClick?: () => void }) => (
  <button
    onClick={onClick}
    className={`p-2 rounded-lg transition-colors duration-200 ${
      active ? 'bg-indigo-500/10 text-indigo-400' : 'text-slate-500 hover:text-slate-300 hover:bg-white/5'
    }`}
  >
    <Icon className="w-5 h-5" />
  </button>
);

const TerminalLog = ({ logs }: { logs: { id: string; msg: string; status: ProgressStatus; time: string }[] }) => (
  <div className="flex-1 bg-[#05080F] p-4 font-mono text-xs overflow-y-auto space-y-2">
    {logs.map((log) => (
      <div key={log.id} className="flex items-start gap-2">
        <span className="text-slate-600">[{log.time}]</span>
        <span className={`${
          log.status === 'running' ? 'text-blue-400' :
          log.status === 'completed' ? 'text-emerald-400' :
          log.status === 'error' ? 'text-red-400' : 'text-slate-400'
        }`}>
          {log.msg}
        </span>
        {log.status === 'running' && <span className="w-1.5 h-3 bg-blue-400 animate-pulse inline-block" />}
      </div>
    ))}
    {logs.length === 0 && <div className="text-slate-700 italic">Waiting for job...</div>}
  </div>
);

export default function Home() {
  const { user, loading, signOut } = useAuth();

  const [inputType, setInputType] = useState<'text' | 'json'>('text');
  const [textContent, setTextContent] = useState('');
  const [jsonContent, setJsonContent] = useState('');
  const [selectedGens, setSelectedGens] = useState<GeneratorType[]>(['image', 'video', 'sound', 'dialogue']);
  const [status, setStatus] = useState<Status>('idle');
  const [logs, setLogs] = useState<{ id: string; msg: string; status: ProgressStatus; time: string }[]>([]);
  const [activeOutputTab, setActiveOutputTab] = useState<GeneratorType>('image');
  const [activeOutputFormat, setActiveOutputFormat] = useState<'json' | 'markdown'>('markdown');
  const [outputs, setOutputs] = useState<Record<string, { json: any; markdown: string }>>({});
  const [totalCost, setTotalCost] = useState<number>(0);
  const [error, setError] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);

  // Sidebar & History
  const [sidebarView, setSidebarView] = useState<SidebarView>('main');

  // Show loading state
  if (loading) {
    return (
      <div className="min-h-screen bg-[#020617] flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-t-2 border-b-2 border-indigo-500"></div>
      </div>
    );
  }

  // Show login form if not authenticated
  if (!user) {
    return <LoginForm />;
  }
  const [historySessions, setHistorySessions] = useState<HistorySession[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  const currentContent = inputType === 'text' ? textContent : jsonContent;

  const estimatedCost = (
    (inputType === 'text' ? STAGING_COST : 0) +
    selectedGens.reduce((acc, id) => acc + (GENERATORS.find(g => g.id === id)?.cost || 0), 0)
  ).toFixed(4);

  // Load history on mount
  useEffect(() => {
    loadHistory();
  }, []);

  const loadHistory = async () => {
    setHistoryLoading(true);
    try {
      const response = await fetch('/api/cinepro/history?limit=20&offset=0');
      if (response.ok) {
        const data = await response.json();
        setHistorySessions(data.sessions || []);
      }
    } catch (err) {
      console.error('Failed to load history:', err);
    } finally {
      setHistoryLoading(false);
    }
  };

  const loadSession = async (id: string) => {
    try {
      const response = await fetch(`/api/cinepro/session/${id}`);
      if (!response.ok) throw new Error('Failed to load session');

      const data = await response.json();

      // Populate outputs
      const newOutputs: Record<string, { json: any; markdown: string }> = {};
      if (data.outputs) {
        for (const [genId, output] of Object.entries(data.outputs)) {
          const out = output as any;
          newOutputs[genId as GeneratorType] = {
            json: out.content_json || out,
            markdown: out.content_markdown || JSON.stringify(out, null, 2),
          };
        }
      }

      // Set active tab to first available output
      const availableGens = Object.keys(newOutputs) as GeneratorType[];

      // Update all state together
      setOutputs(newOutputs);
      setTotalCost(data.costs?.total_cost || 0);
      setSessionId(id);
      setSidebarView('main');

      if (availableGens.length > 0) {
        setSelectedGens(availableGens);
        setActiveOutputTab(availableGens[0]);
      }

      // Set status last to trigger re-render with all data ready
      setStatus('completed');

      addLog('load', `Loaded session ${id.slice(0, 8)}...`, 'completed');
      console.log('Loaded outputs:', newOutputs);
      console.log('Available gens:', availableGens);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load session');
    }
  };

  const addLog = useCallback((id: string, msg: string, logStatus: ProgressStatus) => {
    const time = new Date().toLocaleTimeString([], { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
    setLogs(prev => {
      const existing = prev.findIndex(l => l.id === id);
      if (existing >= 0) {
        const updated = [...prev];
        updated[existing] = { id, msg, status: logStatus, time };
        return updated;
      }
      return [...prev, { id, msg, status: logStatus, time }];
    });
  }, []);

  const handleGenerate = async () => {
    if (!currentContent.trim()) {
      setError('Please enter some content');
      return;
    }

    setStatus('staging');
    setError(null);
    setLogs([]);
    setOutputs({});
    setSessionId(null);
    addLog('init', 'Initializing pipeline...', 'completed');
    addLog('staging', 'Running NLP Staging Processor...', 'running');

    try {
      const response = await fetch('/api/cinepro/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          content: inputType === 'json' ? JSON.parse(currentContent) : currentContent,
          input_type: inputType,
          generators: selectedGens,
        }),
      });

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        throw new Error(errData.detail || `Generation failed: ${response.statusText}`);
      }

      addLog('staging', 'Staging complete', 'completed');
      setStatus('generating');

      selectedGens.forEach(id => addLog(id, `Generating ${id} assets...`, 'running'));

      const data = await response.json();

      // Save session ID
      if (data.session_id) {
        setSessionId(data.session_id);
      }

      // Process outputs
      const newOutputs: Record<string, { json: any; markdown: string }> = {};
      for (const genId of selectedGens) {
        const output = data.outputs?.[genId];
        if (output) {
          newOutputs[genId] = {
            json: output.content_json || output,
            markdown: output.content_markdown || JSON.stringify(output, null, 2),
          };
          addLog(genId, `${genId} generation complete`, 'completed');
        }
      }

      setOutputs(newOutputs);
      setTotalCost(data.costs?.total?.cost || 0);
      setStatus('completed');
      if (selectedGens.length > 0) setActiveOutputTab(selectedGens[0]);

      // Refresh history
      loadHistory();

    } catch (err) {
      setError(err instanceof Error ? err.message : 'An error occurred');
      setStatus('error');
      addLog('error', err instanceof Error ? err.message : 'Pipeline failed', 'error');
    }
  };

  const handleCopy = async () => {
    const output = outputs[activeOutputTab];
    if (output) {
      const content = activeOutputFormat === 'json'
        ? JSON.stringify(output.json, null, 2)
        : output.markdown;
      await navigator.clipboard.writeText(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleDownload = () => {
    const output = outputs[activeOutputTab];
    if (output) {
      const content = activeOutputFormat === 'json'
        ? JSON.stringify(output.json, null, 2)
        : output.markdown;
      const ext = activeOutputFormat === 'json' ? 'json' : 'md';
      const blob = new Blob([content], { type: 'text/plain' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${activeOutputTab}_output.${ext}`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }
  };

  const handleNewSession = () => {
    setTextContent('');
    setJsonContent('');
    setOutputs({});
    setLogs([]);
    setStatus('idle');
    setError(null);
    setSessionId(null);
    setTotalCost(0);
  };

  const formatDate = (dateStr: string) => {
    const date = new Date(dateStr);
    const now = new Date();
    const diffMs = now.getTime() - date.getTime();
    const diffMins = Math.floor(diffMs / 60000);
    const diffHours = Math.floor(diffMs / 3600000);
    const diffDays = Math.floor(diffMs / 86400000);

    if (diffMins < 1) return 'Just now';
    if (diffMins < 60) return `${diffMins}m ago`;
    if (diffHours < 24) return `${diffHours}h ago`;
    if (diffDays < 7) return `${diffDays}d ago`;
    return date.toLocaleDateString();
  };

  return (
    <div className="h-screen bg-[#020617] text-slate-300 flex overflow-hidden font-sans selection:bg-indigo-500/30">

      {/* SIDEBAR */}
      <aside className="w-16 border-r border-white/5 bg-[#0B0F19] flex flex-col items-center py-6 gap-6 z-20">
        <div className="w-10 h-10 bg-indigo-600 rounded-xl flex items-center justify-center shadow-lg shadow-indigo-500/20 mb-4">
          <Terminal className="w-6 h-6 text-white" />
        </div>
        <nav className="flex flex-col gap-2 w-full px-2">
          <IconButton icon={LayoutGrid} active={sidebarView === 'main'} onClick={() => setSidebarView('main')} />
          <IconButton icon={History} active={sidebarView === 'history'} onClick={() => { setSidebarView('history'); loadHistory(); }} />
          <IconButton icon={Settings} />
        </nav>
        <div className="mt-auto flex flex-col items-center gap-2 pb-2">
          <button
            onClick={() => signOut()}
            className="p-2 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
            title="Sign out"
          >
            <LogOut className="w-5 h-5" />
          </button>
          <div
            className="w-8 h-8 rounded-full bg-gradient-to-br from-indigo-500 to-purple-600 ring-1 ring-white/10 flex items-center justify-center text-xs font-bold text-white"
            title={user?.email || 'User'}
          >
            {user?.email?.charAt(0).toUpperCase() || 'U'}
          </div>
        </div>
      </aside>

      {/* HISTORY PANEL (slides in) */}
      {sidebarView === 'history' && (
        <aside className="w-72 border-r border-white/5 bg-[#0B0F19] flex flex-col z-10">
          <div className="h-10 border-b border-white/5 flex items-center justify-between px-4 shrink-0">
            <div className="flex items-center gap-2 text-slate-400">
              <Clock className="w-4 h-4" />
              <span className="text-xs font-semibold tracking-wide uppercase">History</span>
            </div>
            <button onClick={() => setSidebarView('main')} className="text-slate-500 hover:text-white">
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto">
            {historyLoading ? (
              <div className="flex items-center justify-center py-8">
                <Activity className="w-5 h-5 animate-spin text-slate-500" />
              </div>
            ) : historySessions.length === 0 ? (
              <div className="text-center py-8 text-slate-600 text-xs">No sessions yet</div>
            ) : (
              <div className="p-2 space-y-1">
                {historySessions.map((session) => (
                  <button
                    key={session.id}
                    onClick={() => loadSession(session.id)}
                    className={`w-full text-left p-3 rounded-lg border transition-all hover:bg-white/5 ${
                      sessionId === session.id
                        ? 'bg-indigo-500/10 border-indigo-500/30'
                        : 'border-transparent hover:border-white/10'
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className={`text-[10px] font-medium ${
                        session.status === 'completed' ? 'text-emerald-400' :
                        session.status === 'failed' ? 'text-red-400' : 'text-slate-500'
                      }`}>
                        {session.status}
                      </span>
                      <span className="text-[10px] text-slate-600">{formatDate(session.created_at)}</span>
                    </div>
                    <p className="text-xs text-slate-400 line-clamp-2 mb-2">{session.input_preview}</p>
                    <div className="flex items-center justify-between">
                      <div className="flex gap-1">
                        {session.generators_run?.slice(0, 3).map((gen) => (
                          <span key={gen} className="px-1.5 py-0.5 bg-slate-800 rounded text-[9px] text-slate-500">
                            {gen.slice(0, 3)}
                          </span>
                        ))}
                      </div>
                      <span className="text-[10px] text-emerald-500 font-mono">${session.total_cost.toFixed(4)}</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="p-3 border-t border-white/5">
            <button
              onClick={handleNewSession}
              className="w-full py-2 text-xs font-medium text-indigo-400 hover:text-indigo-300 bg-indigo-500/10 hover:bg-indigo-500/20 rounded transition-all"
            >
              + New Session
            </button>
          </div>
        </aside>
      )}

      {/* MAIN */}
      <div className="flex-1 flex flex-col min-w-0">

        {/* TOP BAR */}
        <header className="h-14 border-b border-white/5 bg-[#020617] flex items-center justify-between px-6 shrink-0">
          <div className="flex items-center gap-3">
            <span className="text-sm font-semibold text-white tracking-wide">CineProAgent</span>
            <span className="text-slate-600">/</span>
            <span className="text-sm text-slate-400">
              {sessionId ? `Session ${sessionId.slice(0, 8)}...` : 'New Session'}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={handleNewSession}
              className="px-3 py-1.5 text-xs font-medium text-slate-400 hover:text-white bg-[#0B0F19] hover:bg-white/10 rounded-md border border-white/5 transition-all"
            >
              + New
            </button>
            <div className="flex items-center gap-2 px-3 py-1.5 bg-[#0B0F19] rounded-md border border-white/5">
              <div className={`w-2 h-2 rounded-full ${status === 'error' ? 'bg-red-500' : status === 'completed' ? 'bg-emerald-500' : status === 'idle' ? 'bg-slate-500' : 'bg-blue-500 animate-pulse'} shadow-[0_0_8px_rgba(16,185,129,0.5)]`} />
              <span className="text-xs font-medium text-slate-300">
                {status === 'idle' ? 'Ready' : status === 'error' ? 'Error' : status === 'completed' ? 'Complete' : 'Processing'}
              </span>
            </div>
          </div>
        </header>

        {/* 3-COLUMN GRID */}
        <div className="flex-1 grid grid-cols-12 min-h-0">

          {/* COL 1: SOURCE */}
          <section className="col-span-4 border-r border-white/5 flex flex-col bg-[#05080F]">
            <PaneHeader
              title="Source Material"
              icon={FileText}
              actions={
                <div className="flex bg-[#0B0F19] rounded p-0.5 border border-white/5">
                  <button onClick={() => setInputType('text')} className={`px-2 py-0.5 text-[10px] font-medium rounded transition-all ${inputType === 'text' ? 'bg-indigo-600 text-white' : 'text-slate-500'}`}>TEXT</button>
                  <button onClick={() => setInputType('json')} className={`px-2 py-0.5 text-[10px] font-medium rounded transition-all ${inputType === 'json' ? 'bg-indigo-600 text-white' : 'text-slate-500'}`}>JSON</button>
                </div>
              }
            />
            <div className="flex-1 relative">
              <textarea
                value={currentContent}
                onChange={(e) => inputType === 'text' ? setTextContent(e.target.value) : setJsonContent(e.target.value)}
                className="w-full h-full bg-transparent p-6 font-mono text-sm leading-relaxed resize-none focus:outline-none text-slate-300 placeholder:text-slate-700"
                placeholder={inputType === 'text' ? "Describe your scene..." : '{ "scenes": ... }'}
                spellCheck={false}
              />
              <div className="absolute bottom-3 right-4 text-[10px] font-mono text-slate-600 bg-[#0B0F19]/90 px-2 py-0.5 rounded border border-white/5">
                {currentContent.length} chars
              </div>
            </div>
          </section>

          {/* COL 2: PIPELINE */}
          <section className="col-span-3 border-r border-white/5 flex flex-col bg-[#020617]">
            <PaneHeader title="Pipeline Config" icon={Settings} />

            {/* Generator Toggles */}
            <div className="p-4 space-y-2 border-b border-white/5">
              {GENERATORS.map(gen => {
                const isSelected = selectedGens.includes(gen.id);
                return (
                  <div
                    key={gen.id}
                    onClick={() => {
                      if (isSelected) setSelectedGens(p => p.filter(x => x !== gen.id));
                      else setSelectedGens(p => [...p, gen.id]);
                    }}
                    className={`flex items-center gap-3 p-2.5 rounded-lg cursor-pointer border transition-all duration-200 select-none ${
                      isSelected
                        ? 'bg-indigo-500/10 border-indigo-500/30'
                        : 'bg-[#0B0F19] border-white/5 hover:border-white/10'
                    }`}
                  >
                    <div className={`p-1.5 rounded ${isSelected ? 'bg-indigo-500 text-white' : 'bg-slate-800 text-slate-500'}`}>
                      <gen.icon className="w-3.5 h-3.5" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between">
                        <span className={`text-xs font-medium ${isSelected ? 'text-indigo-200' : 'text-slate-500'}`}>{gen.label}</span>
                        {isSelected && <Check className="w-3 h-3 text-indigo-400" />}
                      </div>
                      <div className="text-[10px] text-slate-600 font-mono mt-0.5">${gen.cost}</div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Run Action */}
            <div className="p-4 border-b border-white/5 bg-[#0B0F19]/30">
              <div className="flex items-end justify-between mb-3">
                <span className="text-[10px] uppercase font-bold text-slate-500 tracking-wider">Estimated Cost</span>
                <span className="text-xl font-mono text-white font-bold tracking-tight">${estimatedCost}</span>
              </div>
              <button
                onClick={handleGenerate}
                disabled={status === 'staging' || status === 'generating'}
                className="w-full flex items-center justify-center gap-2 py-2.5 bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-semibold rounded shadow-lg shadow-indigo-900/20 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
              >
                {status === 'idle' || status === 'completed' || status === 'error' ? (
                  <><Zap className="w-4 h-4 fill-white/20" /> Run Pipeline</>
                ) : (
                  <><Activity className="w-4 h-4 animate-spin" /> Processing...</>
                )}
              </button>
              {error && <div className="mt-2 text-xs text-red-400">{error}</div>}
            </div>

            {/* Terminal */}
            <div className="flex-1 flex flex-col min-h-0">
              <div className="px-4 py-2 bg-[#020617] border-b border-white/5 flex items-center justify-between shrink-0">
                <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">System Log</span>
              </div>
              <TerminalLog logs={logs} />
            </div>
          </section>

          {/* COL 3: ARTIFACTS */}
          <section className="col-span-5 flex flex-col bg-[#05080F]">
            <PaneHeader
              title="Artifact Inspector"
              icon={Sparkles}
              actions={
                <div className="flex items-center gap-2">
                  <button
                    onClick={handleCopy}
                    className={`transition ${copied ? 'text-emerald-400' : 'text-slate-500 hover:text-white'}`}
                    title="Copy to clipboard"
                  >
                    {copied ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                  </button>
                  <button
                    onClick={handleDownload}
                    className="text-slate-500 hover:text-white transition"
                    title="Download file"
                  >
                    <Download className="w-4 h-4" />
                  </button>
                </div>
              }
            />

            {/* Tabs */}
            <div className="flex border-b border-white/5 bg-[#020617] shrink-0">
              {selectedGens.map(id => {
                const gen = GENERATORS.find(g => g.id === id)!;
                const isActive = activeOutputTab === id;
                return (
                  <button
                    key={id}
                    onClick={() => setActiveOutputTab(id)}
                    className={`px-4 py-2.5 text-xs font-medium border-r border-white/5 flex items-center gap-2 transition-colors relative
                      ${isActive ? 'bg-[#05080F] text-indigo-400' : 'text-slate-500 hover:text-slate-300 hover:bg-[#0B0F19]'}`}
                  >
                    {isActive && <div className="absolute top-0 left-0 right-0 h-0.5 bg-indigo-500" />}
                    <gen.icon className="w-3.5 h-3.5" />
                    {gen.label}
                  </button>
                );
              })}
            </div>

            {/* Format Toggle */}
            <div className="h-8 border-b border-white/5 bg-[#0B0F19]/50 flex items-center justify-end px-3 gap-2 shrink-0">
              <button
                onClick={() => setActiveOutputFormat('json')}
                className={`text-[10px] font-bold px-2 py-0.5 rounded ${activeOutputFormat === 'json' ? 'bg-white/10 text-white' : 'text-slate-500'}`}
              >JSON</button>
              <button
                onClick={() => setActiveOutputFormat('markdown')}
                className={`text-[10px] font-bold px-2 py-0.5 rounded ${activeOutputFormat === 'markdown' ? 'bg-white/10 text-white' : 'text-slate-500'}`}
              >MARKDOWN</button>
            </div>

            {/* Content */}
            <div className="flex-1 overflow-auto p-0 font-mono text-xs leading-relaxed">
              {status === 'completed' && outputs[activeOutputTab] ? (
                <div className="p-6">
                  <pre className={`${activeOutputFormat === 'json' ? 'text-emerald-400/90' : 'text-slate-300'} whitespace-pre-wrap`}>
                    {activeOutputFormat === 'json'
                      ? JSON.stringify(outputs[activeOutputTab].json, null, 2)
                      : outputs[activeOutputTab].markdown}
                  </pre>
                </div>
              ) : (
                <div className="h-full flex flex-col items-center justify-center text-slate-600 gap-3 opacity-50">
                  <div className="w-12 h-12 rounded-full bg-white/5 flex items-center justify-center">
                    <Zap className="w-6 h-6" />
                  </div>
                  <span>Awaiting Pipeline Execution</span>
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="h-8 border-t border-white/5 bg-[#020617] flex items-center justify-between px-4 text-[10px] text-slate-600 shrink-0">
              <span>Claude Haiku 4.5 + Grok 4.1</span>
              <span>{status === 'completed' ? `$${totalCost.toFixed(4)}` : activeOutputFormat.toUpperCase()}</span>
            </div>
          </section>

        </div>
      </div>
    </div>
  );
}

