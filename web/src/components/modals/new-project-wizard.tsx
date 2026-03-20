'use client';

import { useState, useRef, useEffect, useCallback } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import * as VisuallyHidden from '@radix-ui/react-visually-hidden';
import {
  X, FolderPlus, Upload, FileText, Loader2, CheckCircle2, AlertCircle,
  User, MapPin, Package, Sparkles, Globe
} from 'lucide-react';
import { useStore, useAppStore } from '@/lib/store';
import { fetchAPI, fetchAPIFormData, cn } from '@/lib/utils';
import { toast } from '@/components/toast';

interface NewProjectWizardProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

type WizardStep = 'create' | 'extracting' | 'confirm' | 'building';

interface ExtractedEntity {
  name: string;
  type?: 'character' | 'location' | 'prop';
  type_suggestion?: 'character' | 'location' | 'prop';
  role_hint?: string;
  description?: string;
  mentions?: number;
  selected: boolean;
  tag: string;
}

const TAG_PREFIX: Record<string, string> = {
  character: 'CHAR_',
  location: 'LOC_',
  prop: 'PROP_',
};

function generateTag(name: string, type: string): string {
  const prefix = TAG_PREFIX[type] || '';
  const clean = name.toUpperCase().replace(/[^A-Z0-9]+/g, '_').replace(/^_|_$/g, '');
  return `${prefix}${clean}`;
}

const EXTRACTING_PHRASES = [
  "Reading between the lines...",
  "Finding your protagonist...",
  "Scanning for plot twists...",
  "Mapping the narrative universe...",
  "Cataloging dramatic tension...",
  "Decoding character arcs...",
  "Triangulating story beats...",
  "Cross-referencing subplots...",
  "Profiling the ensemble cast...",
  "Indexing the inciting incidents...",
  "Untangling the B-story...",
  "Checking for Chekhov's guns...",
];

const BUILDING_PHRASES = [
  "Casting your characters...",
  "Scouting locations...",
  "Setting the mood lighting...",
  "Rehearsing the ensemble...",
  "Drafting the director's vision...",
  "Building sets in the imagination...",
  "Tuning the world's physics...",
  "Mixing the color palette...",
  "Calibrating the narrative compass...",
  "Warming up the fog machine...",
  "Rigging the dramatic irony...",
  "Loading the world seed...",
  "Planting story roots...",
  "Polishing the world lens...",
  "Winding up the plot engine...",
];

function useRotatingPhrase(phrases: string[], intervalMs = 3500, active = false) {
  const [index, setIndex] = useState(0);
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => {
      setIndex((i) => (i + 1) % phrases.length);
    }, intervalMs);
    return () => clearInterval(id);
  }, [active, phrases, intervalMs]);
  return phrases[index];
}

const VISUAL_STYLES = [
  { value: 'live_action', label: 'Live Action' },
  { value: 'anime', label: 'Anime' },
  { value: 'animation_2d', label: '2D Animation' },
  { value: 'animation_3d', label: '3D Animation' },
  { value: 'cartoon', label: 'Cartoon' },
  { value: 'claymation', label: 'Claymation' },
] as const;

type VisualStyle = typeof VISUAL_STYLES[number]['value'];

export function NewProjectWizard({ open, onOpenChange }: NewProjectWizardProps) {
  const { setProjectId, setCurrentProject, setWorkspaceMode, addPipelineProcess } = useAppStore();

  // Step 1: Create
  const [name, setName] = useState('');
  const [pitch, setPitch] = useState('');
  const [visualStyle, setVisualStyle] = useState<VisualStyle>('live_action');
  const [files, setFiles] = useState<File[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Wizard state
  const [step, setStep] = useState<WizardStep>('create');
  const [projectId, setLocalProjectId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState(0);
  const [progressMsg, setProgressMsg] = useState('');

  // Step 3: Confirm
  const [entities, setEntities] = useState<{
    characters: ExtractedEntity[];
    locations: ExtractedEntity[];
    props: ExtractedEntity[];
  }>({ characters: [], locations: [], props: [] });

  // Step 4: Building
  const [worldPipelineId, setWorldPipelineId] = useState<string | null>(null);

  // Polling refs
  const pollingRef = useRef(false);
  const pollTimerRef = useRef<NodeJS.Timeout | null>(null);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      pollingRef.current = false;
      if (pollTimerRef.current) clearTimeout(pollTimerRef.current);
    };
  }, []);

  // Reset on open
  useEffect(() => {
    if (open) {
      setStep('create');
      setName('');
      setPitch('');
      setVisualStyle('live_action');
      setFiles([]);
      setError(null);
      setProgress(0);
      setLocalProjectId('');
      setEntities({ characters: [], locations: [], props: [] });
      setWorldPipelineId(null);
    }
  }, [open]);

  // ─── Step 1: Create project + upload + start ingestion ───
  const handleStart = async () => {
    if (!name.trim()) return;
    setError(null);
    setStep('extracting');
    setProgress(0.05);
    setProgressMsg('Creating project...');

    try {
      // Create project
      const proj = await fetchAPI<{ id: string; name: string }>('/api/projects', {
        method: 'POST',
        body: JSON.stringify({ name: name.trim(), visual_style: visualStyle }),
      });
      setLocalProjectId(proj.id);
      setProgress(0.15);

      // Upload files if any
      if (files.length > 0) {
        setProgressMsg('Uploading files...');
        const formData = new FormData();
        formData.append('project_id', proj.id);
        files.forEach((f) => formData.append('files', f));
        await fetchAPIFormData('/api/ingestion/upload', formData);
        setProgress(0.3);
      }

      // Start ingestion
      setProgressMsg('Extracting entities...');
      const ingest = await fetchAPI<{ pipeline_id: string }>('/api/ingestion/start', {
        method: 'POST',
        body: JSON.stringify({
          project_id: proj.id,
          pitch: pitch.trim() || undefined,
        }),
      });

      // Poll ingestion status
      pollingRef.current = true;
      pollIngestion(proj.id, ingest.pipeline_id);

    } catch (e: any) {
      setError(e.message || 'Failed to start');
      setStep('create');
    }
  };

  const pollIngestion = useCallback((projId: string, pipelineId: string) => {
    if (!pollingRef.current) return;

    const poll = async () => {
      try {
        const status = await fetchAPI<{
          status: string;
          progress?: number;
          error?: string;
        }>(`/api/ingestion/status/${pipelineId}`);

        if (!pollingRef.current) return;

        if (status.progress) {
          setProgress(0.3 + status.progress * 0.5);
        }

        if (status.status === 'complete' || status.status === 'completed') {
          setProgress(0.85);
          pollingRef.current = false;
          // Load extracted entities
          await loadEntities(projId);
        } else if (status.status === 'error') {
          pollingRef.current = false;
          setError(status.error || 'Ingestion failed');
          setStep('create');
        } else {
          pollTimerRef.current = setTimeout(poll, 1500);
        }
      } catch {
        if (pollingRef.current) {
          pollTimerRef.current = setTimeout(poll, 2000);
        }
      }
    };

    poll();
  }, []);

  const loadEntities = async (projId: string) => {
    try {
      const data = await fetchAPI<{
        entities: {
          characters: any[];
          locations: any[];
          props: any[];
        };
      }>(`/api/ingestion/entities/${projId}`);

      const mapEntities = (list: any[], type: string): ExtractedEntity[] =>
        list.map((e) => ({
          ...e,
          type: type as any,
          selected: true,
          tag: e.tag || generateTag(e.name, type),
        }));

      setEntities({
        characters: mapEntities(data.entities?.characters || [], 'character'),
        locations: mapEntities(data.entities?.locations || [], 'location'),
        props: mapEntities(data.entities?.props || [], 'prop'),
      });
      setProgress(1);
      setStep('confirm');
    } catch (e: any) {
      setError('Failed to load entities: ' + (e.message || ''));
      setStep('create');
    }
  };

  // ─── Step 3: Confirm entities + auto-start world builder ───
  const handleConfirm = async () => {
    setError(null);
    setStep('building');
    setProgress(0.05);
    setProgressMsg('Building your world...');

    try {
      const confirmed = [
        ...entities.characters.filter((e) => e.selected).map((e) => ({
          name: e.name, type: 'character', tag: e.tag, confirmed: true, role_hint: e.role_hint,
        })),
        ...entities.locations.filter((e) => e.selected).map((e) => ({
          name: e.name, type: 'location', tag: e.tag, confirmed: true,
        })),
        ...entities.props.filter((e) => e.selected).map((e) => ({
          name: e.name, type: 'prop', tag: e.tag, confirmed: true,
        })),
      ];

      const res = await fetchAPI<{
        success: boolean;
        pipeline_id?: string;
      }>('/api/ingestion/confirm-entities', {
        method: 'POST',
        body: JSON.stringify({
          project_id: projectId,
          entities: confirmed,
          auto_start_world_builder: true,
          visual_style: visualStyle,
        }),
      });

      if (res.pipeline_id) {
        setWorldPipelineId(res.pipeline_id);
        // Register with sidebar job system — auto-polling starts immediately
        addPipelineProcess({
          id: `world-builder-${Date.now()}`,
          backendId: res.pipeline_id,
          name: 'World Builder',
          status: 'running',
          progress: 0,
          startTime: new Date(),
          totalItems: 0,
          completedItems: 0,
          currentStage: 'Initializing',
        });
        // Navigate immediately — sidebar shows live progress
        finishWizard();
      } else {
        // No pipeline — just navigate
        finishWizard();
      }
    } catch (e: any) {
      setError(e.message || 'Confirmation failed');
      setStep('confirm');
    }
  };

  const pollWorldBuilder = useCallback((pipelineId: string) => {
    const poll = async () => {
      if (!pollingRef.current) return;
      try {
        const status = await fetchAPI<{
          status: string;
          progress?: number;
          current_stage?: string;
        }>(`/api/pipelines/status/${pipelineId}`);

        if (!pollingRef.current) return;

        if (status.progress) setProgress(status.progress);
        if (status.current_stage) setProgressMsg(`Building: ${status.current_stage}`);

        if (status.status === 'complete' || status.status === 'completed') {
          pollingRef.current = false;
          setProgress(1);
          finishWizard();
        } else if (status.status === 'error') {
          pollingRef.current = false;
          // Still navigate — world builder can be retried from World tab
          finishWizard();
        } else {
          pollTimerRef.current = setTimeout(poll, 2000);
        }
      } catch {
        if (pollingRef.current) {
          pollTimerRef.current = setTimeout(poll, 3000);
        }
      }
    };
    poll();
  }, []);

  const handleComeBackLater = () => {
    pollingRef.current = false;
    if (pollTimerRef.current) clearTimeout(pollTimerRef.current);
    onOpenChange(false);
    toast.success('Your world is building in the background. Check back soon!');
  };

  const finishWizard = () => {
    setCurrentProject({ id: projectId, name: name.trim() });
    setProjectId(projectId);
    setWorkspaceMode('world');
    onOpenChange(false);
    toast.success('Project created! World is building.');
  };

  // ─── Toggle entity selection ───
  const toggleEntity = (type: 'characters' | 'locations' | 'props', index: number) => {
    setEntities((prev) => ({
      ...prev,
      [type]: prev[type].map((e, i) =>
        i === index ? { ...e, selected: !e.selected } : e
      ),
    }));
  };

  const totalEntities = entities.characters.length + entities.locations.length + entities.props.length;
  const selectedCount =
    entities.characters.filter((e) => e.selected).length +
    entities.locations.filter((e) => e.selected).length +
    entities.props.filter((e) => e.selected).length;

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/60 z-50" />
        <Dialog.Content className="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[560px] max-w-[calc(100vw-2rem)] max-h-[calc(100vh-2rem)] bg-card border border-border rounded-lg shadow-xl z-50 flex flex-col overflow-hidden">
          <VisuallyHidden.Root>
            <Dialog.Title>New Project</Dialog.Title>
            <Dialog.Description>Create a new project with the wizard</Dialog.Description>
          </VisuallyHidden.Root>

          {/* Header */}
          <div className="flex items-center justify-between px-5 py-4 border-b border-border">
            <div className="flex items-center gap-2">
              <FolderPlus className="h-5 w-5 text-primary" />
              <span className="font-semibold text-base">
                {step === 'create' && 'New Project'}
                {step === 'extracting' && 'Extracting...'}
                {step === 'confirm' && 'Confirm Entities'}
                {step === 'building' && 'Building World...'}
              </span>
            </div>
            <Dialog.Close className="p-1 hover:bg-secondary rounded">
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>

          {/* Step indicator */}
          <div className="px-5 py-2 flex gap-1">
            {(['create', 'extracting', 'confirm', 'building'] as WizardStep[]).map((s, i) => (
              <div
                key={s}
                className={cn(
                  'h-1 flex-1 rounded-full',
                  step === s ? 'bg-primary' :
                  (['create', 'extracting', 'confirm', 'building'].indexOf(step) > i) ? 'bg-primary/40' :
                  'bg-muted'
                )}
              />
            ))}
          </div>

          {/* Content */}
          <div className="flex-1 overflow-y-auto px-5 py-4">
            {/* ─── Step 1: Create ─── */}
            {step === 'create' && (
              <div className="space-y-4">
                <div>
                  <label className="text-sm font-medium text-foreground">Project Name</label>
                  <input
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="My Story"
                    className="mt-1 w-full px-3 py-2 bg-background border border-border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-primary/50"
                    autoFocus
                    onKeyDown={(e) => e.key === 'Enter' && handleStart()}
                  />
                </div>

                <div>
                  <label className="text-sm font-medium text-foreground">Pitch / Synopsis</label>
                  <textarea
                    value={pitch}
                    onChange={(e) => setPitch(e.target.value)}
                    placeholder="Paste your story pitch, synopsis, or screenplay..."
                    rows={5}
                    className="mt-1 w-full px-3 py-2 bg-background border border-border rounded-md text-sm resize-none focus:outline-none focus:ring-2 focus:ring-primary/50"
                  />
                </div>

                <div>
                  <label className="text-sm font-medium text-foreground">Visual Style</label>
                  <div className="mt-1 flex flex-wrap gap-1.5">
                    {VISUAL_STYLES.map((style) => {
                      const selected = visualStyle === style.value;
                      return (
                        <button
                          key={style.value}
                          type="button"
                          onClick={() => setVisualStyle(style.value)}
                          className={cn(
                            'px-3 py-1.5 text-xs font-medium rounded-md transition-colors',
                            selected ? 'text-black' : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700'
                          )}
                          style={selected ? { backgroundColor: '#39FF14' } : undefined}
                        >
                          {style.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label className="text-sm font-medium text-foreground">Upload Files</label>
                  <div
                    onClick={() => fileInputRef.current?.click()}
                    className="mt-1 flex items-center justify-center gap-2 px-4 py-6 border-2 border-dashed border-border rounded-md cursor-pointer hover:bg-secondary/50 transition-colors"
                  >
                    <Upload className="h-5 w-5 text-muted-foreground" />
                    <span className="text-sm text-muted-foreground">
                      {files.length > 0
                        ? `${files.length} file${files.length > 1 ? 's' : ''} selected`
                        : 'Click to upload (.txt, .md, .pdf, .docx, images)'}
                    </span>
                  </div>
                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    accept=".txt,.md,.pdf,.docx,.png,.jpg,.jpeg,.gif,.webp,.zip"
                    className="hidden"
                    onChange={(e) => setFiles(Array.from(e.target.files || []))}
                  />
                  {files.length > 0 && (
                    <div className="mt-2 space-y-1">
                      {files.map((f, i) => (
                        <div key={i} className="flex items-center gap-2 text-xs text-muted-foreground">
                          <FileText className="h-3 w-3" />
                          <span className="truncate">{f.name}</span>
                          <span className="text-[10px]">({(f.size / 1024).toFixed(0)}KB)</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {error && (
                  <div className="flex items-center gap-2 text-sm text-destructive">
                    <AlertCircle className="h-4 w-4 shrink-0" />
                    {error}
                  </div>
                )}
              </div>
            )}

            {/* ─── Step 2: Extracting ─── */}
            {step === 'extracting' && (
              <ExtractingStep progress={progress} progressMsg={progressMsg} />
            )}

            {/* ─── Step 3: Confirm Entities ─── */}
            {step === 'confirm' && (
              <div className="space-y-4">
                <p className="text-sm text-muted-foreground">
                  Found {totalEntities} entities. Toggle to include/exclude, then confirm to build your world.
                </p>

                {entities.characters.length > 0 && (
                  <EntitySection
                    title="Characters"
                    icon={<User className="h-4 w-4" />}
                    items={entities.characters}
                    onToggle={(i) => toggleEntity('characters', i)}
                  />
                )}
                {entities.locations.length > 0 && (
                  <EntitySection
                    title="Locations"
                    icon={<MapPin className="h-4 w-4" />}
                    items={entities.locations}
                    onToggle={(i) => toggleEntity('locations', i)}
                  />
                )}
                {entities.props.length > 0 && (
                  <EntitySection
                    title="Props"
                    icon={<Package className="h-4 w-4" />}
                    items={entities.props}
                    onToggle={(i) => toggleEntity('props', i)}
                  />
                )}

                {error && (
                  <div className="flex items-center gap-2 text-sm text-destructive">
                    <AlertCircle className="h-4 w-4 shrink-0" />
                    {error}
                  </div>
                )}
              </div>
            )}

            {/* ─── Step 4: Building World ─── */}
            {step === 'building' && (
              <BuildingStep progress={progress} progressMsg={progressMsg} onComeBackLater={handleComeBackLater} />
            )}
          </div>

          {/* Footer */}
          <div className="px-5 py-3 border-t border-border flex justify-end gap-2">
            {step === 'create' && (
              <>
                <Dialog.Close className="px-4 py-2 text-sm text-muted-foreground hover:bg-secondary rounded-md">
                  Cancel
                </Dialog.Close>
                <button
                  onClick={handleStart}
                  disabled={!name.trim() || (!pitch.trim() && files.length === 0)}
                  className="px-4 py-2 bg-primary text-primary-foreground text-sm font-medium rounded-md hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
                >
                  <Sparkles className="h-4 w-4" />
                  Start
                </button>
              </>
            )}
            {step === 'confirm' && (
              <button
                onClick={handleConfirm}
                disabled={selectedCount === 0}
                className="px-4 py-2 bg-primary text-primary-foreground text-sm font-medium rounded-md hover:bg-primary/90 disabled:opacity-50 flex items-center gap-2"
              >
                <CheckCircle2 className="h-4 w-4" />
                Confirm {selectedCount} & Build World
              </button>
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

// ─── Extracting Step sub-component ───
function ExtractingStep({ progress, progressMsg }: { progress: number; progressMsg: string }) {
  const phrase = useRotatingPhrase(EXTRACTING_PHRASES, 3500, true);
  return (
    <div className="flex flex-col items-center justify-center py-12 space-y-4">
      <Loader2 className="h-10 w-10 text-primary animate-spin" />
      <p className="text-sm font-medium">{progressMsg}</p>
      <div className="w-64 h-2 bg-muted rounded-full overflow-hidden">
        <div
          className="h-full bg-primary rounded-full transition-all duration-500"
          style={{ width: `${Math.round(progress * 100)}%` }}
        />
      </div>
      <p className="text-xs text-muted-foreground">{Math.round(progress * 100)}%</p>
      <p className="text-xs text-muted-foreground/60 italic min-h-[1.2em] transition-all">{phrase}</p>
    </div>
  );
}

// ─── Building Step sub-component ───
function BuildingStep({ progress, progressMsg, onComeBackLater }: {
  progress: number;
  progressMsg: string;
  onComeBackLater: () => void;
}) {
  const phrase = useRotatingPhrase(BUILDING_PHRASES, 3500, true);
  return (
    <div className="flex flex-col items-center justify-center py-12 space-y-4">
      <Globe className="h-10 w-10 text-primary animate-pulse" />
      <p className="text-sm font-medium">{progressMsg}</p>
      <div className="w-64 h-2 bg-muted rounded-full overflow-hidden">
        <div
          className="h-full bg-primary rounded-full transition-all duration-500"
          style={{ width: `${Math.round(progress * 100)}%` }}
        />
      </div>
      <p className="text-xs text-muted-foreground">{Math.round(progress * 100)}%</p>
      <p className="text-xs text-muted-foreground/60 italic min-h-[1.2em] transition-all">{phrase}</p>
      <button
        onClick={onComeBackLater}
        className="mt-4 px-4 py-2 text-xs text-muted-foreground hover:text-foreground hover:bg-secondary rounded-md transition-colors"
      >
        Come back later
      </button>
    </div>
  );
}

// ─── Entity Section sub-component ───
function EntitySection({
  title,
  icon,
  items,
  onToggle,
}: {
  title: string;
  icon: React.ReactNode;
  items: ExtractedEntity[];
  onToggle: (index: number) => void;
}) {
  return (
    <div>
      <div className="flex items-center gap-2 text-sm font-medium text-foreground mb-2">
        {icon}
        {title} ({items.filter((e) => e.selected).length}/{items.length})
      </div>
      <div className="space-y-1">
        {items.map((entity, i) => (
          <button
            key={i}
            onClick={() => onToggle(i)}
            className={cn(
              'w-full flex items-center gap-3 px-3 py-2 rounded-md text-sm transition-colors text-left',
              entity.selected
                ? 'bg-primary/10 text-foreground border border-primary/30'
                : 'bg-muted/50 text-muted-foreground border border-transparent'
            )}
          >
            <div className={cn(
              'w-4 h-4 rounded border flex items-center justify-center shrink-0',
              entity.selected ? 'bg-primary border-primary' : 'border-muted-foreground/40'
            )}>
              {entity.selected && <CheckCircle2 className="h-3 w-3 text-primary-foreground" />}
            </div>
            <span className="flex-1 truncate">{entity.name}</span>
            <span className="text-[10px] text-muted-foreground font-mono">{entity.tag}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
