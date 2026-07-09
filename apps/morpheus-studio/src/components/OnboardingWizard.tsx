import { useState, useCallback, useRef, useEffect } from 'react';
import { toast } from 'sonner';
import { useMorpheusStore } from '../store';
import { useWindowSize } from '../hooks/useWindowSize';
import API from '../services/api';
import { bridgeService } from '../services';
import {
  Lock,
  Scale,
  Circle,
  Zap,
  Check,
  Upload,
  FileText,
  Image,
  X,
  ChevronDown,
  Loader2
} from 'lucide-react';
import type {
  CreativityLevel,
  MediaStyle,
  ProjectType,
  SourceDocument,
  VisualReferenceSeed,
  VisualReferenceType,
} from '../types';
import { MEDIA_STYLES, PROJECT_TYPES } from '../types';
import { PIPELINE_WORKER_NAMES } from '../lib/pipelineDisplay';

const creativityLevels: {
  level: CreativityLevel;
  name: string;
  description: string;
  icon: React.ElementType;
  freedoms: string[];
  constraints: string[];
}[] = [
  {
    level: 'strict',
    name: 'Strict',
    description: 'My script, unchanged — only make it shootable.',
    icon: Lock,
    freedoms: [
      'Arrange and structure the source for production',
      'Minimal technical fixes for continuity and feasibility',
      'Exact dialogue and story progression preserved',
    ],
    constraints: [
      'No new beats, cast, or locations',
      'No paraphrase or interpretive rewrite',
      'Word-for-word dialogue only',
    ],
  },
  {
    level: 'balanced',
    name: 'Balanced',
    description: 'My story and dialogue, your craft and visuals.',
    icon: Scale,
    freedoms: [
      'Atmosphere, framing, lighting, and performance texture',
      'Body language and micro-reactions without new plot',
      'Cinematic craft around locked story events',
    ],
    constraints: [
      'Story events and outcomes stay source-true',
      'Exact source dialogue only — no new lines',
      'No invented cast or places to fill scenes',
    ],
  },
  {
    level: 'creative',
    name: 'Creative',
    description: 'My core story; you may thicken and support it.',
    icon: Zap,
    freedoms: [
      'Supporting cast and locations when the source needs them',
      'Extra connective beats (about +30% coverage)',
      'Short reaction dialogue that reinforces existing subtext',
      'Visual metaphor and alternative angles',
    ],
    constraints: [
      'Core plot arc, motivations, and ending preserved',
      'No plot-advancing invented dialogue',
      'Expansions must support the source, not replace it',
    ],
  },
  {
    level: 'unbounded',
    name: 'Unbounded',
    description: 'My seed; you write the film.',
    icon: Circle,
    freedoms: [
      'Invent characters, places, subplots, and pacing',
      'Full dialogue authorship from the premise',
      'Build a complete story from a thin seed',
    ],
    constraints: [
      'Core emotional arc and final outcome stay locked',
      'Named protagonist / antagonist roles honored when given',
    ],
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
};

export function OnboardingWizard({ viewerRole: _viewerRole }: { viewerRole?: string }) {
  const { width, isMobile } = useWindowSize();
  const { 
    currentProject, 
    setCurrentView, 
    selectProject,
    creativityLevel, 
    setCreativityLevel,
    setCreativeConcept,
    updateProjectStatus,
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
  const [selectedMediaStyle, setSelectedMediaStyle] = useState<MediaStyle>('live_clear');
  const [showMediaStylePicker, setShowMediaStylePicker] = useState(false);
  const [projectType, setProjectType] = useState<ProjectType>('film');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const selectedStyle = MEDIA_STYLES.find((style) => style.id === selectedMediaStyle) ?? MEDIA_STYLES[0];
  const uploadedFilesRef = useRef<UploadedFile[]>([]);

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
  
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (!showMediaStylePicker) {
      return;
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setShowMediaStylePicker(false);
      }
    }
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [showMediaStylePicker]);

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

  const handleNext = async () => {
    setSubmitError(null);
    if (step < 2) {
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
        setSubmitError('Morpheus web runtime is unavailable. Check the deployment logs and try again.');
        return;
      }

      setIsSubmitting(true);
      try {
        const uploadedTextBlocks: string[] = [];
        const uploadedSourceDocuments: SourceDocument[] = [];
        const visualReferences: VisualReferenceSeed[] = [];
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
          sourceText: sourceTextForSubmit,
          mediaStyle: selectedMediaStyle,
          // Frame target removed from onboarding — story-driven coverage.
          frameCount: 'auto',
          projectType,
          creativityLevel,
          visualReferences,
        });
        setCreativeConcept(savedConcept);

        const job = await API.skeleton.generate(currentProject.id);
        setWorkers([
          {
            id: job.jobId,
            name: PIPELINE_WORKER_NAMES.creativeOutline,
            status: 'running',
            progress: 5,
            message: job.message || 'Preparing the creative outline, Bible, and scene packs...',
          },
        ]);
        updateProjectStatus(currentProject.id, 'generating_assets');
        setCurrentView('project');
      } catch (error) {
        console.error('Failed to submit onboarding:', error);
        const message =
          error instanceof Error ? error.message : 'Failed to submit onboarding.';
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
      } catch (error) {
        console.error('Failed to return to projects:', error);
        setSubmitError(error instanceof Error ? error.message : 'Failed to return to projects.');
      }
    }
  };

  const canProceed = () => {
    switch (step) {
      case 1:
        return ideaText.trim().length > 0 || uploadedFiles.length > 0;
      case 2:
        return true;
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

  // Responsive grid for creativity cards
  const creativityGridCols = isMobile ? 1 : width < 900 ? 2 : 2;

  return (
    <div
      className="onboarding-wizard"
      data-testid="onboarding-wizard"
    >
      <div className="wizard-header">
        <span className="wizard-overline">Dream intake</span>
        <h1 className="wizard-title">
          {currentProject?.name || 'New Project'}
        </h1>
        <p className="wizard-subtitle">
          Prompt to film starts here: share the idea, script, or reference images.
        </p>
        <div className="wizard-progress">
          {[1, 2].map((stepNumber) => (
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
            <div className="step-label">Step 1 of 2</div>
            <h2 className="step-title">
              Share the dream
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
                  placeholder="Write the idea, paste a scene, describe the film, or drop reference images..."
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
                    PDF, DOCX, MD, TXT, PNG, JPG, WEBP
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
                          placeholder="namebox"
                          className="visual-reference-namebox"
                          aria-label={`Namebox for ${file.name}`}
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

              <div
                className="wizard-settings-grid"
                style={{ gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr' }}
              >
                <div className="wizard-field media-style-field">
                  <label className="wizard-field-label">
                    Visual language
                  </label>
                  <button
                    type="button"
                    className={`media-style-trigger ${showMediaStylePicker ? 'open' : ''}`}
                    data-testid="onboarding-media-style-toggle"
                    onClick={() => setShowMediaStylePicker(true)}
                    aria-haspopup="dialog"
                    aria-expanded={showMediaStylePicker}
                    aria-controls="media-style-picker"
                  >
                    <span
                      className="media-style-trigger-preview"
                      style={{ background: MEDIA_STYLE_PREVIEWS[selectedStyle.id].gradient }}
                      aria-hidden="true"
                    >
                      {selectedStyle.thumbnailUrl ? (
                        <img
                          src={selectedStyle.thumbnailUrl}
                          alt=""
                          onError={(e) => {
                            (e.currentTarget as HTMLImageElement).style.display = 'none';
                          }}
                        />
                      ) : null}
                    </span>
                    <span className="media-style-trigger-copy">
                      <span className="media-style-trigger-kicker">Selected style</span>
                      <span className="media-style-trigger-name">{selectedStyle.name}</span>
                      <span className="media-style-trigger-description">{selectedStyle.description}</span>
                    </span>
                    <span className="media-style-trigger-action">
                      Change
                      <ChevronDown size={16} />
                    </span>
                  </button>
                  
                  {showMediaStylePicker && (
                    <div
                      className="media-style-modal-overlay"
                      role="presentation"
                      onMouseDown={() => setShowMediaStylePicker(false)}
                    >
                      <div
                        id="media-style-picker"
                        className="media-style-modal"
                        role="dialog"
                        aria-modal="true"
                        aria-labelledby="media-style-picker-title"
                        onMouseDown={(event) => event.stopPropagation()}
                      >
                        <div className="media-style-modal-header">
                          <div>
                            <span className="wizard-field-label">Visual language</span>
                            <h3 id="media-style-picker-title">Choose a media style</h3>
                          </div>
                          <button
                            type="button"
                            className="media-style-modal-close"
                            onClick={() => setShowMediaStylePicker(false)}
                            aria-label="Close media style picker"
                          >
                            <X size={18} />
                          </button>
                        </div>
                        <div className="media-style-grid media-style-modal-grid">
                        {MEDIA_STYLES.map((style) => (
                          <button
                            key={style.id}
                            type="button"
                            data-testid={`media-style-${style.id}`}
                            onClick={() => {
                              setSelectedMediaStyle(style.id);
                              setShowMediaStylePicker(false);
                            }}
                            className={`media-style-option ${selectedMediaStyle === style.id ? 'selected' : ''}`}
                          >
                            <div
                              className="media-style-preview"
                              style={{ background: MEDIA_STYLE_PREVIEWS[style.id].gradient }}
                            >
                              {style.thumbnailUrl ? (
                                <img
                                  src={style.thumbnailUrl}
                                  alt={style.name}
                                  className="media-style-preview-image"
                                  onError={(e) => {
                                    (e.currentTarget as HTMLImageElement).style.display = 'none';
                                  }}
                                />
                              ) : null}
                            </div>
                            <span className="media-style-name">{style.name}</span>
                            <span className="media-style-description">{style.description}</span>
                            {selectedMediaStyle === style.id ? (
                              <span className="media-style-selected-mark" aria-hidden="true">
                                <Check size={13} />
                              </span>
                            ) : null}
                          </button>
                        ))}
                        </div>
                      </div>
                    </div>
                  )}
                </div>

                <div className="wizard-field">
                  <label className="wizard-field-label" htmlFor="onboarding-project-type">
                    Project type
                  </label>
                  <div className="project-type-control">
                    <div className="project-type-select-wrap">
                      <select
                        id="onboarding-project-type"
                        className="input-field project-type-select"
                        data-testid="onboarding-project-type"
                        value={projectType}
                        onChange={(e) => {
                          const next = e.target.value as ProjectType;
                          const option = PROJECT_TYPES.find((item) => item.id === next);
                          if (option?.enabled) {
                            setProjectType(next);
                          }
                        }}
                      >
                        {PROJECT_TYPES.map((option) => (
                          <option
                            key={option.id}
                            value={option.id}
                            disabled={!option.enabled}
                          >
                            {option.enabled
                              ? option.label
                              : `${option.label} — Features coming soon`}
                          </option>
                        ))}
                      </select>
                      <ChevronDown size={16} className="project-type-select-chevron" aria-hidden="true" />
                    </div>
                  </div>
                  <p className="wizard-note">
                    Film is available now. Music video, comic, and trailer formats are marked
                    Features coming soon.
                  </p>
                </div>
              </div>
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

        {step === 2 && (
          <div className="wizard-step">
            <div className="step-label">Step 2 of 2</div>
            <h2 className="step-title">
              How should Morpheus dream with you?
            </h2>
            <p className="wizard-step-copy">
              Choose how closely Morpheus Wire should follow your script and references while turning language into visuals.
            </p>
            
            <div
              className="creativity-grid"
              style={{ gridTemplateColumns: creativityGridCols === 1 ? '1fr' : '1fr 1fr' }}
            >
              {creativityLevels.map((level) => {
                const Icon = level.icon;
                const isSelected = creativityLevel === level.level;
                
                return (
                  <div
                    key={level.level}
                    className={`creativity-card ${isSelected ? 'selected' : ''}`}
                    onClick={() => setCreativityLevel(level.level)}
                  >
                    <div className="creativity-card-header">
                      <div className="creativity-card-icon">
                        <Icon size={16} />
                      </div>
                      <span className="creativity-card-title">{level.name}</span>
                    </div>
                    <p className="creativity-card-description">
                      {level.description}
                    </p>
                    <div className="creativity-card-list">
                      {level.freedoms.slice(0, isMobile ? 2 : 3).map((freedom, idx) => (
                        <div key={idx} className="creativity-card-item">
                          <Check size={12} style={{ color: 'var(--success)', flexShrink: 0 }} />
                          <span>{freedom}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        <div className="wizard-actions">
          <button
            type="button"
            className="btn-secondary"
            data-testid="onboarding-back"
            onClick={() => void handleBack()}
            disabled={isSubmitting}
          >
            {step === 1 ? 'Back to Projects' : 'Back'}
          </button>
          <button
            type="button"
            className="btn-accent"
            data-testid={step === 2 ? 'onboarding-submit' : 'onboarding-next'}
            onClick={handleNext}
            disabled={!canProceed() || isSubmitting}
            aria-busy={isSubmitting}
          >
            {step === 2 ? (
              isSubmitting ? (
                <>
                  <Loader2 size={14} className="btn-spinner" />
                  <span>Wiring the dream…</span>
                </>
              ) : (
                'Create Visual Plan'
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
