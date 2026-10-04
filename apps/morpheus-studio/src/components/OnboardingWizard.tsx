import { useState, useCallback, useRef, useEffect } from 'react';
import { toast } from 'sonner';
import { useMorpheusStore } from '../store';
import { useWindowSize } from '../hooks/useWindowSize';
import API from '../services/api';
import { bridgeService } from '../services';
import {
  Lock,
  Scale,
  Zap,
  Check,
  Upload,
  FileText,
  Image,
  X,
  Loader2
} from 'lucide-react';
import type { CreativityLevel, MediaStyle, ProjectScope, SourceDocument, VisualReferenceSeed, VisualReferenceType } from '../types';
import { MEDIA_STYLES } from '../types';
import { PIPELINE_WORKER_NAMES } from '../lib/pipelineDisplay';
import { PROJECT_SCOPE_OPTIONS, defaultMediaStyleForScope } from '../lib/projectScopes';
import { clearStudioProjectLinkFromLocation } from '../lib/studioProjectHistory';

// Name and one line each. The three-bullet lists these cards used to carry
// were the same idea said twice: nobody reads nine bullets to pick between
// three options, and the line under the name already answers the question.
const creativityLevels: {
  level: CreativityLevel;
  name: string;
  description: string;
  icon: React.ElementType;
}[] = [
  {
    level: 'strict',
    name: 'Stick to it',
    description: 'Match what you wrote, shot for shot.',
    icon: Lock,
  },
  {
    level: 'balanced',
    name: 'Balanced',
    description: 'Follow your story, with room to breathe.',
    icon: Scale,
  },
  {
    level: 'creative',
    name: 'Surprise me',
    description: 'Keep the story, take the visuals further.',
    icon: Zap,
  },
];


const ALLOWED_FILE_TYPES = [
  'application/pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'text/markdown',
  'text/plain',
  'image/png',
  'image/jpeg',
  'image/webp',
];

const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.md', '.txt', '.png', '.jpg', '.jpeg', '.webp'];
const IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp'];
const MAX_VISUAL_REFERENCES = 14;
const VISUAL_REFERENCE_TYPES: Array<{ value: Exclude<VisualReferenceType, ''>; label: string }> = [
  { value: 'location', label: 'Location' },
  { value: 'aesthetic', label: 'Aesthetic' },
  { value: 'prop', label: 'Prop' },
  { value: 'cast', label: 'Cast' },
];

const MIN_FRAME_BUDGET = 1;
const MAX_FRAME_BUDGET = 200;

function clampFrameBudget(value: unknown): number {
  const parsed = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(parsed)) return 24;
  return Math.min(MAX_FRAME_BUDGET, Math.max(MIN_FRAME_BUDGET, Math.round(parsed)));
}

interface UploadedFile {
  id: string;
  name: string;
  type: string;
  size: number;
  file?: File;
  previewUrl?: string;
  referenceLabel: string;
  referenceType: VisualReferenceType;
}

function isImageLike(type: string, name: string): boolean {
  const lowerName = name.toLowerCase();
  return type.startsWith('image/') || IMAGE_EXTENSIONS.some((extension) => lowerName.endsWith(extension));
}

function uploadId(file: File): string {
  return `${file.name}-${file.size}-${file.lastModified}-${Math.random().toString(36).slice(2)}`;
}

// Media style preview colors (fallback when no thumbnail image is provided)
const MEDIA_STYLE_PREVIEWS: Record<MediaStyle, { gradient: string }> = {
  new_digital_anime: { gradient: 'linear-gradient(135deg, #6b8cff 0%, #9a6cff 100%)' },
  live_retro_grain: { gradient: 'linear-gradient(135deg, #7a5639 0%, #c39a68 100%)' },
  chiaroscuro_live: { gradient: 'linear-gradient(135deg, #1d0b0b 0%, #6f1d1b 45%, #d97706 100%)' },
  chiaroscuro_3d: { gradient: 'linear-gradient(135deg, #120b20 0%, #243b53 50%, #d97706 100%)' },
  chiaroscuro_anime: { gradient: 'linear-gradient(135deg, #1f102e 0%, #6b1f3a 55%, #f59e0b 100%)' },
  black_ink_anime: { gradient: 'linear-gradient(135deg, #050505 0%, #3b3b3b 100%)' },
  live_soft_light: { gradient: 'linear-gradient(135deg, #f5d8c7 0%, #e9bfa3 100%)' },
  live_clear: { gradient: 'linear-gradient(135deg, #d9d9d9 0%, #f7f7f7 40%, #8a8a8a 100%)' },
  claymation: { gradient: 'linear-gradient(135deg, #8a4a32 0%, #d08a5e 55%, #b3653f 100%)' },
  '2d_animation': { gradient: 'linear-gradient(135deg, #2f9be0 0%, #7fd1f0 50%, #ffd166 100%)' },
  western_comic: { gradient: 'linear-gradient(135deg, #14276b 0%, #c62828 55%, #f4c81f 100%)' },
};

export function OnboardingWizard({ viewerRole: _viewerRole }: { viewerRole?: string }) {
  const { isMobile } = useWindowSize();
  const { 
    currentProject, 
    setCurrentView, 
    selectProject,
    creativityLevel, 
    setCreativityLevel,
    setCreativeConcept,
    updateProjectStatus,
    updateProjectScopes,
    setWorkers,
  } = useMorpheusStore();

  const [step, setStep] = useState(1);
  const [isDragging, setIsDragging] = useState(false);
  const [uploadedFiles, setUploadedFiles] = useState<UploadedFile[]>([]);
  // Pre-fill from the create-modal description so the user doesn't have to
  // retype what they already entered when the project was created. The
  // backend stores the modal text on the project as `description` (sourced
  // from onboarding_config.initialDescription), and the wizard's submit
  // overwrites this with the real concept text.
  const [ideaText, setIdeaText] = useState(() => currentProject?.description ?? '');
  // A project is one scope. Stored as a list because legacy rows carry
  // several and every backend reader is written against a list.
  const [projectScopes, setProjectScopes] = useState<ProjectScope[]>(() =>
    currentProject?.projectScopes?.length
      ? currentProject.projectScopes
      : [currentProject?.projectScope ?? 'film'],
  );
  const [selectedMediaStyle, setSelectedMediaStyle] = useState<MediaStyle>(() =>
    defaultMediaStyleForScope(
      currentProject?.projectScopes?.[0] ?? currentProject?.projectScope,
    ),
  );
  // Visual language is chosen on step 1, the scope on step 2 — so the style
  // default cannot read the scope when it is first shown. Track whether the
  // user actually picked a style: while they have not, the scope they choose
  // next sets it, and once they have, nothing overrides them.
  const [mediaStyleTouched, setMediaStyleTouched] = useState(false);
  // Produce target for Story Atom --frame-budget / ensemble frameBudget.
  const [frameBudget, setFrameBudget] = useState<number>(24);
  // Local like scope/style: the store row still says `balanced` until submit,
  // and a same-project rebind used to snap Surprise me back to Balanced.
  const [selectedCreativity, setSelectedCreativity] = useState<CreativityLevel>(
    () => currentProject?.creativityLevel ?? creativityLevel,
  );
  const [expandStory, setExpandStory] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isLoadingConcept, setIsLoadingConcept] = useState(() => bridgeService.isAvailable());
  const [conceptLoadFailed, setConceptLoadFailed] = useState(false);
  const [savedVisualReferences, setSavedVisualReferences] = useState<VisualReferenceSeed[]>([]);
  const uploadedFilesRef = useRef<UploadedFile[]>([]);
  const conceptProjectId = currentProject?.id;

  // A reopened draft may have a durable source but no generated description.
  // Read the real concept rather than relying on browser state or that summary.
  useEffect(() => {
    if (!conceptProjectId || !bridgeService.isAvailable()) {
      setIsLoadingConcept(false);
      return;
    }
    let cancelled = false;
    setIsLoadingConcept(true);
    setConceptLoadFailed(false);
    API.concept.get(conceptProjectId).then((saved) => {
      if (cancelled) return;
      setIdeaText((current) => saved.sourceText || saved.synopsis || current);
      setSavedVisualReferences(saved.visualReferences || []);
      const style = MEDIA_STYLES.find((entry) => entry.id === saved.mediaStyle);
      if (style) {
        setSelectedMediaStyle(style.id);
        setMediaStyleTouched(true);
      }
      if (saved.frameBudget != null) setFrameBudget(clampFrameBudget(saved.frameBudget));
      setExpandStory(Boolean(saved.expandPrompt));
      if (saved.creativityLevel === 'strict' || saved.creativityLevel === 'balanced' || saved.creativityLevel === 'creative') {
        setSelectedCreativity(saved.creativityLevel);
      }
    }).catch(() => {
      if (cancelled) return;
      setConceptLoadFailed(true);
      setSubmitError('Could not load the saved source. Reopen this project before continuing so saved work is not overwritten.');
    }).finally(() => {
      if (!cancelled) setIsLoadingConcept(false);
    });
    return () => { cancelled = true; };
  }, [conceptProjectId]);

  useEffect(() => {
    uploadedFilesRef.current = uploadedFiles;
  }, [uploadedFiles]);

  useEffect(() => () => {
    for (const upload of uploadedFilesRef.current) {
      if (upload.previewUrl) {
        URL.revokeObjectURL(upload.previewUrl);
      }
    }
  }, []);

  // Refresh the pre-fill when the user enters the wizard for a different
  // project (or after currentProject hydrates post-create). Only do this when
  // the user hasn't already typed something \u2014 we don't want to wipe their
  // edits if a parallel snapshot fetch lands while they're typing.
  useEffect(() => {
    if (!currentProject?.description) {
      return;
    }
    setIdeaText((current) => (current.trim() ? current : currentProject.description ?? ''));
  }, [currentProject?.id, currentProject?.description]);

  useEffect(() => {
    const live = useMorpheusStore.getState();
    setSelectedCreativity(
      live.currentProject?.creativityLevel ?? live.creativityLevel,
    );
  }, [currentProject?.id]);

  const chooseCreativity = (level: CreativityLevel) => {
    setSelectedCreativity(level);
    setCreativityLevel(level);
    if (level === 'strict') {
      setExpandStory(false);
    }
  };
  
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  }, []);

  const appendUploadFiles = useCallback((files: File[]) => {
    const validFiles = files.filter(file => {
      const extension = '.' + file.name.split('.').pop()?.toLowerCase();
      return ALLOWED_FILE_TYPES.includes(file.type) || ALLOWED_EXTENSIONS.includes(extension);
    });

    setUploadedFiles(prev => {
      let visualSlots = MAX_VISUAL_REFERENCES - prev.filter((file) => isImageLike(file.type, file.name)).length;
      let skippedVisuals = 0;
      const additions: UploadedFile[] = [];
      for (const file of validFiles) {
        const isImage = isImageLike(file.type, file.name);
        if (isImage && visualSlots <= 0) {
          skippedVisuals += 1;
          continue;
        }
        if (isImage) {
          visualSlots -= 1;
        }
        additions.push({
          id: uploadId(file),
          name: file.name,
          type: file.type,
          size: file.size,
          file,
          previewUrl: isImage ? URL.createObjectURL(file) : undefined,
          referenceLabel: '',
          referenceType: '',
        });
      }
      if (skippedVisuals > 0) {
        window.setTimeout(() => {
          toast.warning(`Visual references are capped at ${MAX_VISUAL_REFERENCES} images.`);
        }, 0);
      }
      return [...prev, ...additions];
    });
  }, []);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);

    const files = Array.from(e.dataTransfer.files);
    appendUploadFiles(files);
  }, [appendUploadFiles]);

  const handleFileInput = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    appendUploadFiles(files);
    e.target.value = '';
  }, [appendUploadFiles]);

  const removeFile = (index: number) => {
    setUploadedFiles(prev => {
      const target = prev[index];
      if (target?.previewUrl) {
        URL.revokeObjectURL(target.previewUrl);
      }
      return prev.filter((_, i) => i !== index);
    });
  };

  const updateVisualReference = (
    index: number,
    patch: Partial<Pick<UploadedFile, 'referenceLabel' | 'referenceType'>>,
  ) => {
    setUploadedFiles(prev => prev.map((upload, uploadIndex) =>
      uploadIndex === index ? { ...upload, ...patch } : upload,
    ));
  };

  // A project has one scope. Story Atom runs a different pipeline per scope —
  // a comic authors pages, a trailer authors a cut, a film authors beats and
  // frames — so "film and comic at once" was never one project; it was two
  // pipelines sharing a graph, and the deliverable, the tab strip and the
  // spend plan all had to guess which one the user meant.
  //
  // The wire keeps `projectScopes` as a list because projects created while
  // the multi-select existed still carry several, and every backend reader
  // (active_project_scopes, media_plan, spend) is written against a list.
  // Selection just stops producing more than one.
  const selectProjectScope = (scopeId: ProjectScope) => {
    setProjectScopes([scopeId]);
    // The scope is the project's medium, so it owns the starting style — a
    // comic that kept the live-action default rendered every page as
    // photography. An explicit pick is never overwritten.
    if (!mediaStyleTouched) {
      setSelectedMediaStyle(defaultMediaStyleForScope(scopeId));
    }
  };

  const handleNext = async () => {
    setSubmitError(null);
    if (step < 3) {
      setStep(step + 1);
    } else {
      const concept = {
        title: currentProject?.name || '',
        logline: '',
        synopsis: ideaText,
        tone: '',
        genre: '',
      };
      setCreativeConcept(concept);

      if (!currentProject) {
        setCurrentView('project');
        return;
      }

      if (!bridgeService.isAvailable()) {
        setSubmitError('Morpheus is not responding right now. Try again in a moment.');
        return;
      }

      setIsSubmitting(true);
      try {
        const uploadedTextBlocks: string[] = [];
        const uploadedSourceDocuments: SourceDocument[] = [];
        const visualReferences: VisualReferenceSeed[] = [...savedVisualReferences];
        for (const upload of uploadedFiles) {
          if (upload.file) {
            const uploaded = await API.concept.uploadFile(currentProject.id, upload.file);
            if (isImageLike(upload.type, upload.name)) {
              visualReferences.push({
                path: uploaded.path || upload.name,
                filename: upload.name,
                label: upload.referenceLabel.trim(),
                name: upload.referenceLabel.trim(),
                type: upload.referenceType || undefined,
                source: 'onboarding',
                imageUrl: uploaded.imageUrl || undefined,
              });
            } else if (uploaded.text?.trim()) {
              const text = uploaded.text.trim();
              uploadedTextBlocks.push(`# ${upload.name}\n${text}`);
              uploadedSourceDocuments.push({
                name: upload.name,
                path: uploaded.path || upload.name,
                size: upload.file.size,
                text,
                truncated: false,
              });
            }
          }
        }
        const sourceTextForSubmit = [
          ideaText.trim(),
          ...uploadedTextBlocks,
        ].filter(Boolean).join('\n\n');
        setCreativeConcept({
          ...concept,
          synopsis: sourceTextForSubmit || concept.synopsis,
          sourceText: sourceTextForSubmit,
          sourceDocuments: uploadedSourceDocuments,
          visualReferences,
        });

        const savedConcept = await API.concept.set(currentProject.id, {
          sourceText: ideaText.trim(),
          mediaStyle: selectedMediaStyle,
          // Legacy single-scope mirror = primary (first selected) scope.
          projectScope: projectScopes[0],
          projectScopes,
          // Still-frame target for SA wave budget + ensemble readers.
          frameBudget,
          expandPrompt: selectedCreativity !== 'strict' && expandStory,
          creativityLevel: selectedCreativity,
          visualReferences,
        });
        setCreativeConcept(savedConcept);
        // The scope is now the project's, so the shell must stop rendering the
        // one it was opened with. currentProject came from a summary fetched
        // before this choice existed (and a row-served summary carries whatever
        // creation defaulted to), so without this the workspace opened a comic
        // with the film tab strip, the video timeline and film gate copy until
        // some later snapshot corrected it.
        updateProjectScopes(currentProject.id, projectScopes);

        const job = await API.skeleton.generate(currentProject.id);
        // Seed the row the backend just created — queued at 0 until the worker
        // claims it and reports real progress. Never invent a running % here:
        // the first /workers poll owns status and progress from now on.
        setWorkers([
          {
            id: job.jobId,
            name: PIPELINE_WORKER_NAMES.creativeOutline,
            status: 'queued',
            progress: 0,
            message: job.message || 'Working out the story and the scenes…',
          },
        ]);
        // Status only — the ProgressButton renders its "waiting" treatment for
        // a queued job with no measured progress.
        updateProjectStatus(currentProject.id, 'generating_assets');
        setCurrentView('project');
      } catch (error) {
        console.error('Failed to submit onboarding:', error);
        const message =
          error instanceof Error ? error.message : 'Could not start this project. Try again.';
        setSubmitError(message);
        // Toast in addition to the inline banner because the wizard's
        // banner sits below the fold on small screens and the user is
        // commonly already scrolled to the submit button. The toast is
        // the only surface that's visible from any scroll position.
        toast.error('Could not start the project', { description: message });
      } finally {
        setIsSubmitting(false);
      }
    }
  };

  const handleBack = async () => {
    if (step > 1) {
      setStep(step - 1);
    } else {
      try {
        if (bridgeService.isAvailable()) {
          await bridgeService.returnToProjects();
        }
        selectProject(null);
        setCurrentView('home');
        clearStudioProjectLinkFromLocation();
      } catch (error) {
        console.error('Failed to return to projects:', error);
        setSubmitError(error instanceof Error ? error.message : 'Could not go back. Try again.');
      }
    }
  };

  const canProceed = () => {
    switch (step) {
      case 1:
        return ideaText.trim().length > 0 || uploadedFiles.length > 0;
      case 2:
        return Boolean(selectedMediaStyle);
      case 3:
        return projectScopes.length > 0;
      default:
        return false;
    }
  };

  const getFileIcon = (type: string, name: string) => {
    if (isImageLike(type, name)) {
      return <Image size={16} />;
    }
    return <FileText size={16} />;
  };

  const formatFileSize = (bytes: number) => {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  };
  const visualUploads = uploadedFiles
    .map((file, index) => ({ file, index }))
    .filter(({ file }) => isImageLike(file.type, file.name));
  const documentUploads = uploadedFiles
    .map((file, index) => ({ file, index }))
    .filter(({ file }) => !isImageLike(file.type, file.name));

  return (
    <div
      className="onboarding-wizard"
      data-testid="onboarding-wizard"
    >
      <div className="wizard-header">
        <span className="wizard-overline">New project</span>
        <h1 className="wizard-title">
          {currentProject?.name || 'Untitled project'}
        </h1>
        {/* The numbered dots are the only progress indicator now. The
            "Step 1 of 2" line under each heading said the same thing a
            second time, so it carries the label for screen readers. */}
        <div className="wizard-progress" role="group" aria-label={`Step ${step} of 3`}>
          {[1, 2, 3].map((stepNumber) => (
            <div
              key={stepNumber}
              className={`wizard-progress-step ${stepNumber <= step ? 'active' : ''}`}
            >
              <span>{stepNumber}</span>
              <div />
            </div>
          ))}
        </div>
      </div>

      <div className="wizard-content">
        <div className="wizard-surface glass-panel">
        {step === 1 && (
          <div className="wizard-step">
            <h2 className="step-title">
              What are you making?
            </h2>

            <div className="wizard-stack">
              <div
                className={`story-intake ${isDragging ? 'is-dragging' : ''}`}
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                onDrop={handleDrop}
              >
                <textarea
                  ref={textareaRef}
                  data-testid="onboarding-idea"
                  value={ideaText}
                  onChange={(e) => setIdeaText(e.target.value)}
                  disabled={isLoadingConcept || conceptLoadFailed}
                  placeholder="Describe it, paste your script, or drop images in here."
                  className="story-intake-input"
                  style={{ minHeight: isMobile ? '150px' : '200px' }}
                />
                
                <div className="story-upload-row">
                  <button
                    type="button"
                    className="story-upload-btn"
                    data-testid="onboarding-upload-trigger"
                    onClick={() => document.getElementById('file-input')?.click()}
                  >
                    <Upload size={14} />
                    Add references
                  </button>
                  <input
                    id="file-input"
                    data-testid="onboarding-file-input"
                    type="file"
                    multiple
                    accept=".pdf,.docx,.md,.txt,.png,.jpg,.jpeg,.webp"
                    style={{ display: 'none' }}
                    onChange={handleFileInput}
                  />
                  <span className="story-upload-caption">
                    PDF, DOCX, TXT, MD or images
                  </span>
                </div>
              </div>

              {visualUploads.length > 0 && (
                <div className="visual-reference-pack">
                  <div className="visual-reference-pack-head">
                    <p className="wizard-field-label">
                      Visual references ({visualUploads.length}/{MAX_VISUAL_REFERENCES})
                    </p>
                  </div>
                  <div className="visual-reference-grid">
                    {visualUploads.map(({ file, index }) => (
                      <article key={file.id} className="visual-reference-card">
                        <div className="visual-reference-preview">
                          {file.previewUrl ? (
                            <img src={file.previewUrl} alt={file.referenceLabel || file.name} />
                          ) : (
                            <Image size={18} />
                          )}
                          <button
                            type="button"
                            onClick={() => removeFile(index)}
                            className="visual-reference-remove"
                            aria-label={`Remove ${file.name}`}
                          >
                            <X size={14} />
                          </button>
                        </div>
                        <input
                          value={file.referenceLabel}
                          onChange={(event) => updateVisualReference(index, { referenceLabel: event.target.value })}
                          placeholder="Name this"
                          className="visual-reference-namebox"
                          aria-label={`Name for ${file.name}`}
                        />
                        <div className="visual-reference-types" aria-label={`Type for ${file.name}`}>
                          {VISUAL_REFERENCE_TYPES.map((typeOption) => {
                            const selected = file.referenceType === typeOption.value;
                            return (
                              <button
                                key={typeOption.value}
                                type="button"
                                className={selected ? 'selected' : ''}
                                onClick={() => updateVisualReference(index, {
                                  referenceType: selected ? '' : typeOption.value,
                                })}
                              >
                                {typeOption.label}
                              </button>
                            );
                          })}
                        </div>
                      </article>
                    ))}
                  </div>
                </div>
              )}

              {documentUploads.length > 0 && (
                <div className="upload-list">
                  <p className="wizard-field-label">
                    Source documents ({documentUploads.length})
                  </p>
                  <div className="upload-list-body">
                    {documentUploads.map(({ file, index }) => (
                      <div key={file.id} className="upload-item">
                        <span className="upload-item-icon">
                          {getFileIcon(file.type, file.name)}
                        </span>
                        <span className="upload-item-name">
                          {file.name}
                        </span>
                        <span className="upload-item-size">
                          {formatFileSize(file.size)}
                        </span>
                        <button
                          type="button"
                          onClick={() => removeFile(index)}
                          className="upload-item-remove"
                        >
                          <X size={14} />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

            </div>
          </div>
        )}


        {step === 2 && (
          <div className="wizard-step" data-testid="onboarding-media-style-step">
            <h2 className="step-title">
              How should it look?
            </h2>
            <div
              className="media-style-grid media-style-step-grid"
              role="radiogroup"
              aria-label="Look and feel"
            >
              {MEDIA_STYLES.map((style) => {
                const selected = selectedMediaStyle === style.id;
                return (
                  <button
                    key={style.id}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    data-testid={`media-style-${style.id}`}
                    onClick={() => {
                      setSelectedMediaStyle(style.id);
                      setMediaStyleTouched(true);
                    }}
                    className={`media-style-option ${selected ? 'selected' : ''}`}
                  >
                    <div
                      className="media-style-preview"
                      style={{ background: MEDIA_STYLE_PREVIEWS[style.id].gradient }}
                    >
                      {style.thumbnailUrl ? (
                        <img
                          src={style.thumbnailUrl}
                          alt=""
                          className="media-style-preview-image"
                          onError={(e) => {
                            (e.currentTarget as HTMLImageElement).style.display = 'none';
                          }}
                        />
                      ) : null}
                      <img
                        className="media-style-provider-logo"
                        src={style.videoProvider === 'Replicate' ? '/model-logos/replicate.svg' : '/model-logos/grok.svg'}
                        alt={`${style.videoProvider} video model`}
                      />
                    </div>
                    <span className="media-style-name">{style.name}</span>
                    {selected ? (
                      <span className="media-style-selected-mark" aria-hidden="true">
                        <Check size={13} />
                      </span>
                    ) : null}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {submitError && (
          <div
            className="wizard-error"
            data-testid="onboarding-submit-error"
          >
            {submitError}
          </div>
        )}

        {step === 3 && (
          <div className="wizard-step">
            <h2 className="step-title" id="onboarding-scope-label">
              Format and size
            </h2>

            <div className="scope-section" data-testid="onboarding-scope-selector">
              <div className="scope-grid" role="radiogroup" aria-labelledby="onboarding-scope-label">
                {PROJECT_SCOPE_OPTIONS.map((scope) => {
                  const Icon = scope.icon;
                  const comingSoon = Boolean(scope.comingSoon);
                  const selected = !comingSoon && projectScopes[0] === scope.id;
                  return (
                    <button
                      key={scope.id}
                      type="button"
                      className={`scope-card ${selected ? 'selected' : ''} ${comingSoon ? 'coming-soon' : ''}`.replace(/\s+/g, ' ').trim()}
                      role="radio"
                      aria-checked={selected}
                      // Disabled rather than hidden: the scope exists and gets
                      // asked for, so saying "not yet" is more honest than a
                      // gap that reads as "cannot".
                      aria-disabled={comingSoon}
                      disabled={comingSoon}
                      title={comingSoon ? `${scope.name} is coming soon` : undefined}
                      data-testid={`onboarding-scope-${scope.id}`}
                      onClick={() => {
                        if (comingSoon) return;
                        selectProjectScope(scope.id);
                      }}
                    >
                      {comingSoon && <span className="scope-coming-soon">Coming soon</span>}
                      <span className="scope-card-icon"><Icon size={17} /></span>
                      <span className="scope-card-copy">
                        <strong>{scope.name}</strong>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>


            <div className="frame-budget-section" data-testid="onboarding-frame-budget">
              <span className="wizard-field-label" id="onboarding-frame-budget-label">
                How many frames?
              </span>
              <p className="wizard-field-hint">
                Set the still-picture budget for this cut, from 1 to 200 frames.
              </p>
              <div className="frame-budget-control">
                <input
                  className="frame-budget-slider"
                  type="range"
                  min={MIN_FRAME_BUDGET}
                  max={MAX_FRAME_BUDGET}
                  step={1}
                  value={frameBudget}
                  aria-labelledby="onboarding-frame-budget-label"
                  data-testid="onboarding-frame-budget-slider"
                  onChange={(event) => setFrameBudget(clampFrameBudget(event.target.value))}
                />
                <label className="frame-budget-number-wrap">
                  <input
                    className="frame-budget-number"
                    type="number"
                    min={MIN_FRAME_BUDGET}
                    max={MAX_FRAME_BUDGET}
                    step={1}
                    value={frameBudget}
                    aria-label="Frame budget"
                    data-testid="onboarding-frame-budget-input"
                    onChange={(event) => setFrameBudget(clampFrameBudget(event.target.value))}
                  />
                  <span>frames</span>
                </label>
              </div>
            </div>

            <div className="expand-story-section">
              <label
                className={`expand-story-toggle ${selectedCreativity === 'strict' ? 'is-disabled' : ''}`}
                data-testid="onboarding-expand-story"
              >
                <input
                  type="checkbox"
                  checked={expandStory && selectedCreativity !== 'strict'}
                  disabled={selectedCreativity === 'strict'}
                  onChange={(event) => setExpandStory(event.target.checked)}
                />
                <span>
                  <strong>Expand story</strong>
                  <span className="wizard-field-hint">
                    {selectedCreativity === 'strict'
                      ? 'Stick to it keeps the source as written, so expansion stays off.'
                      : 'Turn a thin idea into fuller story prose before outlining. Story Atom runs expand_prompt; it does not rewrite your original text.'}
                  </span>
                </span>
              </label>
            </div>

            <div className="creativity-section">
              <span className="wizard-field-label" id="onboarding-creativity-label">
                How closely should we follow it?
              </span>
              {/* Same shape as the scope cards above: a real button, an
                  icon, a name and one line. They sit on the same screen,
                  so they should read as the same kind of choice. */}
              <div
                className="creativity-grid"
                role="radiogroup"
                aria-labelledby="onboarding-creativity-label"
              >
                {creativityLevels.map((level) => {
                  const Icon = level.icon;
                  const isSelected = selectedCreativity === level.level;

                  return (
                    <button
                      key={level.level}
                      type="button"
                      className={`creativity-card ${isSelected ? 'selected' : ''}`.trim()}
                      role="radio"
                      aria-checked={isSelected}
                      data-testid={`onboarding-creativity-${level.level}`}
                      onClick={() => chooseCreativity(level.level)}
                    >
                      <span className="creativity-card-icon">
                        <Icon size={17} />
                      </span>
                      <span className="creativity-card-copy">
                        <strong className="creativity-card-title">{level.name}</strong>
                        <span className="creativity-card-description">{level.description}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {/* No cost note here. Credits are charged against what the run actually
            bills, so quoting a figure before anything has run states a number
            the product cannot stand behind. The wallet balance is in the header
            and the real charge is reported per operation. */}
        <div className="wizard-actions">
          <button
            type="button"
            className="btn-secondary"
            data-testid="onboarding-back"
            onClick={() => void handleBack()}
            disabled={isSubmitting}
          >
            {step === 1 ? 'Back to projects' : 'Back'}
          </button>
          <button
            type="button"
            className="btn-accent"
            data-testid={step === 3 ? 'onboarding-submit' : 'onboarding-next'}
            onClick={handleNext}
            disabled={!canProceed() || isSubmitting || isLoadingConcept || conceptLoadFailed}
            aria-busy={isSubmitting}
          >
            {step === 3 ? (
              isSubmitting ? (
                <>
                  <Loader2 size={14} className="btn-spinner" />
                  <span>Setting things up…</span>
                </>
              ) : (
                'Start building'
              )
            ) : (
              'Next'
            )}
          </button>
        </div>
        </div>
      </div>
    </div>
  );
}
