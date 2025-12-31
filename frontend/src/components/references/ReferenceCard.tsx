'use client';

import { ReferenceSheet, CharacterAttributes } from '@/types';
import { referencesAPI } from '@/lib/api';
import { Card, CardContent } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { getEntityTypeIcon } from '@/lib/utils';

interface ReferenceCardProps {
  reference: ReferenceSheet;
  onClick?: () => void;
  isSelected?: boolean;
}

export function ReferenceCard({ reference, onClick, isSelected }: ReferenceCardProps) {
  const attrs = reference.attributes as CharacterAttributes;

  return (
    <Card
      className={`cursor-pointer transition-all hover:shadow-md ${
        isSelected ? 'ring-2 ring-primary-500' : ''
      }`}
      onClick={onClick}
    >
      <div className="aspect-square relative overflow-hidden rounded-t-xl">
        <img
          src={referencesAPI.getImageUrl(reference.id)}
          alt={reference.display_name}
          className="w-full h-full object-cover"
        />
        <div className="absolute top-2 right-2">
          <Badge variant="info">
            {getEntityTypeIcon(reference.entity_type)} {reference.entity_type}
          </Badge>
        </div>
      </div>
      <CardContent className="p-4">
        <h3 className="font-semibold text-gray-900 mb-1">{reference.display_name}</h3>
        <p className="text-xs text-gray-500 font-mono mb-3">{reference.entity_id}</p>
        
        {reference.entity_type === 'character' && attrs && (
          <div className="space-y-1 text-xs text-gray-600">
            {attrs.hair_color && (
              <p><span className="text-gray-400">Hair:</span> {attrs.hair_color}</p>
            )}
            {attrs.costume_description && (
              <p className="truncate">
                <span className="text-gray-400">Costume:</span> {attrs.costume_description}
              </p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

