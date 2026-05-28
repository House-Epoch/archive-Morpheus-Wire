import type { FrameReferenceAsset } from '../services/mediaTools';

export type ReferenceLibraryCategory = 'cast' | 'prop' | 'location' | 'frame' | 'custom' | 'image';

export const REFERENCE_LIBRARY_CATEGORIES: Array<{ value: ReferenceLibraryCategory; label: string }> = [
  { value: 'cast', label: 'Cast' },
  { value: 'prop', label: 'Props' },
  { value: 'location', label: 'Locations' },
  { value: 'frame', label: 'Frames' },
  { value: 'custom', label: 'Uploads' },
  { value: 'image', label: 'Other' },
];

export const DEFAULT_EXPANDED_REFERENCE_CATEGORIES = new Set<ReferenceLibraryCategory>(
  REFERENCE_LIBRARY_CATEGORIES.map((category) => category.value),
);

export function referenceAssetCategory(asset: FrameReferenceAsset): ReferenceLibraryCategory {
  const kind = String(asset.kind || '').toLowerCase();
  if (kind === 'cast' || kind === 'cast_asset') return 'cast';
  if (kind === 'prop' || kind === 'props' || kind === 'prop_asset') return 'prop';
  if (kind === 'location' || kind === 'locations' || kind === 'location_asset') return 'location';
  if (kind === 'frame' || kind === 'frames' || kind === 'frame_image') return 'frame';
  if (kind === 'custom') return 'custom';

  const rel = String(asset.rel_path || '').replace(/\\/g, '/');
  if (rel.startsWith('cast/')) return 'cast';
  if (rel.startsWith('props/')) return 'prop';
  if (rel.startsWith('locations/')) return 'location';
  if (rel.startsWith('frames/composed/')) return 'frame';
  if (rel.startsWith('media_tools/references/')) return 'custom';
  return 'image';
}

export function groupedReferenceAssets(
  assets: FrameReferenceAsset[],
): Record<ReferenceLibraryCategory, FrameReferenceAsset[]> {
  const grouped: Record<ReferenceLibraryCategory, FrameReferenceAsset[]> = {
    cast: [],
    prop: [],
    location: [],
    frame: [],
    custom: [],
    image: [],
  };
  for (const asset of assets) {
    grouped[referenceAssetCategory(asset)].push(asset);
  }
  return grouped;
}
