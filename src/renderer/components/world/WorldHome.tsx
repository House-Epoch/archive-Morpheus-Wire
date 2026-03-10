import { useEffect, useState } from 'react';
import { CollapsibleSection } from '../shared/CollapsibleSection';
import { useProjectStore } from '../../stores/project-store';
import { api } from '../../ipc/renderer-api';
import type { WorldParamsRow } from '../../types/electron';

/** Maps UI section titles → DB column keys from world_params */
const SECTION_FIELD_MAP: Record<string, (keyof WorldParamsRow)[]> = {
  'Principles': ['principles'],
  'Technology': ['tech_level', 'tech_notable'],
  'Customs and Appearance': ['clothing', 'traditions', 'social_norms'],
  'Events': ['historical_events'],
  'Civics': ['governance', 'laws', 'social_structure'],
  'Geography': ['geography', 'regions', 'climate'],
  'Calendar & Time': ['calendar_system', 'current_period'],
  'Conflict Landscape': ['central_conflict', 'conflict_factions', 'conflict_stakes'],
  'Tone & Genre': ['genre', 'tone', 'themes'],
  'Physiology': ['species', 'species_traits'],
  'Phenology': ['aging_rules', 'lifespans'],
};

const sectionTitles = Object.keys(SECTION_FIELD_MAP);

export function WorldHome() {
  const { metadata } = useProjectStore();
  const [worldParams, setWorldParams] = useState<WorldParamsRow | null>(null);

  useEffect(() => {
    api.entities.getWorldParams().then((wp) => {
      setWorldParams(wp);
    });
  }, []);

  const getSectionContent = (title: string): string | null => {
    if (!worldParams) return null;
    const fields = SECTION_FIELD_MAP[title];
    if (!fields) return null;
    const values = fields
      .map((f) => worldParams[f])
      .filter((v): v is string => typeof v === 'string' && v.length > 0);
    return values.length > 0 ? values.join('\n\n') : null;
  };

  return (
    <div className="max-w-3xl">
      {/* Project overview */}
      <div className="flex items-start gap-4 mb-8">
        <div className="w-24 h-32 bg-bg-tertiary rounded-lg shrink-0 flex items-center justify-center">
          <span className="text-2xl text-text-muted">&#127910;</span>
        </div>
        <div>
          <h2 className="text-2xl font-bold text-text-primary mb-2">{metadata?.name || 'Project'}</h2>
          <p className="text-sm text-text-secondary">
            {worldParams ? 'World parameters loaded from context engine.' : 'Run the pipeline to populate world parameters.'}
          </p>
        </div>
      </div>

      {/* World Parameters */}
      <div className="space-y-0">
        {sectionTitles.map((title) => {
          const content = getSectionContent(title);
          return (
            <CollapsibleSection key={title} title={title} defaultOpen={false}>
              {content ? (
                <p className="whitespace-pre-wrap">{content}</p>
              ) : (
                <p className="text-text-muted italic">Not yet populated. Run the context engine pipeline to generate this section.</p>
              )}
            </CollapsibleSection>
          );
        })}
      </div>
    </div>
  );
}
