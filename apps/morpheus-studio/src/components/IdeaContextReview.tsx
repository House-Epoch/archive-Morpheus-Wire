import { useEffect, useMemo, useState, type DragEvent } from 'react';
import { toast } from 'sonner';
import { ChevronDown, FileText, MessageSquare, Plus, Upload } from 'lucide-react';
import API from '../services/api';
import { useMorpheusStore } from '../store';
import type { Entity, EntityType, VisualReferenceSeed } from '../types';

type EditableEntityType = Exclude<EntityType, 'cast_variant'>;

interface EntityForm {
  name: string;
  appearance: string;
  description: string;
}

interface DraftEntityForm extends EntityForm {
  type: EditableEntityType;
  imageFile: File | null;
  imagePreview: string;
}

interface StateDraft {
  name: string;
  description: string;
}

interface StateChip {
  tag: string;
  label: string;
  description: string;
}

const EMPTY_FORM: EntityForm = {
  name: '',
  appearance: '',
  description: '',
};

function recordValue(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function stringValue(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return String(value);
  if (Array.isArray(value)) return value.map((item) => String(item)).filter(Boolean).join(', ');
  return '';
}

function slugValue(value: string): string {
  const slug = value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
  return slug || `state_${Date.now()}`;
}

function entityMetadata(entity: Entity): Record<string, unknown> {
  return recordValue(entity.metadata);
}

// Join appearance fragments while skipping fragments whose text is already
// present in what came before. Cast identity carries composite fields
// (`head` = "eyes: …; hair: …; face: …; skin: …", `build` = "stature: …;
// upperbody: …; lowerbody: …") alongside the individual parts, so a naive
// join prints every attribute twice.
function joinDistinctFragments(fragments: unknown[]): string {
  const parts: string[] = [];
  for (const fragment of fragments) {
    const text = stringValue(fragment).trim();
    if (!text) continue;
    const seen = parts.join(' ').toLowerCase();
    if (seen.includes(text.toLowerCase())) continue;
    parts.push(text);
  }
  return parts.join(' ');
}

function entityAppearance(entity: Entity): string {
  const metadata = entityMetadata(entity);
  if (entity.type === 'cast') {
    const identity = recordValue(metadata.identity);
    return joinDistinctFragments([
      identity.head,
      identity.eyes,
      identity.hair,
      identity.face,
      identity.skin,
      identity.build,
      identity.stature,
      identity.upperbody,
      identity.lowerbody,
    ]);
  }
  if (entity.type === 'location') {
    return joinDistinctFragments([
      metadata.size,
      metadata.structures,
      metadata.appearance,
      metadata.views,
    ]);
  }
  return joinDistinctFragments([
    metadata.appearance,
    metadata.use,
    entity.description,
  ]);
}

function entityDescription(entity: Entity): string {
  return entity.storySummary || entity.description || '';
}

function formForEntity(entity: Entity): EntityForm {
  return {
    name: entity.name || '',
    appearance: entityAppearance(entity),
    description: entityDescription(entity),
  };
}

function entityTypeLabel(type: EditableEntityType): string {
  if (type === 'cast') return 'Character';
  if (type === 'location') return 'Location';
  return 'Prop';
}

function metadataForForm(type: EditableEntityType, form: EntityForm): Record<string, unknown> {
  if (type === 'cast') {
    return {
      appearance: form.appearance.trim(),
      identity: {
        head: form.appearance.trim(),
      },
      story_summary: form.description.trim(),
    };
  }
  if (type === 'location') {
    return {
      appearance: form.appearance.trim(),
      story_summary: form.description.trim(),
    };
  }
  return {
    appearance: form.appearance.trim(),
    use: form.description.trim(),
    story_summary: form.description.trim(),
  };
}

function stateChipsForEntity(entity: Entity, allEntities: Entity[]): StateChip[] {
  if (entity.type === 'cast') {
    return (entity.stateVariants || []).map((variant) => ({
      tag: variant.tag,
      label: variant.tag.replace(/_/g, ' '),
      description: variant.description || '',
    }));
  }
  if (entity.type === 'location') {
    return allEntities
      .filter((candidate) => candidate.type === 'location' && stringValue(entityMetadata(candidate).parent_location_id) === entity.id)
      .map((candidate) => ({
        tag: candidate.id,
        label: candidate.name,
        description: entityDescription(candidate),
      }));
  }
  const variants = recordValue(entityMetadata(entity).state_variants);
  return Object.entries(variants).map(([tag, raw]) => {
    const data = recordValue(raw);
    return {
      tag,
      label: stringValue(data.name || data.state_tag || tag).replace(/_/g, ' '),
      description: stringValue(data.description || data.appearance),
    };
  });
}

function applyImageFile(file: File | null, onApply: (file: File, preview: string) => void): void {
  if (!file || !file.type.startsWith('image/')) return;
  onApply(file, URL.createObjectURL(file));
}

function documentSizeLabel(size?: number): string {
  if (!size || size <= 0) return '';
  if (size < 1024) return `${size} B`;
  const kb = size / 1024;
  if (kb < 1024) return `${Math.max(1, Math.round(kb))} KB`;
  return `${(kb / 1024).toFixed(1)} MB`;
}

interface IdeaContextReviewProps {
  /** `source` = documents + idea text only (Outline tab). `full` includes entity grid. */
  variant?: 'source' | 'full';
}

export function IdeaContextReview({ variant = 'full' }: IdeaContextReviewProps) {
  const {
    currentProject,
    creativeConcept,
    entities,
    hydrateWorkspace,
    uploadEntityImage,
    injectFocusToChat,
  } = useMorpheusStore();
  const sourceOnly = variant === 'source';
  const [forms, setForms] = useState<Record<string, EntityForm>>({});
  const [drafts, setDrafts] = useState<DraftEntityForm[]>([]);
  const [isAddMenuOpen, setIsAddMenuOpen] = useState(false);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [stateDrafts, setStateDrafts] = useState<Record<string, StateDraft | null>>({});
  const [ideaDraft, setIdeaDraft] = useState('');
  const [visualReferences, setVisualReferences] = useState<VisualReferenceSeed[]>([]);

  const baseEntities = useMemo(
    () => entities.filter((entity) =>
      entity.type !== 'cast_variant' &&
      !stringValue(entityMetadata(entity).parent_location_id),
    ) as Array<Entity & { type: EditableEntityType }>,
    [entities],
  );

  useEffect(() => {
    setForms((current) => {
      let changed = false;
      const next: Record<string, EntityForm> = {};
      for (const entity of baseEntities) {
        next[entity.id] = current[entity.id] || formForEntity(entity);
        if (!current[entity.id]) changed = true;
      }
      if (Object.keys(current).length !== Object.keys(next).length) changed = true;
      return changed ? next : current;
    });
  }, [baseEntities]);

  const startingIdea = (creativeConcept?.synopsis || currentProject?.description || '').trim();
  const sourceDocuments = creativeConcept?.sourceDocuments || [];

  useEffect(() => {
    setIdeaDraft(startingIdea);
  }, [currentProject?.id, startingIdea]);

  useEffect(() => {
    setVisualReferences(creativeConcept?.visualReferences || []);
  }, [currentProject?.id, creativeConcept?.visualReferences]);

  const refreshWorkspace = async () => {
    if (!currentProject) return;
    const snapshot = await API.workspace.get(currentProject.id);
    hydrateWorkspace(snapshot);
  };

  const updateForm = (entityId: string, key: keyof EntityForm, value: string) => {
    setForms((current) => ({
      ...current,
      [entityId]: {
        ...(current[entityId] || EMPTY_FORM),
        [key]: value,
      },
    }));
  };

  const saveIdea = async () => {
    if (!currentProject) return;
    setSavingId('idea');
    try {
      const snapshot = await API.contextReview.saveIdea(currentProject.id, ideaDraft, visualReferences);
      hydrateWorkspace(snapshot);
    } catch (error) {
      console.error('Context Review idea save failed:', error);
      toast.error('Idea save failed');
    } finally {
      setSavingId(null);
    }
  };

  const addDraft = (type: EditableEntityType) => {
    setDrafts((current) => [
      ...current,
      {
        type,
        name: '',
        appearance: '',
        description: '',
        imageFile: null,
        imagePreview: '',
      },
    ]);
    setIsAddMenuOpen(false);
  };

  const updateDraft = (index: number, key: keyof EntityForm, value: string) => {
    setDrafts((current) => current.map((draft, draftIndex) =>
      draftIndex === index ? { ...draft, [key]: value } : draft,
    ));
  };

  const setDraftImage = (index: number, file: File, preview: string) => {
    setDrafts((current) => current.map((draft, draftIndex) =>
      draftIndex === index ? { ...draft, imageFile: file, imagePreview: preview } : draft,
    ));
  };

  const handleExistingDrop = (event: DragEvent<HTMLLabelElement>, entity: Entity, label: string) => {
    event.preventDefault();
    const file = event.dataTransfer.files[0];
    if (file) void uploadEntityReference(entity, file, label);
  };

  const handleDraftDrop = (event: DragEvent<HTMLLabelElement>, index: number) => {
    event.preventDefault();
    const file = event.dataTransfer.files[0];
    applyImageFile(file, (imageFile, preview) => setDraftImage(index, imageFile, preview));
  };

  const uploadEntityReference = async (entity: Entity, file: File, label: string) => {
    if (!currentProject) return;
    setSavingId(`upload:${entity.id}`);
    try {
      const result = await API.entities.uploadImage(currentProject.id, entity.id, file, label.trim() || entity.name);
      uploadEntityImage(entity.id, result.imageUrl);
      await refreshWorkspace();
    } catch (error) {
      console.error('Context Review image upload failed:', error);
      toast.error('Reference upload failed');
    } finally {
      setSavingId(null);
    }
  };

  const saveEntity = async (entity: Entity & { type: EditableEntityType }) => {
    if (!currentProject) return;
    const form = forms[entity.id] || formForEntity(entity);
    if (!form.name.trim()) {
      toast.error('Name is required');
      return;
    }
    setSavingId(`entity:${entity.id}`);
    try {
      await API.entities.update(currentProject.id, entity.id, {
        name: form.name.trim(),
        description: form.description.trim(),
        metadata: metadataForForm(entity.type, form),
      });
      await refreshWorkspace();
    } catch (error) {
      console.error('Context Review entity save failed:', error);
      toast.error('Entity save failed');
    } finally {
      setSavingId(null);
    }
  };

  const saveDraft = async (draft: DraftEntityForm, index: number) => {
    if (!currentProject) return;
    if (!draft.name.trim()) {
      toast.error('Name is required');
      return;
    }
    setSavingId(`draft:${index}`);
    try {
      const created = await API.entities.create(currentProject.id, {
        type: draft.type,
        name: draft.name.trim(),
        description: draft.description.trim(),
        metadata: metadataForForm(draft.type, draft),
      });
      if (draft.imageFile) {
        const result = await API.entities.uploadImage(currentProject.id, created.id, draft.imageFile, draft.name.trim());
        uploadEntityImage(created.id, result.imageUrl);
      }
      setDrafts((current) => current.filter((_, draftIndex) => draftIndex !== index));
      await refreshWorkspace();
    } catch (error) {
      console.error('Context Review draft save failed:', error);
      toast.error('Entity create failed');
    } finally {
      setSavingId(null);
    }
  };

  const saveState = async (entity: Entity & { type: EditableEntityType }) => {
    if (!currentProject) return;
    const draft = stateDrafts[entity.id];
    if (!draft?.name.trim()) {
      toast.error('State name is required');
      return;
    }
    const tag = slugValue(draft.name);
    setSavingId(`state:${entity.id}`);
    try {
      if (entity.type === 'cast') {
        const currentVariants = recordValue(entityMetadata(entity).state_variants);
        const snapshot = await API.graph.updateNode(currentProject.id, 'cast', entity.id, {
          state_variants: {
            ...currentVariants,
            [tag]: {
              state_tag: tag,
              description: draft.description.trim(),
              derived_from: 'base',
            },
          },
        });
        hydrateWorkspace(snapshot);
      } else if (entity.type === 'location') {
        await API.entities.create(currentProject.id, {
          type: 'location',
          name: draft.name.trim(),
          description: draft.description.trim(),
          metadata: {
            parent_location_id: entity.id,
            story_summary: draft.description.trim(),
            appearance: draft.description.trim(),
          },
        });
        await refreshWorkspace();
      } else {
        const currentVariants = recordValue(entityMetadata(entity).state_variants);
        const snapshot = await API.graph.updateNode(currentProject.id, 'prop', entity.id, {
          state_variants: {
            ...currentVariants,
            [tag]: {
              state_tag: tag,
              name: draft.name.trim(),
              description: draft.description.trim(),
              appearance: draft.description.trim(),
              operation: '',
            },
          },
        });
        hydrateWorkspace(snapshot);
      }
      setStateDrafts((current) => ({ ...current, [entity.id]: null }));
    } catch (error) {
      console.error('Context Review state save failed:', error);
      toast.error('State save failed');
    } finally {
      setSavingId(null);
    }
  };

  const focusEntity = (entity: Entity) => {
    injectFocusToChat({
      type: entity.type,
      id: entity.id,
      name: entity.name,
      context: `Idea item: ${entityDescription(entity)}`,
      editSectionType: 'entity',
      editEntityId: entity.id,
    });
  };

  return (
    <div className={`idea-context-review${sourceOnly ? ' is-source-only' : ''}`}>
      <details className="idea-context-summary" open={!sourceOnly} aria-label="Source materials">
        <summary className="idea-context-head">
          <span className="idea-context-kicker">Source</span>
          <h2>Source materials</h2>
          <p className="idea-context-hint">
            {sourceOnly
              ? 'Prompt and documents Morpheus can revise with you in chat.'
              : 'Your prompt and uploaded documents steer how Morpheus reads this project.'}
          </p>
        </summary>

        <div className="idea-context-input">
          <textarea
            value={ideaDraft}
            onChange={(event) => setIdeaDraft(event.target.value)}
            placeholder="Describe the starting idea, tone, or direction for this project"
            rows={sourceOnly ? 3 : 4}
          />
          <button type="button" onClick={() => void saveIdea()} disabled={savingId === 'idea'}>
            Save idea
          </button>
        </div>

        <div className="idea-source-columns">
          <div className="idea-source-card">
            <div className="idea-source-card-head">
              <span>Documents</span>
              <span>{sourceDocuments.length} file{sourceDocuments.length === 1 ? '' : 's'}</span>
            </div>
            {sourceDocuments.length > 0 ? (
              <ul className="idea-file-list">
                {sourceDocuments.map((document) => (
                  <li key={document.path || document.name} className="idea-file-row">
                    <FileText size={16} className="idea-file-icon" />
                    <span className="idea-file-name" title={document.name}>{document.name}</span>
                    {documentSizeLabel(document.size) ? (
                      <span className="idea-file-size">{documentSizeLabel(document.size)}</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="idea-source-empty">No documents uploaded.</p>
            )}
          </div>

          {!sourceOnly ? (
            <div className="idea-source-card">
              <div className="idea-source-card-head">
                <span>Source images</span>
                <span>Coming soon</span>
              </div>
              <p className="idea-source-empty">
                Reference image uploads for source context are coming soon.
              </p>
            </div>
          ) : null}
        </div>
      </details>

      {sourceOnly ? null : (
      <>
      <div className="idea-context-toolbar">
        <span>{baseEntities.length} story item{baseEntities.length === 1 ? '' : 's'}</span>
        <div className="idea-add-menu">
          <button type="button" className="idea-add-button" onClick={() => setIsAddMenuOpen((open) => !open)}>
            <Plus size={14} />
            Add
            <ChevronDown size={14} />
          </button>
          {isAddMenuOpen ? (
            <div className="idea-add-menu-popover">
              <button type="button" onClick={() => addDraft('cast')}>Character</button>
              <button type="button" onClick={() => addDraft('location')}>Location</button>
              <button type="button" onClick={() => addDraft('prop')}>Prop</button>
            </div>
          ) : null}
        </div>
      </div>

      <div className="idea-entity-grid">
        {baseEntities.map((entity) => {
          const form = forms[entity.id] || formForEntity(entity);
          const states = stateChipsForEntity(entity, entities);
          const stateDraft = stateDrafts[entity.id];
          const imageUrl = entity.thumbnailUrl || entity.imageUrl || '';
          return (
            <article key={entity.id} className="idea-entity-card">
              <label
                className={`idea-image-drop ${imageUrl ? 'has-image' : ''}`}
                onDragOver={(event) => event.preventDefault()}
                onDrop={(event) => handleExistingDrop(event, entity, form.name)}
              >
                {imageUrl ? <img src={imageUrl} alt={form.name || entity.name} /> : <Upload size={20} />}
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/*"
                  onChange={(event) => {
                    const file = event.currentTarget.files?.[0];
                    if (file) void uploadEntityReference(entity, file, form.name);
                    event.currentTarget.value = '';
                  }}
                />
              </label>
              <div className="idea-entity-fields">
                <div className="idea-entity-card-head">
                  <span>{entityTypeLabel(entity.type)}</span>
                  <button type="button" title="Focus Morpheus on this entity" onClick={() => focusEntity(entity)}>
                    <MessageSquare size={14} />
                  </button>
                </div>
                <input
                  value={form.name}
                  onChange={(event) => updateForm(entity.id, 'name', event.target.value)}
                  placeholder="Name"
                />
                <textarea
                  value={form.appearance}
                  onChange={(event) => updateForm(entity.id, 'appearance', event.target.value)}
                  placeholder="Appearance"
                  rows={3}
                />
                <textarea
                  value={form.description}
                  onChange={(event) => updateForm(entity.id, 'description', event.target.value)}
                  placeholder="Description"
                  rows={3}
                />
                <div className="idea-state-row">
                  {states.map((state) => (
                    <span key={state.tag} title={state.description}>{state.label}</span>
                  ))}
                  <button
                    type="button"
                    onClick={() => setStateDrafts((current) => ({
                      ...current,
                      [entity.id]: current[entity.id] ? null : { name: '', description: '' },
                    }))}
                  >
                    <Plus size={12} />
                    state
                  </button>
                </div>
                {stateDraft ? (
                  <div className="idea-state-editor">
                    <input
                      value={stateDraft.name}
                      onChange={(event) => setStateDrafts((current) => ({
                        ...current,
                        [entity.id]: { ...(current[entity.id] || { name: '', description: '' }), name: event.target.value },
                      }))}
                      placeholder="State name"
                    />
                    <input
                      value={stateDraft.description}
                      onChange={(event) => setStateDrafts((current) => ({
                        ...current,
                        [entity.id]: { ...(current[entity.id] || { name: '', description: '' }), description: event.target.value },
                      }))}
                      placeholder="State description"
                    />
                    <button type="button" onClick={() => void saveState(entity)} disabled={savingId === `state:${entity.id}`}>
                      Save
                    </button>
                  </div>
                ) : null}
                <button type="button" className="idea-save-button" onClick={() => void saveEntity(entity)} disabled={savingId === `entity:${entity.id}`}>
                  Save
                </button>
              </div>
            </article>
          );
        })}

        {drafts.map((draft, index) => (
          <article key={`draft-${index}`} className="idea-entity-card is-draft">
            <label
              className={`idea-image-drop ${draft.imagePreview ? 'has-image' : ''}`}
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => handleDraftDrop(event, index)}
            >
              {draft.imagePreview ? <img src={draft.imagePreview} alt={draft.name || 'Draft entity'} /> : <Upload size={20} />}
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp,image/*"
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0] || null;
                  applyImageFile(file, (imageFile, preview) => setDraftImage(index, imageFile, preview));
                  event.currentTarget.value = '';
                }}
              />
            </label>
            <div className="idea-entity-fields">
              <div className="idea-entity-card-head">
                <span>{entityTypeLabel(draft.type)}</span>
              </div>
              <input value={draft.name} onChange={(event) => updateDraft(index, 'name', event.target.value)} placeholder="Name" />
              <textarea value={draft.appearance} onChange={(event) => updateDraft(index, 'appearance', event.target.value)} placeholder="Appearance" rows={3} />
              <textarea value={draft.description} onChange={(event) => updateDraft(index, 'description', event.target.value)} placeholder="Description" rows={3} />
              <button type="button" className="idea-save-button" onClick={() => void saveDraft(draft, index)} disabled={savingId === `draft:${index}`}>
                Save
              </button>
            </div>
          </article>
        ))}
      </div>
      </>
      )}
    </div>
  );
}
