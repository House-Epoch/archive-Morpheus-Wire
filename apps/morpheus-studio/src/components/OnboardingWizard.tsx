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
import type { CreativityLevel, MediaStyle, SourceDocument } from '../types';
import { MEDIA_STYLES } from '../types';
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
    description: 'Follow the plan exactly. Maximum fidelity to your creative vision.',
    icon: Lock,
    freedoms: [
      'Exact shot composition matching the frame plan',
      'Precise color grading per scene',
      'Character continuity enforced',
    ],
    constraints: [
      'No creative deviations from plan',
      'Limited improvisation on set',
      'Strict adherence to script',
    ],
  },
  {
    level: 'balanced',
    name: 'Balanced',
    description: 'Follow the story with room for organic moments.',
    icon: Scale,
    freedoms: [
      'Minor framing adjustments allowed',
      'Natural lighting variations',
      'Subtle character expression freedom',
    ],
    constraints: [
      'Core story beats preserved',
      'Location integrity maintained',
      'Dialogue timing respected',
    ],
  },
  {
    level: 'creative',
    name: 'Creative',
    description: 'Keep the story, but allow creative reframes and interpretations.',
    icon: Zap,
    freedoms: [
      'Alternative shot angles explored',
      'Creative color interpretations',
      'Emphasis on mood over precision',
    ],
    constraints: [
      'Narrative arc preserved',
      'Character motivations intact',
      'Scene transitions maintained',
    ],
  },
  {
    level: 'unbounded',
    name: 'Unbounded',
    description: 'Explore new angles and pacing while staying true to the arc.',
    icon: Circle,
    freedoms: [
      'Full creative interpretation',
      'Experimental compositions',
      'Dynamic pacing adjustments',
      'Artistic license maximized',
    ],
    constraints: [
      'Core story arc honored',
      'Thematic consistency',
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
];

const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.md', '.txt', '.png', '.jpg', '.jpeg'];

interface UploadedFile {
  name: string;
  type: string;
  size: number;
  file?: File;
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

export function OnboardingWizard() {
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
  const [useAutoFrameBudget, setUseAutoFrameBudget] = useState(true);
  const [frameCount, setFrameCount] = useState('60');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const selectedStyle = MEDIA_STYLES.find((style) => style.id === selectedMediaStyle) ?? MEDIA_STYLES[0];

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

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    
    const files = Array.from(e.dataTransfer.files);
    const validFiles = files.filter(file => {
      const extension = '.' + file.name.split('.').pop()?.toLowerCase();
      return ALLOWED_FILE_TYPES.includes(file.type) || ALLOWED_EXTENSIONS.includes(extension);
    });

    const newFiles = validFiles.map(file => ({
      name: file.name,
      type: file.type,
      size: file.size,
      file,
    }));

    setUploadedFiles(prev => [...prev, ...newFiles]);
  }, []);

  const handleFileInput = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    const newFiles = files.map(file => ({
      name: file.name,
      type: file.type,
      size: file.size,
      file,
    }));
    setUploadedFiles(prev => [...prev, ...newFiles]);
  }, []);

  const removeFile = (index: number) => {
    setUploadedFiles(prev => prev.filter((_, i) => i !== index));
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
        for (const upload of uploadedFiles) {
          if (upload.file) {
            const uploaded = await API.concept.uploadFile(currentProject.id, upload.file);
            if (uploaded.text?.trim()) {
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
        });

        const savedConcept = await API.concept.set(currentProject.id, {
          sourceText: sourceTextForSubmit,
          mediaStyle: selectedMediaStyle,
          frameCount: useAutoFrameBudget
            ? 'auto'
            : Math.max(1, Math.floor(Number(frameCount) || 1)),
          creativityLevel,
        });
        setCreativeConcept(savedConcept);

        const job = await API.skeleton.generate(currentProject.id);
        setWorkers([
          {
            id: job.jobId,
            name: PIPELINE_WORKER_NAMES.creativeOutline,
            status: 'running',
            progress: 5,
            message: job.message || 'Building the creative outline, Bible, and scene packs...',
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
        toast.error('Could not start the build', { description: message });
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
    if (type.startsWith('image/') || name.match(/\.(png|jpg|jpeg)$/i)) {
      return <Image size={16} />;
    }
    return <FileText size={16} />;
  };

  const formatFileSize = (bytes: number) => {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  };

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
                    accept=".pdf,.docx,.md,.txt,.png,.jpg,.jpeg"
                    style={{ display: 'none' }}
                    onChange={handleFileInput}
                  />
                  <span className="story-upload-caption">
                    PDF, DOCX, MD, TXT, PNG, JPG
                  </span>
                </div>
              </div>

              {uploadedFiles.length > 0 && (
                <div className="upload-list">
                  <p className="wizard-field-label">
                    Reference pack ({uploadedFiles.length})
                  </p>
                  <div className="upload-list-body">
                    {uploadedFiles.map((file, index) => (
                      <div key={index} className="upload-item">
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
                  <label className="wizard-field-label">
                    Frame target
                  </label>
                  <div className="frame-target-control">
                    <button
                      type="button"
                      className={`frame-auto-toggle ${useAutoFrameBudget ? 'is-active' : ''}`}
                      data-testid="onboarding-frame-auto-toggle"
                      role="switch"
                      aria-checked={useAutoFrameBudget}
                      onClick={() => setUseAutoFrameBudget((value) => !value)}
                    >
                      <span className="frame-auto-toggle-track" aria-hidden="true">
                        <span className="frame-auto-toggle-thumb" />
                      </span>
                      <span className="frame-auto-toggle-copy">
                        <span>Auto</span>
                        <span>Recommended</span>
                      </span>
                    </button>
                    <label className="frame-count-stepper">
                      <span>Frames</span>
                      <input
                        type="number"
                        className="input-field frame-count-input"
                        data-testid="onboarding-frame-budget"
                        min={1}
                        max={999}
                        step={1}
                        inputMode="numeric"
                        value={frameCount}
                        disabled={useAutoFrameBudget}
                        onChange={(e) => setFrameCount(e.target.value.replace(/[^\d]/g, ''))}
                        onBlur={() => {
                          setFrameCount((value) => String(Math.max(1, Math.floor(Number(value) || 1))));
                        }}
                      />
                    </label>
                  </div>
                  <p className="wizard-note">
                    Auto lets the story decide coverage. Turn it off to set an exact frame target.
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
                'Build Visual Plan'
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
