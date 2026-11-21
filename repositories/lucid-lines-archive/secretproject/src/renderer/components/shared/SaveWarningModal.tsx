import { useSaveStore } from '../../stores/save-store';
import { cn } from '../../lib/utils';

export function SaveWarningModal() {
  const { showWarningModal, warnings, saveSource, closeWarningModal } = useSaveStore();

  if (!showWarningModal) return null;

  const handleConfirm = async () => {
    // Commit via IPC
    try {
      await (window as any).api?.entities?.updateWorldParams?.({}); // TODO: wire to save:commit
    } catch { /* handled by caller */ }
    closeWarningModal();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div className="bg-bg-secondary border border-border rounded-xl w-full max-w-md p-6 shadow-2xl">
        <h3 className="text-lg font-bold text-text-primary mb-3">Save Changes</h3>
        <p className="text-sm text-text-secondary mb-4">
          These changes may affect continuity. Review before saving.
        </p>

        {warnings.length > 0 ? (
          <div className="space-y-2 mb-4 max-h-48 overflow-y-auto">
            {warnings.map((w, i) => (
              <div
                key={i}
                className={cn(
                  'p-2 rounded text-xs',
                  w.severity === 'high' && 'bg-red-500/10 text-red-400 border border-red-500/20',
                  w.severity === 'medium' && 'bg-yellow-500/10 text-yellow-400 border border-yellow-500/20',
                  w.severity === 'low' && 'bg-blue-500/10 text-blue-400 border border-blue-500/20',
                )}
              >
                {w.message}
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-text-muted mb-4">No warnings. Safe to save.</p>
        )}

        <div className="flex gap-3 justify-end">
          <button
            onClick={closeWarningModal}
            className="px-4 py-2 text-sm text-text-muted hover:text-text-secondary transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={handleConfirm}
            className="px-4 py-2 text-sm bg-accent text-white rounded-lg hover:bg-accent/90 transition-colors"
          >
            Save
          </button>
        </div>
      </div>
    </div>
  );
}
