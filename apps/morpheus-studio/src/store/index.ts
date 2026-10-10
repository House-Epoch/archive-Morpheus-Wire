import { create } from 'zustand';
import { configureProjectSurfaceReader } from '../services/projectSurface';
import { mergeProjectMetadata, mergeProjectListMetadata } from '../lib/projectMetadata';
import { persist, createJSONStorage } from 'zustand/middleware';
import { useShallow } from 'zustand/react/shallow';
import { SkeletonAPI, precacheWorkspaceMedia } from '../services/api';
import type { PendingReferenceUpload } from '../lib/referenceUploads';
import type {
  Project,
  ProjectScope,
  ProjectStatus,
  CreativeConcept,
  SkeletonPlan,
  OutlineSockets,
  OutlinePackageSnapshot,
  ScriptsPackageSnapshot,
  ProjectDocument,
  SocketSurface,
  Entity,
  ComicPage,
  StoryboardFrame,
  TimelineFrame,
  BeatFrameSet,
  TimelineBeatSlot,
  DialogueBlock,
  AgentMessage,
  WorkerStatus,
  CreativityLevel,
  GenerationMode,
  TabType,
  VideoExport,
  SelectedItem,
  AgentFocusItem,
  WorkflowState,
  VideoPlaybackMode,
} from '../types';

export type BillingTab = 'wallet' | 'usage' | 'credits' | 'plan';

const ULID_ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

function createUlid(): string {
  const timestamp = Date.now();
  const bytes = new Uint8Array(16);
  if (typeof crypto !== 'undefined' && crypto.getRandomValues) {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }

  let value = BigInt(timestamp) << 80n;
  let randomValue = 0n;
  for (let i = 0; i < 10; i += 1) {
    randomValue = (randomValue << 8n) | BigInt(bytes[i]);
  }
  value |= randomValue;

  let result = '';
  for (let i = 25; i >= 0; i -= 1) {
    const shift = BigInt(i * 5);
    result += ULID_ALPHABET[Number((value >> shift) & 31n)];
  }
  return result;
}

// localStorage wrapper that never lets a quota overflow crash the app.
// partialize already keeps the persisted payload tiny, but a future field
// could grow unexpectedly; if setItem throws QuotaExceededError we evict our
// own key (the only thing we own) and retry once, then give up silently so
// the store keeps working in-memory for the session.
const STORAGE_KEY = 'morpheus-storage';

const memoryFallback: Record<string, string> = {};

const quotaSafeStorage: Storage = {
  get length() {
    try {
      return window.localStorage.length;
    } catch {
      return Object.keys(memoryFallback).length;
    }
  },
  key(index: number) {
    try {
      return window.localStorage.key(index);
    } catch {
      return Object.keys(memoryFallback)[index] ?? null;
    }
  },
  getItem(key: string) {
    try {
      return window.localStorage.getItem(key);
    } catch {
      return key in memoryFallback ? memoryFallback[key] : null;
    }
  },
  removeItem(key: string) {
    try {
      window.localStorage.removeItem(key);
    } catch {
      /* ignore */
    }
    delete memoryFallback[key];
  },
  setItem(key: string, value: string) {
    try {
      window.localStorage.setItem(key, value);
      return;
    } catch (error) {
      // Quota (or private-mode) failure. Drop our own cached blob and retry —
      // a stale oversized value from a previous build is the usual culprit.
      try {
        window.localStorage.removeItem(STORAGE_KEY);
        window.localStorage.setItem(key, value);
        return;
      } catch {
        // Still failing: keep the session alive in memory and warn once.
        console.warn(
          'morpheus-storage: localStorage write failed, falling back to in-memory persistence for this session',
          error
        );
        memoryFallback[key] = value;
      }
    }
  },
  clear() {
    try {
      window.localStorage.clear();
    } catch {
      /* ignore */
    }
    for (const key of Object.keys(memoryFallback)) {
      delete memoryFallback[key];
    }
  },
};

interface MorpheusState {
  // Navigation
  currentView: 'home' | 'project' | 'onboarding';
  setCurrentView: (view: 'home' | 'project' | 'onboarding') => void;

  // Observer mode: true when the workspace was opened through a view-only
  // share link. Read by mutation surfaces (chat composer, checkpoint actions,
  // timeline tools, detail-panel edits) to hide/disable themselves. The
  // gateway enforces read-only server-side regardless of this flag.
  isObserver: boolean;
  setIsObserver: (observer: boolean) => void;

  // Projects
  projects: Project[];
  setProjects: (projects: Project[]) => void;
  currentProject: Project | null;
  createProject: (name: string, description: string) => Project;
  selectProject: (project: Project | null) => void;
  updateProjectStatus: (projectId: string, status: ProjectStatus) => void;
  updateProjectProgress: (projectId: string, progress: number) => void;
  updateProjectScopes: (projectId: string, scopes: ProjectScope[]) => void;
  // True when the user explicitly clicked "back to projects". Persisted so
  // page reloads don't undo the user's intent. The bridge reconciliation
  // effect in App.tsx checks this flag before auto-selecting the active
  // backend project — without it, leaving a project would just snap the
  // user right back in because returnToProjects() is async and the backend
  // may still report the prior project as active.
  userDismissedAutoSelect: boolean;
  setUserDismissedAutoSelect: (dismissed: boolean) => void;

  // Creative Concept
  creativeConcept: CreativeConcept | null;
  setCreativeConcept: (concept: CreativeConcept) => void;

  // Creativity Level
  creativityLevel: CreativityLevel;
  setCreativityLevel: (level: CreativityLevel) => void;

  // Generation Mode
  generationMode: GenerationMode;
  setGenerationMode: (mode: GenerationMode) => void;

  // Outline sockets — each element points at a Story Atom field and renders
  // what is there. Values are keyed by socket id ("outline.synopsis.premise").
  outlineSockets: OutlineSockets | null;

  // Who each entity IS, from Story Atom. Rendered media and status stay on
  // `entities` — Story Atom authors no per-entity image.
  entitySockets: SocketSurface | null;

  // Script + media sockets from Story Atom (no narrative-v5 in the middle).
  scriptSockets: SocketSurface | null;
  mediaSockets: SocketSurface | null;
  outlinePackage: OutlinePackageSnapshot | null;
  scriptsPackage: ScriptsPackageSnapshot | null;
  projectDocument: ProjectDocument | null;

  // Skeleton Plan
  skeletonPlan: SkeletonPlan | null;
  setSkeletonPlan: (plan: SkeletonPlan) => void;
  scriptText: string;
  setScriptText: (script: string) => void;
  requestSkeletonEdit: (feedback: string) => Promise<void>;

  // Entities
  entities: Entity[];
  addEntity: (entity: Entity) => void;
  updateEntity: (id: string, updates: Partial<Entity>) => void;
  uploadEntityImage: (id: string, imageUrl: string) => void;

  // Reference uploads running in the background (DetailPanel drops). The
  // panel no longer holds the operator while these land, so this list is what
  // keeps the approve gate shut until they do — see lib/referenceUploads.ts.
  // Deliberately absent from partialize: a reload kills the requests, so
  // persisting a lock nothing is working on would strand the gate.
  referenceUploads: PendingReferenceUpload[];
  beginReferenceUpload: (upload: PendingReferenceUpload) => void;
  endReferenceUpload: (uploadId: string) => void;

  // Storyboard
  storyboardFrames: StoryboardFrame[];
  setStoryboardFrames: (frames: StoryboardFrame[]) => void;

  // Comic pages (stage-6 render for the comic scope)
  comicPages: ComicPage[];
  setComicPages: (pages: ComicPage[]) => void;
  // The page the strip is pointed at. A comic's strip replaces the video
  // timeline, and the timeline has always had a current thing — selecting a
  // page is what lets the strip step through the issue and what tells the
  // Pages grid which card to bring into view.
  selectedComicPageId: string | null;
  setSelectedComicPageId: (id: string | null) => void;

  // Timeline
  timelineFrames: TimelineFrame[];
  beatFrameSets: BeatFrameSet[];
  timelineBeatSlots: TimelineBeatSlot[];
  dialogueBlocks: DialogueBlock[];
  selectedFrameId: string | null;
  setSelectedFrameId: (id: string | null) => void;
  regenerateFrame: (id: string) => void;
  removeFrame: (id: string) => void;
  expandFrame: (id: string, direction: 'before' | 'after') => void;
  updateFrameImage: (id: string, imageUrl: string, thumbnailUrl?: string | null) => void;
  updateFrameQcStatus: (id: string, qcStatus: TimelineFrame['qcStatus']) => void;
  updateFrameDuration: (id: string, duration: number) => void;
  approveTimeline: () => void;
  linkFrameToDialogue: (frameId: string, dialogueId: string) => void;
  unlinkFrameFromDialogue: (frameId: string) => void;
  distributeFrameDurations: (dialogueId: string) => void;

  // Workers
  workers: WorkerStatus[];
  setWorkers: (workers: WorkerStatus[]) => void;
  updateWorkerStatus: (id: string, status: Partial<WorkerStatus>) => void;

  // Agent Chat
  messages: AgentMessage[];
  setMessages: (messages: AgentMessage[]) => void;
  addMessage: (message: Omit<AgentMessage, 'id' | 'timestamp'>) => void;
  updateMessage: (id: string, updater: (message: AgentMessage) => AgentMessage) => void;
  resolveCheckpoint: (messageId: string) => void;
  focusedItem: AgentFocusItem | null;
  setFocusedItem: (item: AgentFocusItem | null) => void;

  // Conversations (multi-thread chat per project, LLM-standard pattern).
  conversations: import('../services/api').ChatConversationSummary[];
  setConversations: (conversations: import('../services/api').ChatConversationSummary[]) => void;
  upsertConversation: (entry: import('../services/api').ChatConversationSummary) => void;
  removeConversation: (conversationId: string) => void;
  currentConversationId: string | null;
  setCurrentConversationId: (id: string | null) => void;

  // Active Tab
  activeTab: TabType;
  setActiveTab: (tab: TabType) => void;

  // Video
  videoExports: VideoExport[];
  addVideoExport: (export_: VideoExport) => void;
  // The backend's WorkspaceSnapshot.reports, verbatim. Referenced rather than
  // re-declared: the shape was written out twice here and a field added to the
  // snapshot reached neither copy.
  reports: import('../types').WorkspaceReports;
  workflow: WorkflowState;
  setWorkflow: (workflow: WorkflowState) => void;
  // Mirrors the backend's WorkspaceSnapshot.pipelineBlocked field — see
  // workspace_api.derive_pipeline_blocked. Null when the pipeline isn't blocked.
  pipelineBlocked: import('../types').PipelineBlockedRecord | null;
  // Story Atom expected-vs-durable lanes. Kept verbatim so stale, dependency,
  // gate, and retry facts survive workspace normalization/hydration.
  recovery: import('../types').WorkspaceRecovery | null;
  executionState: import('../types').ExecutionState | null;
  // Mirrors WorkspaceSnapshot.schemaUpdate. Null/{stale:false} when the
  // graph is on-spec; carries counts + summary when fields exist in the
  // outline but haven't been lifted onto the structured nodes (AUDIT-2).
  schemaUpdate: import('../types').SchemaUpdateRecord | null;
  hydrateWorkspace: (snapshot: {
    project: Project;
    creativeConcept: CreativeConcept | null;
    skeletonPlan: SkeletonPlan | null;
    outlineSockets?: OutlineSockets | null;
    entitySockets?: SocketSurface | null;
    scriptSockets?: SocketSurface | null;
    mediaSockets?: SocketSurface | null;
    outlinePackage?: OutlinePackageSnapshot | null;
    scriptsPackage?: ScriptsPackageSnapshot | null;
    projectDocument?: ProjectDocument | null;
    scriptText: string;
    entities: Entity[];
    storyboardFrames: StoryboardFrame[];
    timelineFrames: TimelineFrame[];
    comicPages?: ComicPage[];
    beatFrameSets?: BeatFrameSet[];
    timelineBeatSlots?: TimelineBeatSlot[];
    dialogueBlocks: DialogueBlock[];
    workers?: WorkerStatus[];
    messages?: AgentMessage[];
    workflow?: WorkflowState;
    pipelineBlocked?: import('../types').PipelineBlockedRecord | null;
    recovery?: import('../types').WorkspaceRecovery | null;
    executionState?: import('../types').ExecutionState | null;
    schemaUpdate?: import('../types').SchemaUpdateRecord | null;
    reports?: import('../types').WorkspaceReports;
  }) => void;

  // UI State
  isChatOpen: boolean;
  setIsChatOpen: (open: boolean) => void;
  isTimelineExpanded: boolean;
  setIsTimelineExpanded: (expanded: boolean) => void;
  // Three-state timeline: collapsed (header-only bar) → normal (compact
  // thumbnails) → expanded (full gallery). The arrow toggle minimizes first,
  // giving the outline/script/agent panes more vertical room.
  isTimelineCollapsed: boolean;
  setIsTimelineCollapsed: (collapsed: boolean) => void;
  isExportWizardOpen: boolean;
  setIsExportWizardOpen: (open: boolean) => void;
  // Unified Billing & Credits modal — wallet, usage, buy credits, plan management.
  billing: { open: boolean; tab: BillingTab };
  openBilling: (tab?: BillingTab) => void;
  closeBilling: () => void;
  // Every dialog, lightbox and full-screen viewer currently over the studio,
  // by name. Modals live in a dozen components with their own local state,
  // so this is the one place that can answer "is something on top right
  // now?" — which the nav needs, because Back leaves the project entirely
  // and a user reaching to dismiss an overlay should not land there.
  // Registered through the useOverlayLock hook, never set directly.
  openOverlays: string[];
  pushOverlay: (id: string) => void;
  popOverlay: (id: string) => void;
  mediaView: 'prompt' | 'image' | 'video';
  setMediaView: (view: 'prompt' | 'image' | 'video') => void;
  // Clip playback preference shared by the Video tab and the timeline
  // player, so the camera toggle means one thing everywhere it appears.
  videoPlaybackMode: VideoPlaybackMode;
  setVideoPlaybackMode: (mode: VideoPlaybackMode) => void;
  videoRepeat: boolean;
  setVideoRepeat: (repeat: boolean) => void;
  
  // Mobile View State
  mobileView: 'chat' | 'details';
  setMobileView: (view: 'chat' | 'details') => void;
  isTimelineTrayOpen: boolean;
  setIsTimelineTrayOpen: (open: boolean) => void;
  highlightedItem: AgentFocusItem | null;
  setHighlightedItem: (item: AgentFocusItem | null) => void;
  injectFocusToChat: (item: AgentFocusItem) => void;
  
  // Multi-select State (Shift+Click)
  selectedItems: SelectedItem[];
  toggleItemSelection: (item: SelectedItem, isShiftClick: boolean) => void;
  clearSelection: () => void;
  isItemSelected: (id: string) => boolean;

  // Media-Tools timeline cursor mode (slice E-3)
  timelineToolMode: 'select' | 'gap';
  setTimelineToolMode: (mode: 'select' | 'gap') => void;
}

type PersistedMorpheusState = Partial<MorpheusState>;
type CheckpointGate = NonNullable<AgentMessage['checkpoint']>['gate'];

function checkpointGateForStatus(status?: ProjectStatus | null): CheckpointGate | null {
  switch (status) {
    case 'skeleton_review':
      return 'skeleton';
    case 'entity_review':
      return 'entity_review';
    case 'reference_review':
      return 'references';
    case 'script_review':
      return 'script';
    case 'timeline_review':
      return 'timeline';
    case 'video_review':
      return 'video';
    default:
      return null;
  }
}

function isSystemCheckpointForProject(message: AgentMessage, projectId?: string): boolean {
  return Boolean(
    message.role === 'system' &&
      message.checkpoint &&
      (!projectId || !message.checkpoint.projectId || message.checkpoint.projectId === projectId)
  );
}

// Strip a bearer ?access_token=<JWT> from a project cover URL before it is
// persisted to localStorage. Returns the project unchanged when there is no
// token to remove; on a parse failure it drops the cover rather than risk
// leaking the credential to disk. See the partialize comment for the full
// rationale (covers re-resolve at runtime via withBridgeAccessToken).
function stripPersistedCoverToken(project: Project): Project {
  const url = project.coverImageUrl;
  if (!url || !url.includes('access_token')) {
    return project;
  }
  try {
    const isAbsolute = /^[a-z][a-z0-9+.-]*:\/\//i.test(url);
    const parsed = new URL(url, 'http://persist.invalid');
    parsed.searchParams.delete('access_token');
    const query = parsed.searchParams.toString();
    const sanitized = isAbsolute
      ? parsed.toString()
      : `${parsed.pathname}${query ? `?${query}` : ''}${parsed.hash}`;
    return { ...project, coverImageUrl: sanitized };
  } catch {
    return { ...project, coverImageUrl: null };
  }
}

export const useMorpheusStore = create<MorpheusState>()(
  persist(
    (set, get) => ({
      // Navigation
      currentView: 'home',
      setCurrentView: (view) => set({ currentView: view }),

      // Observer mode
      isObserver: false,
      setIsObserver: (observer) => set({ isObserver: observer }),

      // Projects
      projects: [],
      setProjects: (projects) => set(state => ({ projects: mergeProjectListMetadata(state.projects, projects) })),
      currentProject: null,
      userDismissedAutoSelect: false,
      setUserDismissedAutoSelect: (dismissed) => set({ userDismissedAutoSelect: dismissed }),
      createProject: (name, description) => {
        const ulid = createUlid();
        const project: Project = {
          id: `proj-${ulid.toLowerCase()}`,
          ulid,
          name,
          description,
          status: 'onboarding',
          createdAt: new Date(),
          updatedAt: new Date(),
          creativityLevel: 'balanced',
          projectScope: 'film',
          beatBudget: 'auto',
          generationMode: 'assisted',
          progress: 0,
        };
        set((state) => ({
          projects: [project, ...state.projects],
          currentProject: project,
        }));
        return project;
      },
      selectProject: (project) =>
        set((state) => {
          const switchingProject = state.currentProject?.id !== project?.id;
          // Re-selecting the same project is how App reconcile and a late
          // bridge bind refresh the row. Those summaries still carry the
          // create default (`balanced`) until wizard submit, so applying
          // them here snapped Surprise me back to Balanced.
          const creativityLevel = switchingProject
            ? (project?.creativityLevel ?? 'balanced')
            : state.creativityLevel;
          const currentProject = project
            ? switchingProject
              ? project
              : { ...mergeProjectMetadata(state.currentProject ?? undefined, project), creativityLevel }
            : project;
          return {
            currentProject,
            creativityLevel,
            ...(switchingProject
              ? {
                  creativeConcept: null,
                  skeletonPlan: null,
                  outlineSockets: null,
                  entitySockets: null,
                  scriptSockets: null,
                  mediaSockets: null,
                  outlinePackage: null,
                  scriptsPackage: null,
                  projectDocument: null,
                  scriptText: '',
                  entities: [],
                  storyboardFrames: [],
                  timelineFrames: [],
                  comicPages: [],
                  beatFrameSets: [],
                  timelineBeatSlots: [],
                  dialogueBlocks: [],
                  selectedFrameId: null,
                  selectedComicPageId: null,
                  workers: [],
                  messages: [],
                  conversations: [],
                  currentConversationId: null,
                  focusedItem: null,
                  highlightedItem: null,
                  workflow: { approvals: {}, changeRequests: [] },
                  pipelineBlocked: null,
                  recovery: null,
                  executionState: null,
                  schemaUpdate: null,
                  reports: {},
                }
              : {}),
            // Selecting a real project clears the "user wants to be on home"
            // intent so the auto-recovery on next session can run again. The
            // explicit Back-to-projects flow re-sets this to true via
            // setUserDismissedAutoSelect after calling selectProject(null).
            userDismissedAutoSelect: project === null ? true : false,
          };
        }),
      updateProjectStatus: (projectId, status) => {
        const { currentProject } = get();
        if (!currentProject) return;
        if (currentProject.id !== projectId) return;
        set({
          currentProject: { ...currentProject, status },
          projects: get().projects.map((p) =>
            p.id === projectId ? { ...p, status } : p
          ),
        });
      },
      updateProjectProgress: (projectId, progress) => {
        const { currentProject } = get();
        if (!currentProject) return;
        if (currentProject.id !== projectId) return;
        set({
          currentProject: { ...currentProject, progress },
          projects: get().projects.map((p) =>
            p.id === projectId ? { ...p, progress } : p
          ),
        });
      },
      // The scope the backend just accepted. The wizard is where a project's
      // scope is chosen, but the summary that carries it into the workspace
      // (tab strip, page strip vs video timeline, gate copy) is fetched before
      // that choice exists -- and a summary served off the durable row is
      // whatever creation defaulted to. Without this the studio ran the film
      // shell over a comic until a workspace snapshot happened to correct it.
      updateProjectScopes: (projectId, scopes) => {
        const { currentProject } = get();
        if (!currentProject) return;
        if (currentProject.id !== projectId) return;
        if (!scopes.length) return;
        const patch = { projectScope: scopes[0], projectScopes: scopes };
        set({
          currentProject: { ...currentProject, ...patch },
          projects: get().projects.map((p) =>
            p.id === projectId ? { ...p, ...patch } : p
          ),
        });
      },

      // Creative Concept
      creativeConcept: null,
      setCreativeConcept: (concept) => set({ creativeConcept: concept }),

      // Creativity Level
      creativityLevel: 'balanced',
      setCreativityLevel: (level) => set((state) => ({
        creativityLevel: level,
        currentProject: state.currentProject
          ? { ...state.currentProject, creativityLevel: level }
          : state.currentProject,
        projects: state.projects.map((project) =>
          project.id === state.currentProject?.id
            ? { ...project, creativityLevel: level }
            : project
        ),
      })),

      // Generation Mode
      generationMode: 'assisted',
      setGenerationMode: (mode) => set({ generationMode: mode }),

      outlineSockets: null,
      entitySockets: null,
      scriptSockets: null,
      mediaSockets: null,
      outlinePackage: null,
      scriptsPackage: null,
      projectDocument: null,

      // Skeleton Plan
      skeletonPlan: null,
      setSkeletonPlan: (plan) => set({ skeletonPlan: plan }),
      scriptText: '',
      setScriptText: (scriptText) => set({ scriptText }),
      requestSkeletonEdit: async (feedback) => {
        const projectId = get().currentProject?.id;
        if (!projectId) return;
        const skeletonPlan = await SkeletonAPI.requestEdit(projectId, feedback);
        set({ skeletonPlan });
      },

      // Entities
      entities: [],
      addEntity: (entity) =>
        set((state) => ({ entities: [...state.entities, entity] })),
      updateEntity: (id, updates) =>
        set((state) => ({
          entities: state.entities.map((e) =>
            e.id === id ? { ...e, ...updates,
              sourceImageUrl: 'imageUrl' in updates
                ? updates.sourceImageUrl || updates.imageUrl
                : 'sourceImageUrl' in updates ? updates.sourceImageUrl : e.sourceImageUrl,
            } : e
          ),
        })),
      uploadEntityImage: (id, imageUrl) =>
        set((state) => ({
          entities: state.entities.map((e) =>
            e.id === id ? { ...e, imageUrl, sourceImageUrl: imageUrl, status: 'complete' } : e
          ),
        })),

      // Background reference uploads
      referenceUploads: [],
      beginReferenceUpload: (upload) =>
        set((state) => ({
          referenceUploads: [
            ...state.referenceUploads.filter((entry) => entry.id !== upload.id),
            upload,
          ],
        })),
      // Always called from a finally: an upload that failed must still release
      // the gate, or one bad drop parks the project on a permanently locked
      // approve button with nothing left in flight to unlock it.
      endReferenceUpload: (uploadId) =>
        set((state) => ({
          referenceUploads: state.referenceUploads.filter((entry) => entry.id !== uploadId),
        })),

      // Storyboard
      storyboardFrames: [],
      setStoryboardFrames: (frames) => set({ storyboardFrames: frames }),

      comicPages: [],
      setComicPages: (pages) => set({ comicPages: pages }),
      selectedComicPageId: null,
      setSelectedComicPageId: (id) => set({ selectedComicPageId: id }),

      // Timeline
      timelineFrames: [],
      beatFrameSets: [],
      timelineBeatSlots: [],
      dialogueBlocks: [],
      selectedFrameId: null,
      setSelectedFrameId: (id) => set({ selectedFrameId: id }),
      regenerateFrame: (id) => {
        console.log('Regenerating frame:', id);
        // In real implementation, this would trigger frame regeneration
      },
      removeFrame: (id) => {
        set((state) => ({
          timelineFrames: state.timelineFrames.filter((f) => f.id !== id),
        }));
      },
      expandFrame: (id, direction) => {
        console.log('Expanding frame:', id, direction);
        // In real implementation, this would add new frames
      },
      updateFrameImage: (id, imageUrl, thumbnailUrl) => {
        const nextThumbnail = thumbnailUrl || imageUrl;
        set((state) => ({
          storyboardFrames: state.storyboardFrames.map((frame) =>
            frame.id === id
              ? { ...frame, imageUrl, sourceImageUrl: imageUrl, thumbnailUrl: nextThumbnail, status: 'complete' }
              : frame
          ),
          timelineFrames: state.timelineFrames.map((frame) =>
            frame.id === id
              ? { ...frame, imageUrl, thumbnailUrl: nextThumbnail, status: 'complete' }
              : frame
          ),
        }));
      },
      updateFrameQcStatus: (id, qcStatus) => {
        // QC state renders on the timeline cards only (StoryboardFrame has no
        // qcStatus field).
        set((state) => ({
          timelineFrames: state.timelineFrames.map((frame) =>
            frame.id === id && frame.qcStatus !== qcStatus ? { ...frame, qcStatus } : frame
          ),
        }));
      },
      updateFrameDuration: (id, duration) => {
        set((state) => ({
          timelineFrames: state.timelineFrames.map((f) =>
            f.id === id ? { ...f, duration: Math.max(2, Math.min(15, duration)) } : f
          ),
        }));
        // Redistribute durations if frame is linked to dialogue
        const frame = get().timelineFrames.find((f) => f.id === id);
        if (frame?.dialogueId) {
          get().distributeFrameDurations(frame.dialogueId);
        }
      },
      approveTimeline: () => {
        const projectId = get().currentProject?.id;
        if (projectId) {
          get().updateProjectStatus(projectId, 'generating_video');
        }
      },
      linkFrameToDialogue: (frameId, dialogueId) => {
        set((state) => ({
          timelineFrames: state.timelineFrames.map((f) =>
            f.id === frameId ? { ...f, dialogueId } : f
          ),
          dialogueBlocks: state.dialogueBlocks.map((d) =>
            d.id === dialogueId
              ? { ...d, linkedFrameIds: [...new Set([...d.linkedFrameIds, frameId])] }
              : d
          ),
        }));
        get().distributeFrameDurations(dialogueId);
      },
      unlinkFrameFromDialogue: (frameId) => {
        const frame = get().timelineFrames.find((f) => f.id === frameId);
        if (!frame?.dialogueId) return;
        const dialogueId = frame.dialogueId;
        
        set((state) => ({
          timelineFrames: state.timelineFrames.map((f) =>
            f.id === frameId ? { ...f, dialogueId: undefined } : f
          ),
          dialogueBlocks: state.dialogueBlocks.map((d) =>
            d.id === dialogueId
              ? { ...d, linkedFrameIds: d.linkedFrameIds.filter((id) => id !== frameId) }
              : d
          ),
        }));
        get().distributeFrameDurations(dialogueId);
      },
      distributeFrameDurations: (dialogueId) => {
        const dialogue = get().dialogueBlocks.find((d) => d.id === dialogueId);
        if (!dialogue || dialogue.linkedFrameIds.length === 0) return;
        
        const durationPerFrame = Math.max(2, dialogue.duration / dialogue.linkedFrameIds.length);
        
        set((state) => ({
          timelineFrames: state.timelineFrames.map((f) =>
            dialogue.linkedFrameIds.includes(f.id)
              ? { ...f, duration: Math.round(durationPerFrame * 10) / 10 }
              : f
          ),
        }));
      },

      // Workers
      workers: [],
      setWorkers: (workers) => set({ workers }),
      updateWorkerStatus: (id, status) =>
        set((state) => ({
          workers: state.workers.map((w) =>
            w.id === id ? { ...w, ...status } : w
          ),
        })),

      // Agent Chat
      messages: [],
      setMessages: (messages) =>
        set((state) => {
          const projectId = state.currentProject?.id;
          const activeGate = checkpointGateForStatus(state.currentProject?.status);
          const systemMessages = state.messages.filter(
            (message) =>
              isSystemCheckpointForProject(message, projectId) &&
              message.checkpoint?.gate === activeGate &&
              !message.checkpoint.resolved
          );
          return { messages: [...systemMessages, ...messages.filter((message) => message.role !== 'system')] };
        }),
      addMessage: (message) =>
        set((state) => {
          const nextMessage: AgentMessage = {
            ...message,
            id: `msg-${Date.now()}`,
            timestamp: new Date(),
          };
          const projectId = nextMessage.checkpoint?.projectId ?? state.currentProject?.id;
          const messagesToKeep = nextMessage.checkpoint
            ? state.messages.filter((existing) => !isSystemCheckpointForProject(existing, projectId))
            : state.messages;
          return {
            messages: [...messagesToKeep, nextMessage],
          };
        }),
      updateMessage: (id, updater) =>
        set((state) => ({
          messages: state.messages.map((message) => (message.id === id ? updater(message) : message)),
        })),
      resolveCheckpoint: (messageId) =>
        set((state) => ({
          messages: state.messages.filter(
            (message) => !(message.id === messageId && message.role === 'system' && message.checkpoint)
          ),
        })),
      focusedItem: null,
      setFocusedItem: (item) =>
        set((state) => {
          const current = state.focusedItem;
          if (current === item) {
            return state;
          }
          if (
            current
            && item
            && current.id === item.id
            && current.type === item.type
          ) {
            return state;
          }
          return { focusedItem: item };
        }),

      // Conversations
      conversations: [],
      setConversations: (conversations) => set({ conversations }),
      upsertConversation: (entry) =>
        set((state) => {
          const existing = state.conversations.findIndex((c) => c.id === entry.id);
          if (existing < 0) {
            return { conversations: [entry, ...state.conversations] };
          }
          const next = [...state.conversations];
          next[existing] = entry;
          // Re-sort by updated_at desc so the newly-touched one floats up.
          next.sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''));
          return { conversations: next };
        }),
      removeConversation: (conversationId) =>
        set((state) => ({
          conversations: state.conversations.filter((c) => c.id !== conversationId),
          currentConversationId:
            state.currentConversationId === conversationId ? null : state.currentConversationId,
        })),
      currentConversationId: null,
      setCurrentConversationId: (id) => set({ currentConversationId: id }),

      // Active Tab
      activeTab: 'outline',
      setActiveTab: (tab) => set({ activeTab: tab }),

      // Video
      videoExports: [],
      addVideoExport: (export_) =>
        set((state) => ({
          videoExports: [...state.videoExports, export_],
        })),
      workflow: { approvals: {}, changeRequests: [] },
      setWorkflow: (workflow) => set({ workflow }),
      pipelineBlocked: null,
      recovery: null,
      executionState: null,
      schemaUpdate: null,
      reports: {},
      hydrateWorkspace: (snapshot) => {
        let shouldPrecache = false;
        set((state) => {
          // A shared canonical ID does not make cloud and local views interchangeable.
          // Reject stale responses before they can overwrite either the selected
          // workspace or its directory card.
          if (state.currentProject?.id === snapshot.project.id
              && (state.currentProject.localPath ?? null) !== (snapshot.project.localPath ?? null)) {
            return state;
          }
          const projects = state.projects.some((project) => project.id === snapshot.project.id)
            ? state.projects.map((project) =>
                project.id === snapshot.project.id
                  && (project.localPath ?? null) === (snapshot.project.localPath ?? null)
                  ? mergeProjectMetadata(project, snapshot.project)
                  : project
              )
            : [snapshot.project, ...state.projects];

          // Background requests, websocket pushes, and chat replies can finish
          // after the operator has switched projects or gone back home. Those
          // snapshots may refresh the project list card, but they must not
          // rebind the active workspace or navigation state.
          if (state.currentProject?.id !== snapshot.project.id) {
            return { projects };
          }

          const currentStoreRevision = state.projectDocument?.projectId === snapshot.project.id
            ? state.projectDocument.storeRevision ?? state.projectDocument.commitSequence ?? 0 : -1;
          const incomingStoreRevision = snapshot.projectDocument?.projectId === snapshot.project.id
            ? snapshot.projectDocument.storeRevision ?? snapshot.projectDocument.commitSequence ?? 0 : -1;
          if (currentStoreRevision > incomingStoreRevision) {
            // A slower local read may finish after a newer durable Store read.
            // Keep the newer accepted graph/UI state and wait for the next poll.
            return { projects: state.projects };
          }

          shouldPrecache = true;
          const incomingFrameIds = new Set(snapshot.timelineFrames.map((frame) => frame.id));
          const selectedFrameId = state.selectedFrameId && incomingFrameIds.has(state.selectedFrameId)
            ? state.selectedFrameId
            : snapshot.beatFrameSets?.find((beatSet) => beatSet.selectedFrameId)?.selectedFrameId
              ?? snapshot.timelineFrames[0]?.id
              ?? null;
          // The strip's pointer survives a poll — pages keep arriving during a
          // render, and resetting the selection every few seconds would drag
          // the operator back to page 1 mid-read. It only clears if the page
          // it names is genuinely gone from the issue.
          const incomingPages = snapshot.comicPages ?? [];
          const selectedComicPageId =
            state.selectedComicPageId
            && incomingPages.some((page) => page.id === state.selectedComicPageId)
              ? state.selectedComicPageId
              : null;
          return {
            // Shallow-merge into the existing currentProject so partial WS
            // snapshots (status/progress absent) do not overwrite those fields
            // with undefined and stale the getContinueGate check.
            //
            // During the wizard the durable row still has the create default
            // (`balanced`). A workspace/WS snapshot must not clobber a pick
            // the operator has not submitted yet.
            currentProject: {
              ...mergeProjectMetadata(state.currentProject ?? undefined, snapshot.project),
              ...(state.currentView === 'onboarding'
                ? { creativityLevel: state.creativityLevel }
                : {}),
            },
            creativityLevel:
              state.currentView === 'onboarding'
                ? state.creativityLevel
                : snapshot.project.creativityLevel,
            projects,
            creativeConcept: snapshot.creativeConcept,
            skeletonPlan: snapshot.skeletonPlan,
            outlineSockets: snapshot.outlineSockets ?? null,
            entitySockets: snapshot.entitySockets ?? null,
            scriptSockets: snapshot.scriptSockets ?? null,
            mediaSockets: snapshot.mediaSockets ?? null,
            outlinePackage: snapshot.outlinePackage ?? null,
            scriptsPackage: snapshot.scriptsPackage ?? null,
            projectDocument: snapshot.projectDocument ?? null,
            scriptText: snapshot.scriptText,
            entities: snapshot.entities,
            storyboardFrames: snapshot.storyboardFrames,
            comicPages: incomingPages,
            timelineFrames: snapshot.timelineFrames,
            beatFrameSets: snapshot.beatFrameSets || [],
            timelineBeatSlots: snapshot.timelineBeatSlots || [],
            selectedFrameId,
            selectedComicPageId,
            dialogueBlocks: snapshot.dialogueBlocks,
            workers: snapshot.workers || [],
            // Conversation history is owned by /chat/conversations now. A
            // workspace poll can be empty or legacy-shaped, so preserve the
            // loaded conversation and let AgentChat apply explicit history
            // reads only.
            messages: state.messages,
            workflow: snapshot.workflow || { approvals: {}, changeRequests: [] },
            // Allow snapshot to clear the banner by sending an explicit null —
            // a partial WS update that omits the field shouldn't accidentally
            // wipe a known block. Treat undefined as "no change", null/value as
            // authoritative.
            pipelineBlocked:
              snapshot.pipelineBlocked === undefined
                ? state.pipelineBlocked
                : snapshot.pipelineBlocked,
            recovery:
              snapshot.recovery === undefined
                ? state.recovery
                : snapshot.recovery,
            executionState:
              snapshot.executionState === undefined
                ? state.executionState
                : snapshot.executionState,
            schemaUpdate:
              snapshot.schemaUpdate === undefined
                ? state.schemaUpdate
                : snapshot.schemaUpdate,
            reports: snapshot.reports || {},
          };
        });
        // Fire a background preload pass only for the active workspace. Browser
        // HTTP cache keys on URL, so when LeftPanel / TimelineBar / DetailPanel
        // subsequently render their <img src=...> the bytes are already hot.
        // Kicks off async after the set() so it can't block the render tick.
        if (!shouldPrecache) {
          return;
        }
        try {
          precacheWorkspaceMedia(snapshot);
        } catch (error) {
          // Preloading is a pure optimisation — never let a preload error
          // cascade into a broken workspace hydrate. Log and move on.
          console.warn('precacheWorkspaceMedia failed:', error);
        }
      },

      // UI State
      isChatOpen: true,
      setIsChatOpen: (open) => set({ isChatOpen: open }),
      isTimelineExpanded: false,
      setIsTimelineExpanded: (expanded) => set({ isTimelineExpanded: expanded }),
      isTimelineCollapsed: false,
      setIsTimelineCollapsed: (collapsed) => set({ isTimelineCollapsed: collapsed }),
      isExportWizardOpen: false,
      setIsExportWizardOpen: (open) => set({ isExportWizardOpen: open }),
      billing: { open: false, tab: 'wallet' },
      openBilling: (tab = 'wallet') => set({ billing: { open: true, tab } }),
      closeBilling: () => set((state) => ({ billing: { ...state.billing, open: false } })),
      openOverlays: [],
      // Idempotent on purpose: React may run an effect twice in StrictMode,
      // and a double-push that never balances would leave Back disabled for
      // the rest of the session.
      pushOverlay: (id) =>
        set((state) =>
          state.openOverlays.includes(id)
            ? state
            : { openOverlays: [...state.openOverlays, id] },
        ),
      popOverlay: (id) =>
        set((state) =>
          state.openOverlays.includes(id)
            ? { openOverlays: state.openOverlays.filter((entry) => entry !== id) }
            : state,
        ),
      mediaView: 'image',
      setMediaView: (view) => set({ mediaView: view }),
      videoPlaybackMode: 'single',
      setVideoPlaybackMode: (mode) => set({ videoPlaybackMode: mode }),
      videoRepeat: false,
      setVideoRepeat: (repeat) => set({ videoRepeat: repeat }),
      
      // Mobile View State
      mobileView: 'chat',
      setMobileView: (view) => set({ mobileView: view }),
      isTimelineTrayOpen: false,
      setIsTimelineTrayOpen: (open) => set({ isTimelineTrayOpen: open }),
      highlightedItem: null,
      setHighlightedItem: (item) => set({ highlightedItem: item }),
      injectFocusToChat: (item) => {
        set({ highlightedItem: item, focusedItem: item });
        // Add a message draft with @ mention
        const draftMessage = `@${item.name} `;
        // Store draft in a way the chat input can access it
        window.__chatDraft = draftMessage;
      },
      
      // Multi-select State (Shift+Click)
      selectedItems: [],
      toggleItemSelection: (item, isShiftClick) => {
        set((state) => {
          const exists = state.selectedItems.find((i) => i.id === item.id);
          
          if (!isShiftClick) {
            // Without shift, replace selection with single item (or toggle off)
            if (exists && state.selectedItems.length === 1) {
              return { selectedItems: [] };
            }
            return { selectedItems: [item] };
          }
          
          // With shift, toggle in multi-select
          if (exists) {
            return { selectedItems: state.selectedItems.filter((i) => i.id !== item.id) };
          }
          return { selectedItems: [...state.selectedItems, item] };
        });
      },
      clearSelection: () => set({ selectedItems: [], focusedItem: null, highlightedItem: null }),
      isItemSelected: (id) => {
        return get().selectedItems.some((i) => i.id === id);
      },

      timelineToolMode: 'select',
      setTimelineToolMode: (mode) => set({ timelineToolMode: mode }),
    }),
    {
      name: 'morpheus-storage',
      // Quota-safe storage. The workspace collections used to be cached in
      // localStorage, which on a mid-pipeline project serialised to >5MB and
      // tripped `Failed to execute 'setItem' on 'Storage': ... exceeded the
      // quota`, crashing every subsequent persist write. The collections are
      // now dropped from partialize (they are server-authoritative — every
      // project load re-fetches them via refreshWorkspace -> hydrateWorkspace),
      // but we still guard setItem so a future oversized write can never wedge
      // the app: on quota failure we evict our own key and retry once, and if
      // that still fails we degrade to in-memory only rather than throw.
      storage: createJSONStorage(() => quotaSafeStorage),
      // v3 (2026-04-22): volume detach + scaffold-only hydrate + signed
      // URL rewrites changed every imageUrl / videoUrl / thumbnailUrl
      // shape in the workspace snapshot. Cached entities / frames from
      // v2 carry old /api/projects/:id/file/... URLs that no longer
      // resolve cleanly on the new backend. Force a one-time purge of
      // the workspace collections so refreshWorkspace re-fetches with
      // fresh CDN-signed URLs. projects + currentProject are preserved
      // so the user still lands on their last project.
      // v4 (2026-06-30): stop caching the workspace in localStorage. The
      // heavy collections were dropped from partialize because they
      // serialised past the 5MB quota and crashed every persist write. Bump
      // the version so any existing oversized v3 blob is migrated (the heavy
      // keys are stripped here, then the new partialize rewrites a small
      // payload on the next persist).
      version: 4,
      migrate: (persistedState: unknown, fromVersion: number) => {
        const state =
          persistedState && typeof persistedState === 'object'
            ? { ...(persistedState as PersistedMorpheusState) }
            : {};
        const isLegacyMockProjectId = (id: unknown) =>
          typeof id === 'string' && /^proj-\d+$/.test(id);

        const projects = Array.isArray(state.projects)
          ? state.projects.filter(
              (project): project is Project => Boolean(project) && !isLegacyMockProjectId(project.id)
            )
          : [];
        const currentProject =
          state.currentProject && !isLegacyMockProjectId(state.currentProject.id)
            ? state.currentProject
            : null;

        // v2 -> v3: wipe the cached workspace data. It had stale URLs
        // that predated the scaffold-only hydrate + Supabase signed-URL
        // rewrites.
        if (fromVersion < 3) {
          return {
            ...state,
            projects,
            currentProject,
            entities: [],
            storyboardFrames: [],
            timelineFrames: [],
            beatFrameSets: [],
            timelineBeatSlots: [],
            dialogueBlocks: [],
            videoExports: [],
            reports: {} as PersistedMorpheusState['reports'],
            skeletonPlan: undefined,
            scriptText: '',
          };
        }

        // v3 -> v4: drop the cached workspace collections. They are
        // re-fetched from the backend on project load, and keeping them here
        // is what overflowed the localStorage quota.
        // Clone-and-delete rather than destructure-to-omit: the throwaway
        // `_entities`-style bindings a destructure would create each trip
        // no-unused-vars. Every key is optional on Partial<MorpheusState>, so
        // delete is type-safe here.
        const lean: PersistedMorpheusState = { ...state };
        delete lean.entities;
        delete lean.storyboardFrames;
        delete lean.timelineFrames;
        delete lean.beatFrameSets;
        delete lean.timelineBeatSlots;
        delete lean.dialogueBlocks;
        delete lean.videoExports;
        delete lean.reports;
        delete lean.workflow;

        return {
          ...lean,
          projects,
          currentProject,
        };
      },
      // Persist ONLY lightweight, genuinely-local UI/authoring state. The
      // heavy workspace collections (entities, storyboardFrames,
      // timelineFrames, dialogueBlocks, videoExports, reports, workflow) are
      // server-authoritative and re-fetched on every project load, so caching
      // them here added megabytes for zero benefit and blew the quota. Keep
      // them out of localStorage entirely.
      partialize: (state) => ({
        // SECURITY (launch blocker): never let a bearer access_token reach
        // localStorage. Cover URLs are stamped with ?access_token=<JWT> so
        // <img> requests authenticate (services/bridge.ts withBridgeAccessToken);
        // strip that token before persisting. Covers still render — in-memory
        // state keeps the tokened URL for the session, and on reload
        // HomeScreen re-applies a fresh token via
        // withBridgeAccessToken(project.coverImageUrl). The token is
        // short-lived, so the persisted copy was never a reliable render
        // source anyway.
        // TODO(media-signed-urls): route all media through /media/signed-urls
        // + a short-lived WS ticket so cover URLs embed no credential at all.
        projects: state.projects.map(stripPersistedCoverToken),
        currentProject: state.currentProject
          ? stripPersistedCoverToken(state.currentProject)
          : state.currentProject,
        // Persisted so a reload lands where the user actually was. Without it
        // every reload came back as 'home' while still holding currentProject,
        // and App.tsx inferred "resume the project" from that mismatch —
        // opening the studio dropped you into the last project instead of the
        // directory. The view is the user's own last navigation; it does not
        // need reconstructing from a leftover selection.
        currentView: state.currentView,
        creativeConcept: state.creativeConcept,
        creativityLevel: state.creativityLevel,
        generationMode: state.generationMode,
        videoPlaybackMode: state.videoPlaybackMode,
        skeletonPlan: state.skeletonPlan,
        scriptText: state.scriptText,
        // Observer sessions must not leak the shared project into the
        // browser's persisted studio state — a later owner login on the same
        // browser would otherwise try to reopen a project it doesn't own.
        // Spread last so it overrides the keys above.
        ...(state.isObserver
          ? {
              projects: [],
              currentProject: null,
              creativeConcept: null,
              skeletonPlan: null,
              scriptText: '',
            }
          : {}),
      }),
    }
  )
);

configureProjectSurfaceReader(() => useMorpheusStore.getState().currentProject);

// Domain-scoped selector hooks. Components should prefer these over
// useMorpheusStore(s => s.x) to avoid re-renders from unrelated slices.
// This is a stepping stone toward splitting into separate Zustand stores.
// useShallow is REQUIRED here: these selectors return a fresh object every
// call, and zustand v5 compares snapshots with Object.is — without shallow
// equality the first consumer render-loops ("getSnapshot should be cached").
export const useProjectSlice = () =>
  useMorpheusStore(useShallow((s) => ({
    projects: s.projects,
    setProjects: s.setProjects,
    currentProject: s.currentProject,
    createProject: s.createProject,
    selectProject: s.selectProject,
    updateProjectStatus: s.updateProjectStatus,
    updateProjectProgress: s.updateProjectProgress,
    updateProjectScopes: s.updateProjectScopes,
    userDismissedAutoSelect: s.userDismissedAutoSelect,
    setUserDismissedAutoSelect: s.setUserDismissedAutoSelect,
  })));

export const useTimelineSlice = () =>
  useMorpheusStore(useShallow((s) => ({
    timelineFrames: s.timelineFrames,
    dialogueBlocks: s.dialogueBlocks,
    selectedFrameId: s.selectedFrameId,
    setSelectedFrameId: s.setSelectedFrameId,
    regenerateFrame: s.regenerateFrame,
    removeFrame: s.removeFrame,
    expandFrame: s.expandFrame,
    updateFrameDuration: s.updateFrameDuration,
    approveTimeline: s.approveTimeline,
    linkFrameToDialogue: s.linkFrameToDialogue,
    unlinkFrameFromDialogue: s.unlinkFrameFromDialogue,
    distributeFrameDurations: s.distributeFrameDurations,
  })));

export const useChatSlice = () =>
  useMorpheusStore(useShallow((s) => ({
    messages: s.messages,
    setMessages: s.setMessages,
    addMessage: s.addMessage,
    updateMessage: s.updateMessage,
    resolveCheckpoint: s.resolveCheckpoint,
    focusedItem: s.focusedItem,
    setFocusedItem: s.setFocusedItem,
    conversations: s.conversations,
    setConversations: s.setConversations,
    upsertConversation: s.upsertConversation,
    removeConversation: s.removeConversation,
    currentConversationId: s.currentConversationId,
    setCurrentConversationId: s.setCurrentConversationId,
  })));

export const useWorkerSlice = () =>
  useMorpheusStore(useShallow((s) => ({
    workers: s.workers,
    setWorkers: s.setWorkers,
    updateWorkerStatus: s.updateWorkerStatus,
  })));

export const useVideoSlice = () =>
  useMorpheusStore(useShallow((s) => ({
    videoExports: s.videoExports,
    addVideoExport: s.addVideoExport,
    reports: s.reports,
  })));
