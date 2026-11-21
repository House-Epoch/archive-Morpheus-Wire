/**
 * BoardLayout — visual storyboarding view (CLR-016).
 * Wraps BoardGrid with header controls.
 */
import { BoardGrid } from './BoardGrid';

export function BoardLayout() {
  return (
    <div className="h-full flex flex-col">
      <div className="flex items-center justify-between mb-4 px-1">
        <h2 className="text-sm font-semibold text-text-primary">Storyboard</h2>
        <p className="text-[10px] text-text-muted">Click to select, double-click to drill in</p>
      </div>
      <div className="flex-1 overflow-y-auto px-1">
        <BoardGrid />
      </div>
    </div>
  );
}
