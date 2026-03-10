import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { CollapsibleSection } from '../shared/CollapsibleSection';
import { Breadcrumb } from '../shared/Breadcrumb';
import { capitalize } from '../../lib/utils';
import { api } from '../../ipc/renderer-api';
import type { EntityProfileRow } from '../../types/electron';

interface EntityDetailProps {
  entityType: 'character' | 'location' | 'faction' | 'prop';
  sections: string[];
  /** Map section title → DB field_name(s) to display */
  fieldMap: Record<string, string[]>;
}

export function EntityDetail({ entityType, sections, fieldMap }: EntityDetailProps) {
  const { projectId, entityId } = useParams();
  const [profiles, setProfiles] = useState<EntityProfileRow[]>([]);
  const [entityRow, setEntityRow] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    if (!entityId) return;
    // Fetch profile fields
    api.entities.getEntityProfiles(entityId).then(setProfiles);

    // Fetch entity row based on type
    const fetchMap: Record<string, () => Promise<unknown[]>> = {
      character: api.entities.getCharacters,
      location: api.entities.getLocations,
      faction: api.entities.getFactions,
      prop: api.entities.getProps,
    };
    const fetcher = fetchMap[entityType];
    if (fetcher) {
      fetcher().then((list) => {
        const found = list.find((e: any) => e.name === entityId || e.id === entityId);
        if (found) setEntityRow(found as Record<string, unknown>);
      });
    }
  }, [entityId, entityType]);

  const getFieldValue = (fieldName: string): string | null => {
    // Check profiles first (richer data from enrichment pipeline)
    const profile = profiles.find((p) => p.field_name === fieldName);
    if (profile?.field_value) return profile.field_value;
    // Fall back to entity row column
    if (entityRow && fieldName in entityRow) {
      const val = entityRow[fieldName];
      return typeof val === 'string' ? val : null;
    }
    return null;
  };

  const getSectionContent = (section: string): string | null => {
    const fields = fieldMap[section];
    if (!fields) return null;
    const values = fields.map(getFieldValue).filter(Boolean);
    return values.length > 0 ? values.join('\n\n') : null;
  };

  return (
    <div className="max-w-3xl">
      <Breadcrumb
        items={[
          { label: capitalize(entityType) + 's', to: `/project/${projectId}/world/${entityType}s` },
          { label: entityId || 'Detail' },
        ]}
        className="mb-4"
      />

      <div className="flex items-start gap-4 mb-8">
        <div className="w-20 h-20 rounded-lg bg-bg-tertiary flex items-center justify-center text-2xl text-text-muted shrink-0">
          {entityId ? entityId[0].toUpperCase() : '?'}
        </div>
        <div>
          <h2 className="text-xl font-bold text-text-primary">{entityId || 'Entity'}</h2>
          <p className="text-sm text-text-muted">{capitalize(entityType)}</p>
          {entityRow && (entityRow as any).role && (
            <p className="text-xs text-accent mt-1">{(entityRow as any).role}</p>
          )}
        </div>
      </div>

      <div className="space-y-0">
        {sections.map((section) => {
          const content = getSectionContent(section);
          return (
            <CollapsibleSection key={section} title={section} defaultOpen={section === 'Summary'}>
              {content ? (
                <p className="whitespace-pre-wrap">{content}</p>
              ) : (
                <p className="text-text-muted italic">Not yet populated.</p>
              )}
            </CollapsibleSection>
          );
        })}
      </div>
    </div>
  );
}

export function CharacterDetail() {
  return (
    <EntityDetail
      entityType="character"
      sections={['Summary', 'Appearance', 'Psychology', 'Tendencies', 'Relationships', 'Language', 'Arc']}
      fieldMap={{
        Summary: ['notes', 'summary'],
        Appearance: ['appearance', 'distinguishing_features', 'clothing'],
        Psychology: ['personality', 'motivations', 'fears', 'flaws'],
        Tendencies: ['habits', 'skills', 'weaknesses'],
        Relationships: ['relationships'],
        Language: ['speech_pattern', 'vocabulary', 'catchphrases'],
        Arc: ['arc_start', 'arc_end', 'arc_transformations'],
      }}
    />
  );
}

export function LocationDetail() {
  return (
    <EntityDetail
      entityType="location"
      sections={['Summary', 'Description', 'Significance', 'Inhabitants', 'Rules', 'State Changes']}
      fieldMap={{
        Summary: ['significance'],
        Description: ['visual', 'auditory', 'atmosphere'],
        Significance: ['significance'],
        Inhabitants: ['inhabitants'],
        Rules: ['rules'],
        'State Changes': ['state_changes'],
      }}
    />
  );
}

export function FactionDetail() {
  return (
    <EntityDetail
      entityType="faction"
      sections={['Summary', 'Goals', 'Hierarchy', 'Members', 'Territories', 'Resources', 'Visual Identity']}
      fieldMap={{
        Summary: ['theme'],
        Goals: ['goal_public', 'goal_hidden'],
        Hierarchy: ['structure', 'leader'],
        Members: ['members'],
        Territories: ['territories'],
        Resources: ['resources'],
        'Visual Identity': ['theme'],
      }}
    />
  );
}

export function PropDetail() {
  return (
    <EntityDetail
      entityType="prop"
      sections={['Summary', 'Description', 'Significance', 'History', 'State Tracking']}
      fieldMap={{
        Summary: ['description'],
        Description: ['description'],
        Significance: ['significance'],
        History: ['history'],
        'State Tracking': ['states'],
      }}
    />
  );
}
