/**
 * GrainEditor — beat/panel level editor with 4 fields:
 * Dialogue, Visual, Action, State (CLR-003)
 */
import { useState, useEffect } from 'react';
import { cn } from '../../lib/utils';

interface GrainEditorProps {
  pointId: string;
  dialogue: string | null;
  visual: string | null;
  action: string | null;
  state: string | null;
  signaled?: boolean;
  onSave?: (fields: { content_dialogue: string | null; content_visual: string | null; content_action: string | null; content_state: string | null }) => void;
}

const TABS = ['Dialogue', 'Visual', 'Action', 'State'] as const;
type TabName = (typeof TABS)[number];

const FIELD_MAP: Record<TabName, string> = {
  Dialogue: 'content_dialogue',
  Visual: 'content_visual',
  Action: 'content_action',
  State: 'content_state',
};

export function GrainEditor({ dialogue, visual, action, state, signaled, onSave }: GrainEditorProps) {
  const [activeTab, setActiveTab] = useState<TabName>('Dialogue');
  const [values, setValues] = useState({
    Dialogue: dialogue ?? '',
    Visual: visual ?? '',
    Action: action ?? '',
    State: state ?? '',
  });
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    setValues({
      Dialogue: dialogue ?? '',
      Visual: visual ?? '',
      Action: action ?? '',
      State: state ?? '',
    });
    setDirty(false);
  }, [dialogue, visual, action, state]);

  const handleChange = (value: string) => {
    setValues((v) => ({ ...v, [activeTab]: value }));
    setDirty(true);
  };

  const handleSave = () => {
    if (onSave) {
      onSave({
        content_dialogue: values.Dialogue || null,
        content_visual: values.Visual || null,
        content_action: values.Action || null,
        content_state: values.State || null,
      });
    }
    setDirty(false);
  };

  return (
    <div className={cn(
      'border border-border rounded-lg overflow-hidden',
      signaled && 'border-yellow-500/40',
    )}>
      {/* Tab bar */}
      <div className="flex border-b border-border bg-bg-tertiary">
        {TABS.map((tab) => (
          <button
            key={tab}
            onClick={() => setActiveTab(tab)}
            className={cn(
              'px-3 py-2 text-xs font-medium transition-colors',
              activeTab === tab
                ? 'text-accent border-b-2 border-accent bg-bg-secondary'
                : 'text-text-muted hover:text-text-secondary',
            )}
          >
            {tab}
          </button>
        ))}
        <div className="flex-1" />
        {dirty && (
          <button
            onClick={handleSave}
            className="px-3 py-1 text-xs text-accent hover:text-accent-hover mr-1 self-center"
          >
            Save
          </button>
        )}
        {signaled && (
          <span className="text-yellow-400 text-xs self-center mr-2" title="Signaled point">&#9733; SIGNALED</span>
        )}
      </div>

      {/* Editor area */}
      <textarea
        value={values[activeTab]}
        onChange={(e) => handleChange(e.target.value)}
        placeholder={`Enter ${activeTab.toLowerCase()} content...`}
        className="w-full bg-bg-secondary p-3 text-sm text-text-primary resize-none min-h-[120px] focus:outline-none placeholder:text-text-muted"
      />
    </div>
  );
}
