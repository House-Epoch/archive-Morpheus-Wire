export type ProjectType = 'series' | 'feature' | 'short_film' | 'comic_book' | 'novel' | 'book';

export interface ScopeLabels {
  cp3: string;  // e.g., 'Series'
  cp2: string;  // e.g., 'Season'
  cp1: string;  // e.g., 'Episode'
  gp1: string;  // always 'Scene' (consistent across media)
  gp2: string;  // always 'Beat'
  gp3: string;  // always 'Event Point' (derived, not prose)
}

export const SCOPE_LABELS: Record<ProjectType, ScopeLabels> = {
  series:     { cp3: 'Series',     cp2: 'Season',   cp1: 'Episode',  gp1: 'Scene', gp2: 'Beat', gp3: 'Event Point' },
  feature:    { cp3: 'Feature',    cp2: 'Act',      cp1: 'Sequence', gp1: 'Scene', gp2: 'Beat', gp3: 'Event Point' },
  short_film: { cp3: 'Short Film', cp2: 'Act',      cp1: 'Sequence', gp1: 'Scene', gp2: 'Beat', gp3: 'Event Point' },
  comic_book: { cp3: 'Comic Book', cp2: 'Issue',    cp1: 'Page',     gp1: 'Panel', gp2: 'Beat', gp3: 'Event Point' },
  novel:      { cp3: 'Novel',      cp2: 'Chapter',  cp1: 'Section',  gp1: 'Scene', gp2: 'Beat', gp3: 'Event Point' },
  book:       { cp3: 'Book',       cp2: 'Chapter',  cp1: 'Panel',    gp1: 'Scene', gp2: 'Beat', gp3: 'Event Point' },
};
