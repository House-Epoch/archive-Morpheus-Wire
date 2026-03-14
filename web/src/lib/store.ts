import type React from "react";
import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";
import type { Session, User } from "@supabase/supabase-js";
import type { TimelineCard, CardGenStatus } from "./lucidboard-types";

export interface Project {
  id: string;
  name: string;
  lastModified?: string;
  status?: string;
  // Pipeline completion state (fetched when project is selected)
  has_pitch?: boolean;
  has_world_config?: boolean;
  has_script?: boolean;
  has_visual_script?: boolean;
  has_storyboard?: boolean;
}

export interface PipelineStatus {
  name: string;
  status: "idle" | "running" | "completed" | "error";
  progress: number;
  message?: string;
}

export interface PipelineLogEntry {
  timestamp: Date;
  message: string;
  type: "info" | "success" | "error" | "warning";
}

export interface WorkspaceMode {
  mode: "world" | "produce" | "export";
}

// Enhanced pipeline process tracking
export type PipelineStage = "initializing" | "pending" | "running" | "complete" | "error" | "cancelled";

export interface PipelineStageInfo {
  name: string;
  status: PipelineStage;
  startTime?: Date;
  endTime?: Date;
  message?: string;
  started_at?: string;  // ISO string from backend
  completed_at?: string;  // ISO string from backend
}

export interface PipelineProcess {
  id: string;
  backendId?: string;  // Backend process ID for cancellation
  name: string;  // Writer, Director, World Bible, References, Storyboard
  status: PipelineStage;
  progress: number;
  startTime: Date;
  endTime?: Date;
  stages: PipelineStageInfo[];
  logs: PipelineLogEntry[];
  error?: string;
  expanded?: boolean;  // For UI expansion state
  currentStage?: string;  // Name of currently running stage
  currentItem?: string;  // Description of current item being processed
  totalItems?: number;  // Total items to process
  completedItems?: number;  // Number of items completed
  lastLogIndex?: number;  // Track which logs we've already processed
}

// Session state that persists across browser sessions
interface PersistedState {
  // Last project for auto-restore
  lastProjectId: string | null;

  // Workspace preferences
  workspaceMode: WorkspaceMode["mode"];
  sidebarOpen: boolean;

  // Session metadata
  lastSessionTime: string | null;

  // Onboarding
  onboardingComplete: boolean;
}

interface AppState extends PersistedState {
  // Auth state
  session: Session | null;
  user: User | null;
  isAuthenticated: boolean;
  setSession: (session: Session | null) => void;
  signOut: () => void;

  // Project state
  currentProject: Project | null;
  projectId: string;
  projects: Project[];
  setCurrentProject: (project: Project | null) => void;
  setProjectId: (id: string) => void;
  setProjects: (projects: Project[]) => void;

  // Workspace state
  setWorkspaceMode: (mode: WorkspaceMode["mode"]) => void;

  // Pipeline state (legacy - for backward compatibility)
  pipelineStatus: PipelineStatus | null;
  setPipelineStatus: (status: PipelineStatus | null) => void;
  pipelineLogs: PipelineLogEntry[];
  addPipelineLog: (message: string, type?: PipelineLogEntry["type"]) => void;
  clearPipelineLogs: () => void;

  // Enhanced pipeline process tracking
  pipelineProcesses: PipelineProcess[];
  addPipelineProcess: (process: Omit<PipelineProcess, "logs" | "stages">) => void;
  updatePipelineProcess: (id: string, updates: Partial<PipelineProcess>) => void;
  addProcessLog: (processId: string, message: string, type?: PipelineLogEntry["type"]) => void;
  addProcessStage: (processId: string, stage: PipelineStageInfo) => void;
  updateProcessStage: (processId: string, stageName: string, updates: Partial<PipelineStageInfo>) => void;
  toggleProcessExpanded: (processId: string) => void;
  clearCompletedProcesses: () => void;
  cancelProcess: (processId: string) => void;
  removeProcess: (processId: string) => void;
  hasRunningProcesses: () => boolean;
  highlightedProcessId: string | null;
  setHighlightedProcessId: (id: string | null) => void;

  // UI state
  setSidebarOpen: (open: boolean) => void;
  assistantOpen: boolean;
  setAssistantOpen: (open: boolean) => void;

  // Modal state
  settingsOpen: boolean;
  setSettingsOpen: (open: boolean) => void;

  // Entity confirmation state - for recovering from navigation issues
  pendingEntityConfirmation: boolean;
  setPendingEntityConfirmation: (pending: boolean) => void;
  entityConfirmationOpen: boolean;
  setEntityConfirmationOpen: (open: boolean) => void;

  // Production state (CineProAgent)
  productionRunId: string | null;
  setProductionRunId: (runId: string | null) => void;
  productionFormat: string | null;
  setProductionFormat: (format: string | null) => void;

  // Lucidboard state (Sprint 3 — runtime only, NOT persisted)
  lucidboardCards: TimelineCard[];
  setLucidboardCards: (cards: TimelineCard[]) => void;
  updateCardImageUrl: (cardId: string, imageUrl: string, modelUsed?: string) => void;
  updateCardVideoUrl: (cardId: string, videoUrl: string) => void;
  updateCardPrompt: (cardId: string, newPrompt: string) => void;
  updateCardField: (cardId: string, field: keyof TimelineCard, value: string | number) => void;
  lucidboardSelectedId: string | null;
  setLucidboardSelectedId: (id: string | null) => void;
  lucidboardGenStatus: Record<string, CardGenStatus>;
  setCardGenStatus: (cardId: string, status: CardGenStatus) => void;
  clearGenStatuses: () => void;
  lucidboardGeneratingAll: boolean;
  setLucidboardGeneratingAll: (generating: boolean) => void;
  // Video generation status tracking (separate from image gen)
  lucidboardVideoGenStatus: Record<string, CardGenStatus>;
  setCardVideoGenStatus: (cardId: string, status: CardGenStatus) => void;
  clearVideoGenStatuses: () => void;
  lucidboardGeneratingAllVideos: boolean;
  setLucidboardGeneratingAllVideos: (generating: boolean) => void;
  lucidboardReferenceUrls: Record<string, string>;
  setLucidboardReferenceUrls: (urls: Record<string, string>) => void;
  insertCardAfter: (cardId: string, newCard: TimelineCard) => void;
  deleteCardById: (cardId: string) => void;
  selectNextCard: () => void;
  selectPrevCard: () => void;
  playheadPosition: number;
  setPlayheadPosition: (pos: number) => void;
  // Playback controls state
  isPlaying: boolean;
  setIsPlaying: (playing: boolean) => void;
  playbackTimeSec: number;
  setPlaybackTimeSec: (time: number) => void;
  loopMode: "none" | "clip" | "all";
  cycleLoopMode: () => void;
  playbackSpeed: number;
  setPlaybackSpeed: (speed: number) => void;
  timelineScrollRef: React.RefObject<HTMLDivElement | null> | null;
  setTimelineScrollRef: (ref: React.RefObject<HTMLDivElement | null>) => void;
  timelineZoom: number;
  setTimelineZoom: (zoom: number) => void;
  // Pipeline stepper widget state
  pipelineStepperMinimized: boolean;
  setPipelineStepperMinimized: (minimized: boolean) => void;
  updateProjectPipelineState: (updates: Partial<Pick<Project, 'has_pitch' | 'has_world_config' | 'has_script' | 'has_visual_script' | 'has_storyboard'>>) => void;

  // Connection state
  isConnected: boolean;
  setIsConnected: (connected: boolean) => void;

  // Auth check complete (Supabase getSession resolved)
  sessionChecked: boolean;
  setSessionChecked: (checked: boolean) => void;

  // Session hydration state
  _hasHydrated: boolean;
  setHasHydrated: (hydrated: boolean) => void;

  // Onboarding
  setOnboardingComplete: (complete: boolean) => void;

  // Session management
  updateLastSessionTime: () => void;
  clearSession: () => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => ({
      // Persisted state defaults
      lastProjectId: null,
      workspaceMode: "world",
      sidebarOpen: true,
      lastSessionTime: null,
      onboardingComplete: false,

      // Hydration state
      _hasHydrated: false,
      setHasHydrated: (hydrated) => set({ _hasHydrated: hydrated }),

      // Auth state
      session: null,
      user: null,
      isAuthenticated: false,
      setSession: (session) => set({
        session,
        user: session?.user ?? null,
        isAuthenticated: !!session,
      }),
      signOut: () => set({
        session: null,
        user: null,
        isAuthenticated: false,
        currentProject: null,
        projectId: "",
        lastProjectId: null,
        projects: [],
        pipelineProcesses: [],
        pipelineLogs: [],
      }),

      // Project state
      currentProject: null,
      projectId: "",
      projects: [],
      setCurrentProject: (project) => set({
        currentProject: project,
        projectId: project?.id || "",
        lastProjectId: project?.id || null,
        lastSessionTime: new Date().toISOString(),
        // Clear produce/lucidboard state on project switch
        productionRunId: null,
        productionFormat: null,
        lucidboardCards: [],
        lucidboardSelectedId: null,
        lucidboardGenStatus: {},
        lucidboardGeneratingAll: false,
        lucidboardVideoGenStatus: {},
        lucidboardGeneratingAllVideos: false,
        lucidboardReferenceUrls: {},
      }),
      setProjectId: (id) => set({ projectId: id }),
      setProjects: (projects) => set({ projects }),

      // Workspace state
      setWorkspaceMode: (mode) => set({ workspaceMode: mode }),

      // Pipeline state (legacy)
      pipelineStatus: null,
      setPipelineStatus: (status) => set({ pipelineStatus: status }),
      pipelineLogs: [],
      addPipelineLog: (message, type = "info") => set((state) => ({
        pipelineLogs: [...state.pipelineLogs, { timestamp: new Date(), message, type }]
      })),
      clearPipelineLogs: () => set({ pipelineLogs: [] }),

      // Enhanced pipeline process tracking
      pipelineProcesses: [],
      highlightedProcessId: null,
      setHighlightedProcessId: (id) => set({ highlightedProcessId: id }),
      addPipelineProcess: (process) => {
        const state = get();
        // Extract the base name (before any colon/count suffix) for duplicate detection
        const baseName = process.name.split(":")[0].trim().toLowerCase();
        const duplicate = state.pipelineProcesses.find(
          (p) =>
            (p.status === "running" || p.status === "initializing") &&
            p.name.split(":")[0].trim().toLowerCase() === baseName
        );
        if (duplicate) {
          // Don't add a new process — highlight the existing one
          set({ highlightedProcessId: duplicate.id });
          return;
        }
        set({
          pipelineProcesses: [...state.pipelineProcesses, { ...process, logs: [], stages: [], expanded: true, lastLogIndex: 0 }]
        });
      },
      updatePipelineProcess: (id, updates) => set((state) => ({
        pipelineProcesses: state.pipelineProcesses.map(p =>
          p.id === id ? { ...p, ...updates } : p
        )
      })),
      addProcessLog: (processId, message, type = "info") => set((state) => ({
        pipelineProcesses: state.pipelineProcesses.map(p =>
          p.id === processId
            ? { ...p, logs: [...p.logs, { timestamp: new Date(), message, type }] }
            : p
        )
      })),
      addProcessStage: (processId, stage) => set((state) => ({
        pipelineProcesses: state.pipelineProcesses.map(p =>
          p.id === processId
            ? { ...p, stages: [...p.stages, stage] }
            : p
        )
      })),
      updateProcessStage: (processId, stageName, updates) => set((state) => ({
        pipelineProcesses: state.pipelineProcesses.map(p =>
          p.id === processId
            ? {
                ...p,
                stages: p.stages.map(s =>
                  s.name === stageName ? { ...s, ...updates } : s
                )
              }
            : p
        )
      })),
      toggleProcessExpanded: (processId) => set((state) => ({
        pipelineProcesses: state.pipelineProcesses.map(p =>
          p.id === processId ? { ...p, expanded: !p.expanded } : p
        )
      })),
      clearCompletedProcesses: () => set((state) => ({
        pipelineProcesses: state.pipelineProcesses.filter(
          p => p.status === "running" || p.status === "initializing"
        )
      })),
      cancelProcess: (processId) => set((state) => ({
        pipelineProcesses: state.pipelineProcesses.map(p =>
          p.id === processId
            ? { ...p, status: "cancelled" as PipelineStage, endTime: new Date() }
            : p
        )
      })),
      removeProcess: (processId) => set((state) => ({
        pipelineProcesses: state.pipelineProcesses.filter(p => p.id !== processId)
      })),
      hasRunningProcesses: () => {
        const state = get();
        return state.pipelineProcesses.some(
          p => p.status === "running" || p.status === "initializing"
        );
      },

      // UI state
      setSidebarOpen: (open) => set({ sidebarOpen: open }),
      assistantOpen: false,
      setAssistantOpen: (open) => set({ assistantOpen: open }),

      // Modal state
      settingsOpen: false,
      setSettingsOpen: (open) => set({ settingsOpen: open }),

      // Production state
      productionRunId: null,
      setProductionRunId: (runId) => set({ productionRunId: runId }),
      productionFormat: null,
      setProductionFormat: (format) => set({ productionFormat: format }),

      // Lucidboard state (Sprint 3 — runtime only, NOT persisted)
      lucidboardCards: [],
      setLucidboardCards: (cards) => set({ lucidboardCards: cards }),
      updateCardImageUrl: (cardId, imageUrl, modelUsed) => set((state) => ({
        lucidboardCards: state.lucidboardCards.map((c) =>
          c.id === cardId
            ? { ...c, imageUrl, generatedAt: new Date().toISOString(), modelUsed: modelUsed || c.modelUsed }
            : c
        ),
      })),
      updateCardVideoUrl: (cardId, videoUrl) => set((state) => ({
        lucidboardCards: state.lucidboardCards.map((c) =>
          c.id === cardId ? { ...c, videoUrl } : c
        ),
      })),
      updateCardPrompt: (cardId, newPrompt) => set((state) => ({
        lucidboardCards: state.lucidboardCards.map((c) =>
          c.id === cardId ? { ...c, imagePrompt: newPrompt } : c
        ),
      })),
      updateCardField: (cardId, field, value) => set((state) => ({
        lucidboardCards: state.lucidboardCards.map((c) =>
          c.id === cardId ? { ...c, [field]: value } : c
        ),
      })),
      lucidboardSelectedId: null,
      setLucidboardSelectedId: (id) => set({ lucidboardSelectedId: id }),
      lucidboardGenStatus: {},
      setCardGenStatus: (cardId, status) => set((state) => ({
        lucidboardGenStatus: { ...state.lucidboardGenStatus, [cardId]: status },
      })),
      clearGenStatuses: () => set({ lucidboardGenStatus: {} }),
      lucidboardGeneratingAll: false,
      setLucidboardGeneratingAll: (generating) => set({ lucidboardGeneratingAll: generating }),
      // Video generation status tracking
      lucidboardVideoGenStatus: {},
      setCardVideoGenStatus: (cardId, status) => set((state) => ({
        lucidboardVideoGenStatus: { ...state.lucidboardVideoGenStatus, [cardId]: status },
      })),
      clearVideoGenStatuses: () => set({ lucidboardVideoGenStatus: {} }),
      lucidboardGeneratingAllVideos: false,
      setLucidboardGeneratingAllVideos: (generating) => set({ lucidboardGeneratingAllVideos: generating }),
      lucidboardReferenceUrls: {},
      setLucidboardReferenceUrls: (urls) => set({ lucidboardReferenceUrls: urls }),
      insertCardAfter: (cardId, newCard) => set((state) => {
        const idx = state.lucidboardCards.findIndex((c) => c.id === cardId);
        if (idx === -1) return state;
        const cards = [...state.lucidboardCards];
        cards.splice(idx + 1, 0, newCard);
        return { lucidboardCards: cards, lucidboardSelectedId: newCard.id };
      }),
      deleteCardById: (cardId) => set((state) => {
        const idx = state.lucidboardCards.findIndex((c) => c.id === cardId);
        if (idx === -1) return state;
        const cards = state.lucidboardCards.filter((c) => c.id !== cardId);
        // Select adjacent card after deletion
        const newSelected = cards.length === 0 ? null
          : idx < cards.length ? cards[idx].id
          : cards[cards.length - 1].id;
        return { lucidboardCards: cards, lucidboardSelectedId: newSelected };
      }),
      selectNextCard: () => set((state) => {
        const { lucidboardCards, lucidboardSelectedId } = state;
        if (lucidboardCards.length === 0) return state;
        const idx = lucidboardCards.findIndex((c) => c.id === lucidboardSelectedId);
        const next = idx < lucidboardCards.length - 1 ? idx + 1 : 0;
        return { lucidboardSelectedId: lucidboardCards[next].id };
      }),
      selectPrevCard: () => set((state) => {
        const { lucidboardCards, lucidboardSelectedId } = state;
        if (lucidboardCards.length === 0) return state;
        const idx = lucidboardCards.findIndex((c) => c.id === lucidboardSelectedId);
        const prev = idx > 0 ? idx - 1 : lucidboardCards.length - 1;
        return { lucidboardSelectedId: lucidboardCards[prev].id };
      }),
      playheadPosition: 0,
      setPlayheadPosition: (pos) => set({ playheadPosition: pos }),
      // Playback controls state
      isPlaying: false,
      setIsPlaying: (playing) => set({ isPlaying: playing }),
      playbackTimeSec: 0,
      setPlaybackTimeSec: (time) => set({ playbackTimeSec: time }),
      loopMode: "none" as "none" | "clip" | "all",
      cycleLoopMode: () => set((state) => {
        const modes: Array<"none" | "clip" | "all"> = ["none", "clip", "all"];
        const idx = modes.indexOf(state.loopMode);
        return { loopMode: modes[(idx + 1) % 3] };
      }),
      playbackSpeed: 1,
      setPlaybackSpeed: (speed) => set({ playbackSpeed: speed }),
      timelineScrollRef: null,
      setTimelineScrollRef: (ref) => set({ timelineScrollRef: ref }),
      timelineZoom: 1.0,
      setTimelineZoom: (zoom) => set({ timelineZoom: Math.min(4.0, Math.max(0.25, zoom)) }),
      // Entity confirmation state
      pendingEntityConfirmation: false,
      setPendingEntityConfirmation: (pending) => set({ pendingEntityConfirmation: pending }),
      entityConfirmationOpen: false,
      setEntityConfirmationOpen: (open) => set({ entityConfirmationOpen: open }),

      // Auth check complete
      sessionChecked: false,
      setSessionChecked: (checked) => set({ sessionChecked: checked }),

      // Pipeline stepper widget state
      pipelineStepperMinimized: false,
      setPipelineStepperMinimized: (minimized) => set({ pipelineStepperMinimized: minimized }),
      updateProjectPipelineState: (updates) => set((state) => ({
        currentProject: state.currentProject
          ? { ...state.currentProject, ...updates }
          : null,
      })),

      // Connection state
      isConnected: false,
      setIsConnected: (connected) => set({ isConnected: connected }),

      // Onboarding
      setOnboardingComplete: (complete) => set({ onboardingComplete: complete }),

      // Session management
      updateLastSessionTime: () => set({ lastSessionTime: new Date().toISOString() }),
      clearSession: () => set({
        session: null,
        user: null,
        isAuthenticated: false,
        lastProjectId: null,
        currentProject: null,
        projectId: "",
        workspaceMode: "world",
        pipelineProcesses: [],
        pipelineLogs: [],
      }),
    }),
    {
      name: "greenlight-session",
      storage: createJSONStorage(() => localStorage),
      // Only persist specific fields including pipeline processes
      partialize: (state) => ({
        lastProjectId: state.lastProjectId,
        workspaceMode: state.workspaceMode,
        sidebarOpen: state.sidebarOpen,
        lastSessionTime: state.lastSessionTime,
        onboardingComplete: state.onboardingComplete,
        // Persist pipeline processes so they survive refresh
        pipelineProcesses: state.pipelineProcesses.map(p => ({
          ...p,
          // Convert Date objects to ISO strings for serialization
          startTime: p.startTime instanceof Date ? p.startTime.toISOString() : p.startTime,
          endTime: p.endTime instanceof Date ? p.endTime.toISOString() : p.endTime,
          logs: p.logs.map(log => ({
            ...log,
            timestamp: log.timestamp instanceof Date ? log.timestamp.toISOString() : log.timestamp,
          })),
        })),
        pendingEntityConfirmation: state.pendingEntityConfirmation,
      }),
      onRehydrateStorage: () => (state) => {
        state?.setHasHydrated(true);
        // Migrate old workspace modes to new nav structure
        if (state) {
          const mode = state.workspaceMode as string;
          if (mode === "write" || mode === "progress") {
            state.workspaceMode = "world";
          } else if (mode === "edit" || mode === "board") {
            state.workspaceMode = "produce";
          }
        }
        // New users (no prior project) always start on 'world'
        if (state && !state.lastProjectId) {
          state.workspaceMode = "world";
        }
        // Restore Date objects from ISO strings after rehydration
        if (state?.pipelineProcesses) {
          state.pipelineProcesses = state.pipelineProcesses.map(p => ({
            ...p,
            startTime: typeof p.startTime === 'string' ? new Date(p.startTime) : p.startTime,
            endTime: p.endTime ? (typeof p.endTime === 'string' ? new Date(p.endTime) : p.endTime) : undefined,
            logs: p.logs.map(log => ({
              ...log,
              timestamp: typeof log.timestamp === 'string' ? new Date(log.timestamp) : log.timestamp,
            })),
          }));
        }
      },
    }
  )
);

// Alias for compatibility with modals
export const useStore = useAppStore;

// Hook to check if store is hydrated (for SSR safety)
export const useHasHydrated = () => useAppStore((state) => state._hasHydrated);
