import { useState, useRef } from 'react';
import { toast } from 'sonner';
import { useMorpheusStore } from '../store';
import {
  Sparkles,
  Clapperboard,
  Film,
  BookOpen,
  Tv,
  Image as ImageIcon,
  Upload,
  CheckCircle,
  ArrowRight,
  ArrowLeft,
  Loader2,
  FolderOpen,
  X,
  Play,
  RotateCcw,
} from 'lucide-react';
import { useOverlayLock } from '../hooks/useOverlayLock';
import type { Project, MediaStyle, ProjectScope } from '../types';

interface ConversationalIntakeModalProps {
  onClose: () => void;
  onProjectReady?: (project: Project) => void;
}

interface IntakeState {
  projectName: string;
  premise: string;
  scope: ProjectScope;
  style: MediaStyle;
  aspectRatio: string;
  targetDir: string;
  referenceFiles: Array<{ name: string; path?: string; previewUrl: string }>;
  proofsGenerated: boolean;
  generatedAssets: string[];
}

const SCOPES: Array<{ id: ProjectScope; name: string; desc: string; icon: React.ElementType }> = [
  { id: 'film', name: 'Cinematic Film', desc: 'Widescreen cinematic narrative with dialogue, frames, and video clips.', icon: Film },
  { id: 'short_story', name: 'Episodic Short', desc: 'Focused dramatic short film with tight narrative beats.', icon: Tv },
  { id: 'comic', name: 'Graphic Comic', desc: 'Multi-panel story pages with inked artwork, balloons, and SFX.', icon: BookOpen },
  { id: 'trailer', name: 'Teaser / Trailer', desc: 'High-impact rhythmic montage designed for teasers.', icon: Clapperboard },
];

const STYLES: Array<{ id: MediaStyle; name: string; desc: string }> = [
  { id: 'live_clear', name: 'Live Clear', desc: 'Ultra-crisp modern live action cinematography' },
  { id: 'chiaroscuro_live', name: 'Neo-Noir Chiaroscuro', desc: 'Moody high-contrast lighting with practical glows' },
  { id: 'new_digital_anime', name: 'New Digital Anime', desc: 'High-fidelity polished anime linework and vibrant palettes' },
  { id: 'chiaroscuro_3d', name: '3D Rendered Realism', desc: 'High-contrast stylized 3D worlds and night atmosphere' },
  { id: 'claymation', name: 'Claymation', desc: 'Stop-motion clay sculpting with tactile studio depth' },
];

export function ConversationalIntakeModal({ onClose, onProjectReady }: ConversationalIntakeModalProps) {
  useOverlayLock('conversational-intake', true);

  const { selectProject, setCurrentView, projects, setProjects } = useMorpheusStore();
  const [step, setStep] = useState<number>(1);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [progressMsg, setProgressMsg] = useState<string>('');
  const [progressPct, setProgressPct] = useState<number>(0);

  const [state, setState] = useState<IntakeState>({
    projectName: '',
    premise: '',
    scope: 'film',
    style: 'live_clear',
    aspectRatio: '16:9',
    targetDir: '',
    referenceFiles: [],
    proofsGenerated: false,
    generatedAssets: [],
  });

  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleSelectFolder = async () => {
    if (typeof window !== 'undefined' && window.electronAPI) {
      const selected = await window.electronAPI.selectDirectory();
      if (selected) {
        setState((prev) => ({ ...prev, targetDir: selected }));
      }
    }
  };

  const handleFileDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    if (e.dataTransfer.files) {
      const added = Array.from(e.dataTransfer.files).map((file) => ({
        name: file.name,
        previewUrl: URL.createObjectURL(file),
      }));
      setState((prev) => ({ ...prev, referenceFiles: [...prev.referenceFiles, ...added] }));
    }
  };

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files) {
      const added = Array.from(e.target.files).map((file) => ({
        name: file.name,
        previewUrl: URL.createObjectURL(file),
      }));
      setState((prev) => ({ ...prev, referenceFiles: [...prev.referenceFiles, ...added] }));
    }
  };

  const handleStartProject = async () => {
    if (!state.projectName.trim()) {
      toast.error('Please enter a project name first.');
      return;
    }
    if (typeof window === 'undefined' || !window.electronAPI) {
      toast.error('Local project creation requires the Morpheus Studio desktop app.');
      return;
    }
    setIsProcessing(true);
    try {
      const initResult = await window.electronAPI.initProject({
        targetDir: state.targetDir || undefined,
        name: state.projectName.trim(),
        scope: state.scope,
        style: state.style,
        prompt: state.premise,
      });
      const targetDir = initResult?.targetDir || initResult?.root || state.targetDir;
      if (!targetDir) throw new Error(initResult?.error || 'Failed to initialize project directory.');
      const snapshot = await window.electronAPI.getWorkspaceSnapshot(targetDir);
      const manifest = snapshot?.project || { id: `local_${Date.now()}`, name: state.projectName.trim() };
      const localProject: Project = {
        id: manifest.id,
        name: manifest.name,
        description: state.premise || `Project: ${state.projectName.trim()}`,
        status: 'init' as any,
        progress: 0,
        creativityLevel: 'balanced' as any,
        createdAt: new Date(),
        updatedAt: new Date(),
        projectScope: state.scope,
        projectScopes: [state.scope],
        beatBudget: 15 as any,
        generationMode: 'balanced' as any,
        mediaStyle: state.style,
        localPath: targetDir,
      };
      setProjects([localProject, ...projects.filter((p) => p.id !== localProject.id)]);
      selectProject(localProject);
      useMorpheusStore.getState().hydrateWorkspace(snapshot);
      setCurrentView('project');
      onProjectReady?.(localProject);
      onClose();
      toast.success('Project created. Continue in Morpheus chat to define the story and output.');
    } catch (err: any) {
      toast.error(`Project creation error: ${err?.message || err}`);
    } finally {
      setIsProcessing(false);
    }
  };

  // Launch Stage: Scaffold -> World -> References (Generate Proofs)
  const handleGenerateProofs = async () => {
    if (!state.projectName.trim()) {
      toast.error('Please enter a project name first.');
      return;
    }

    if (typeof window === 'undefined' || !window.electronAPI) {
      toast.error('Local pipeline execution requires the Morpheus Studio desktop app.');
      return;
    }

    let targetDir = state.targetDir;
    const folderName = targetDir
      ? targetDir.split(/[/\\]/).filter(Boolean).pop() || 'Untitled Project'
      : state.projectName.trim();

    setIsProcessing(true);
    setProgressMsg('Scaffolding local project and authoring story world...');
    setProgressPct(15);

    try {
      // 1. Initialize project deterministically in projects/
      const initResult = await window.electronAPI.initProject({
        targetDir: targetDir || undefined,
        name: folderName,
        scope: state.scope,
        style: state.style,
        prompt: state.premise,
      });

      targetDir = initResult?.targetDir || initResult?.root || targetDir;
      if (!targetDir) {
        throw new Error(initResult?.error || 'Failed to initialize project directory.');
      }
      setState((prev) => ({ ...prev, targetDir }));

      // Listen for progress events
      const cleanup = window.electronAPI.onPipelineProgress((data) => {
        setProgressMsg(data.message);
        setProgressPct(data.percent);
      });

      // 2. Author world & scenes
      setProgressMsg('Authoring cast, locations, and narrative structure...');
      await window.electronAPI.runPipelineStage(targetDir, 'world');

      setProgressMsg('Directing shots and generating visual proof sheets...');
      await window.electronAPI.runPipelineStage(targetDir, 'shots');

      // 3. Generate references / ingredient proofs
      setProgressMsg('Generating character turnarounds and location visual proofs...');
      await window.electronAPI.runPipelineStage(targetDir, 'references');

      cleanup();

      // Read snapshot to get generated proofs
      const snapshot = await window.electronAPI.getWorkspaceSnapshot(targetDir);
      const proofImages = (snapshot?.entities || [])
        .map((e: any) => e.imageUrl)
        .filter(Boolean);

      setState((prev) => ({
        ...prev,
        proofsGenerated: true,
        generatedAssets: proofImages,
      }));

      setStep(5);
      toast.success('Visual proofs & cast ingredients generated successfully!');
    } catch (err: any) {
      console.error('Failed to generate proofs:', err);
      toast.error(`Generation error: ${err?.message || err}`);
    } finally {
      setIsProcessing(false);
    }
  };

  // Launch Full Framing & Render
  const handleLaunchProduction = async () => {
    if (typeof window === 'undefined' || !window.electronAPI || !state.targetDir) return;

    setIsProcessing(true);
    setProgressMsg('Rendering storyboard keyframes conditioned on approved proofs...');
    setProgressPct(60);

    try {
      const cleanup = window.electronAPI.onPipelineProgress((data) => {
        setProgressMsg(data.message);
        setProgressPct(data.percent);
      });

      await window.electronAPI.runPipelineStage(state.targetDir, 'frames');
      cleanup();

      // Open workspace
      const snapshot = await window.electronAPI.getWorkspaceSnapshot(state.targetDir);
      const manifest = snapshot?.project || {
        id: `local_${Date.now()}`,
        name: state.targetDir.split(/[/\\]/).filter(Boolean).pop() || 'Local Project',
      };

      const localProject: Project = {
        id: manifest.id,
        name: manifest.name,
        description: state.premise || `Project: ${state.projectName}`,
        status: 'timeline_review' as any,
        progress: 85,
        creativityLevel: 'balanced' as any,
        createdAt: new Date(),
        updatedAt: new Date(),
        projectScope: state.scope,
        projectScopes: [state.scope],
        beatBudget: 15 as any,
        generationMode: 'balanced' as any,
        mediaStyle: state.style,
        localPath: state.targetDir,
      };

      setProjects([localProject, ...projects.filter((p) => p.id !== localProject.id)]);
      selectProject(localProject);
      useMorpheusStore.getState().hydrateWorkspace(snapshot);
      setCurrentView('project');

      if (onProjectReady) onProjectReady(localProject);
      onClose();
      toast.success('Media production launched successfully!');
    } catch (err: any) {
      console.error('Failed to launch production:', err);
      toast.error(`Production error: ${err?.message || err}`);
    } finally {
      setIsProcessing(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-md p-4 animate-in fade-in duration-200">
      <div className="relative w-full max-w-3xl rounded-2xl bg-[#0e1017] border border-white/10 shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-white/10 px-6 py-4 bg-white/[0.02]">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-tr from-amber-500 to-amber-300 text-black shadow-lg">
              <Sparkles size={18} />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white tracking-wide">Morpheus Creative Discovery</h2>
              <p className="text-xs text-zinc-400">Conversational intent, ingredient proofing & media launch</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-400 hover:text-white hover:bg-white/10 transition-colors"
          >
            <X size={18} />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {/* Step 1: Name-first project intake */}
          {step === 1 && (
            <div className="space-y-4 animate-in fade-in">
              <div className="space-y-1">
                <span className="text-xs font-semibold uppercase tracking-wider text-amber-400">Step 1 of 4</span>
                <h3 className="text-lg font-medium text-white">Start with a project name</h3>
                <p className="text-sm text-zinc-400">
                  Name the project now. Scope, style, and output can be refined conversationally after it opens.
                </p>
              </div>

              <input
                aria-label="Project name"
                value={state.projectName}
                onChange={(e) => setState((prev) => ({ ...prev, projectName: e.target.value }))}
                placeholder="e.g. The Orchid and the Florist"
                className="w-full rounded-xl bg-black/40 border border-white/10 p-3.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-amber-400/60 focus:ring-1 focus:ring-amber-400/60 transition-all"
              />

              <label className="text-xs font-medium text-zinc-300 block">Initial context <span className="text-zinc-500">(optional)</span></label>

              <textarea
                value={state.premise}
                onChange={(e) => setState((prev) => ({ ...prev, premise: e.target.value }))}
                placeholder="Add a premise or source note, or leave this for the project conversation."
                rows={4}
                className="w-full rounded-xl bg-black/40 border border-white/10 p-3.5 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-amber-400/60 focus:ring-1 focus:ring-amber-400/60 transition-all resize-none"
              />

              <div className="flex flex-wrap gap-2 pt-1">
                <span className="text-xs text-zinc-500 self-center">Ideas:</span>
                {[
                  'Cyberpunk Noir Heist',
                  'Deep Space Salvage Expedition',
                  'Dark Supernatural Mystery',
                  'Dystopian Samurai Tale',
                ].map((idea) => (
                  <button
                    key={idea}
                    type="button"
                    onClick={() => setState((prev) => ({ ...prev, premise: idea }))}
                    className="text-xs rounded-full px-3 py-1 bg-white/5 border border-white/10 text-zinc-300 hover:bg-white/10 hover:text-white transition-colors"
                  >
                    {idea}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Step 2: Scope & Ratio */}
          {step === 2 && (
            <div className="space-y-4 animate-in fade-in">
              <div className="space-y-1">
                <span className="text-xs font-semibold uppercase tracking-wider text-amber-400">Step 2 of 4</span>
                <h3 className="text-lg font-medium text-white">What format & framing do you want?</h3>
                <p className="text-sm text-zinc-400">Select the media format and framing for this project.</p>
              </div>

              <div className="grid grid-cols-2 gap-3">
                {SCOPES.map((sc) => {
                  const Icon = sc.icon;
                  const active = state.scope === sc.id;
                  return (
                    <button
                      key={sc.id}
                      type="button"
                      onClick={() => setState((prev) => ({ ...prev, scope: sc.id }))}
                      className={`flex flex-col items-start p-4 rounded-xl border text-left transition-all ${
                        active
                          ? 'bg-amber-400/10 border-amber-400/60 text-white shadow-sm'
                          : 'bg-white/[0.02] border-white/10 text-zinc-400 hover:bg-white/5 hover:text-zinc-200'
                      }`}
                    >
                      <div className="flex items-center gap-2 mb-1.5">
                        <Icon size={16} className={active ? 'text-amber-400' : 'text-zinc-400'} />
                        <span className="text-sm font-semibold text-white">{sc.name}</span>
                      </div>
                      <p className="text-xs text-zinc-400 leading-relaxed">{sc.desc}</p>
                    </button>
                  );
                })}
              </div>

              <div className="pt-2">
                <label className="text-xs font-medium text-zinc-300 block mb-2">Aspect Ratio</label>
                <div className="flex gap-2">
                  {['16:9', '9:16', '2.39:1', '4:3'].map((ratio) => (
                    <button
                      key={ratio}
                      type="button"
                      onClick={() => setState((prev) => ({ ...prev, aspectRatio: ratio }))}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                        state.aspectRatio === ratio
                          ? 'bg-amber-400 text-black border-amber-400'
                          : 'bg-white/5 border-white/10 text-zinc-300 hover:bg-white/10'
                      }`}
                    >
                      {ratio}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Step 3: Visual Aesthetic Style */}
          {step === 3 && (
            <div className="space-y-4 animate-in fade-in">
              <div className="space-y-1">
                <span className="text-xs font-semibold uppercase tracking-wider text-amber-400">Step 3 of 4</span>
                <h3 className="text-lg font-medium text-white">How do you want this media to look?</h3>
                <p className="text-sm text-zinc-400">Pick the visual lighting and texture aesthetic.</p>
              </div>

              <div className="grid grid-cols-1 gap-2.5">
                {STYLES.map((st) => {
                  const active = state.style === st.id;
                  return (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => setState((prev) => ({ ...prev, style: st.id }))}
                      className={`flex items-center justify-between p-3.5 rounded-xl border text-left transition-all ${
                        active
                          ? 'bg-amber-400/10 border-amber-400/60 text-white'
                          : 'bg-white/[0.02] border-white/10 text-zinc-400 hover:bg-white/5 hover:text-zinc-200'
                      }`}
                    >
                      <div>
                        <div className="text-sm font-medium text-white">{st.name}</div>
                        <div className="text-xs text-zinc-400">{st.desc}</div>
                      </div>
                      {active && <CheckCircle size={16} className="text-amber-400" />}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Step 4: References & Local Folder */}
          {step === 4 && (
            <div className="space-y-4 animate-in fade-in">
              <div className="space-y-1">
                <span className="text-xs font-semibold uppercase tracking-wider text-amber-400">Step 4 of 4</span>
                <h3 className="text-lg font-medium text-white">Any visual references you currently have?</h3>
                <p className="text-sm text-zinc-400">
                  Upload sketches, photos, or character references. Or leave empty and Morpheus will synthesize them.
                </p>
              </div>

              {/* Folder Selector */}
              <div className="rounded-xl bg-black/40 border border-white/10 p-3.5 flex items-center justify-between">
                <div className="truncate pr-3">
                  <span className="text-xs text-zinc-500 block">Local Project Folder:</span>
                  <span className="text-xs font-mono text-zinc-300 truncate">
                    {state.targetDir || 'Auto (stored in projects/<project_name>)'}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={handleSelectFolder}
                  className="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-xs text-zinc-300 hover:text-white flex items-center gap-1.5 transition-colors shrink-0"
                >
                  <FolderOpen size={13} />
                  Change
                </button>
              </div>

              {/* Upload Dropzone */}
              <div
                onDragOver={(e) => e.preventDefault()}
                onDrop={handleFileDrop}
                onClick={() => fileInputRef.current?.click()}
                className="border-2 border-dashed border-white/15 rounded-xl p-6 text-center hover:border-amber-400/50 hover:bg-white/[0.02] cursor-pointer transition-colors"
              >
                <input
                  type="file"
                  multiple
                  accept="image/*"
                  ref={fileInputRef}
                  onChange={handleFileInput}
                  className="hidden"
                />
                <Upload size={24} className="mx-auto text-zinc-400 mb-2" />
                <p className="text-xs text-zinc-300 font-medium">Click or drag references here</p>
                <p className="text-[11px] text-zinc-500 mt-0.5">PNG, JPG, WEBP (Cast, props, mood, lighting)</p>
              </div>

              {/* Reference list */}
              {state.referenceFiles.length > 0 && (
                <div className="flex flex-wrap gap-2 pt-1">
                  {state.referenceFiles.map((rf, idx) => (
                    <div
                      key={idx}
                      className="flex items-center gap-2 rounded-lg bg-white/5 border border-white/10 px-2.5 py-1.5 text-xs text-zinc-300"
                    >
                      <ImageIcon size={12} className="text-amber-400" />
                      <span className="truncate max-w-[120px]">{rf.name}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Step 5: Proofs & Ingredient Review */}
          {step === 5 && (
            <div className="space-y-4 animate-in fade-in">
              <div className="space-y-1">
                <span className="text-xs font-semibold uppercase tracking-wider text-emerald-400">Proofs Ready</span>
                <h3 className="text-lg font-medium text-white">Cast & Location Ingredients Generated</h3>
                <p className="text-sm text-zinc-400">
                  Here are your character turnarounds and location visual proofs. If they look good, launch production!
                </p>
              </div>

              <div className="grid grid-cols-3 gap-2.5 max-h-[300px] overflow-y-auto p-1">
                {state.generatedAssets.map((url, idx) => (
                  <div key={idx} className="relative aspect-video rounded-lg overflow-hidden border border-white/10 bg-black/40 group">
                    <img src={url} alt="Proof" className="w-full h-full object-cover group-hover:scale-105 transition-transform" />
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Progress Overlay */}
          {isProcessing && (
            <div className="rounded-xl bg-amber-400/5 border border-amber-400/20 p-4 space-y-2 animate-in fade-in">
              <div className="flex items-center justify-between text-xs">
                <span className="text-amber-300 font-medium flex items-center gap-2">
                  <Loader2 size={14} className="animate-spin text-amber-400" />
                  {progressMsg}
                </span>
                <span className="text-zinc-400">{progressPct}%</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-white/10 overflow-hidden">
                <div
                  className="h-full bg-amber-400 transition-all duration-300 rounded-full"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>
          )}
        </div>

        {/* Footer Actions */}
        <div className="flex items-center justify-between border-t border-white/10 px-6 py-4 bg-white/[0.02]">
          {step > 1 && step < 5 ? (
            <button
              type="button"
              disabled={isProcessing}
              onClick={() => setStep((s) => s - 1)}
              className="px-4 py-2 rounded-xl border border-white/10 text-xs font-medium text-zinc-300 hover:bg-white/10 transition-colors flex items-center gap-1.5"
            >
              <ArrowLeft size={14} />
              Back
            </button>
          ) : <div />}

          <div className="flex items-center gap-2">
            {step === 1 ? (
              <button
                type="button"
                disabled={!state.projectName.trim() || isProcessing}
                onClick={handleStartProject}
                className="px-5 py-2 rounded-xl bg-amber-400 hover:bg-amber-300 disabled:opacity-50 text-black text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-md"
              >
                {isProcessing ? <Loader2 size={14} className="animate-spin" /> : <ArrowRight size={14} />}
                Start project
              </button>
            ) : step < 4 && (
              <button
                type="button"
                disabled={step === 1 && !state.projectName.trim()}
                onClick={() => setStep((s) => s + 1)}
                className="px-5 py-2 rounded-xl bg-amber-400 hover:bg-amber-300 disabled:opacity-50 text-black text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-md"
              >
                Continue
                <ArrowRight size={14} />
              </button>
            )}

            {step === 4 && (
              <button
                type="button"
                disabled={isProcessing}
                onClick={handleGenerateProofs}
                className="px-5 py-2 rounded-xl bg-amber-400 hover:bg-amber-300 disabled:opacity-50 text-black text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-md"
              >
                {isProcessing ? (
                  <>
                    <Loader2 size={14} className="animate-spin" />
                    Generating Proofs...
                  </>
                ) : (
                  <>
                    <Sparkles size={14} />
                    Generate Proofs & Ingredients
                  </>
                )}
              </button>
            )}

            {step === 5 && (
              <>
                <button
                  type="button"
                  disabled={isProcessing}
                  onClick={() => setStep(4)}
                  className="px-4 py-2 rounded-xl border border-white/10 text-xs font-medium text-zinc-300 hover:bg-white/10 transition-colors flex items-center gap-1.5"
                >
                  <RotateCcw size={14} />
                  Adjust Inputs
                </button>
                <button
                  type="button"
                  disabled={isProcessing}
                  onClick={handleLaunchProduction}
                  className="px-5 py-2 rounded-xl bg-emerald-400 hover:bg-emerald-300 disabled:opacity-50 text-black text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-md"
                >
                  {isProcessing ? (
                    <>
                      <Loader2 size={14} className="animate-spin" />
                      Rendering Media...
                    </>
                  ) : (
                    <>
                      <Play size={14} />
                      Approve & Launch Media
                    </>
                  )}
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
