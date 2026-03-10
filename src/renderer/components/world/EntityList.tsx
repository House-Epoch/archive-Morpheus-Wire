import { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Card } from '../shared/Card';
import { Tag } from '../shared/Tag';
import { LoadingSpinner } from '../shared/LoadingSpinner';
import { capitalize } from '../../lib/utils';
import { api } from '../../ipc/renderer-api';

interface EntityListProps {
  entityType: 'character' | 'location' | 'faction' | 'prop';
}

const colorMap = {
  character: 'green' as const,
  location: 'blue' as const,
  faction: 'purple' as const,
  prop: 'yellow' as const,
};

const fetchMap = {
  character: () => api.entities.getCharacters(),
  location: () => api.entities.getLocations(),
  faction: () => api.entities.getFactions(),
  prop: () => api.entities.getProps(),
};

export function EntityList({ entityType }: EntityListProps) {
  const { projectId } = useParams();
  const navigate = useNavigate();
  const [entities, setEntities] = useState<Array<{ id?: string; name?: string }>>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    fetchMap[entityType]().then((data) => {
      setEntities((data ?? []) as Array<{ id?: string; name?: string }>);
      setLoading(false);
    });
  }, [entityType]);

  if (loading) return <LoadingSpinner message={`Loading ${entityType}s...`} />;

  if (entities.length === 0) {
    return (
      <div className="text-center py-16">
        <p className="text-text-muted">No {entityType}s yet.</p>
        <p className="text-text-muted text-sm mt-1">Run the context engine pipeline to discover entities.</p>
      </div>
    );
  }

  return (
    <div>
      {/* Tag row */}
      <div className="flex flex-wrap gap-1.5 mb-6">
        {entities.map((e, i) => (
          <Tag
            key={i}
            label={e.name || `${capitalize(entityType)} ${i + 1}`}
            color={colorMap[entityType]}
            onClick={() => navigate(`/project/${projectId}/world/${entityType}s/${e.id || i}`)}
          />
        ))}
      </div>

      {/* Card grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {entities.map((e, i) => (
          <Card
            key={i}
            hover
            onClick={() => navigate(`/project/${projectId}/world/${entityType}s/${e.id || i}`)}
          >
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-full bg-bg-tertiary flex items-center justify-center text-text-muted text-sm shrink-0">
                {(e.name || '?')[0]}
              </div>
              <div>
                <p className="text-sm font-medium text-text-primary">{e.name || `${capitalize(entityType)} ${i + 1}`}</p>
                <p className="text-xs text-text-muted">{capitalize(entityType)}</p>
              </div>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
