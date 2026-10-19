'use client';

import { useState, useEffect } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import * as VisuallyHidden from '@radix-ui/react-visually-hidden';
import { X, Save } from 'lucide-react';
import { fetchAPI } from '@/lib/utils';
import { toast } from '@/components/toast';

interface SettingsModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

interface Settings {
  ui: {
    theme: string;
    font_size: number;
  };
  project: {
    auto_save: boolean;
    auto_regen: boolean;
  };
}

const DEFAULT_SETTINGS: Settings = {
  ui: { theme: 'dark', font_size: 13 },
  project: { auto_save: true, auto_regen: false }
};

export function SettingsModal({ open, onOpenChange }: SettingsModalProps) {
  const [settings, setSettings] = useState<Settings>(DEFAULT_SETTINGS);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    if (open) {
      loadSettings();
    }
  }, [open]);

  const loadSettings = async () => {
    try {
      const data = await fetchAPI<Partial<Settings>>('/api/settings');
      setSettings({ ...DEFAULT_SETTINGS, ...data });
    } catch (e) {
      console.error('Failed to load settings:', e);
    }
  };

  const handleSave = async () => {
    setIsSaving(true);
    try {
      await fetchAPI<void>('/api/settings', {
        method: 'POST',
        body: JSON.stringify(settings)
      });
      onOpenChange(false);
    } catch (e) {
      console.error('Failed to save settings:', e);
      toast.error('Save Failed', e instanceof Error ? e.message : 'Failed to save settings');
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/60 z-50" />
        <Dialog.Content className="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[550px] max-w-[calc(100vw-2rem)] max-h-[calc(100vh-2rem)] bg-gradient-to-br from-[#0a1f0a] via-[#0d0d0d] to-[#0a0a0a] border border-[#39ff14]/30 rounded-lg shadow-xl shadow-[#39ff14]/10 z-50 flex flex-col">
          <VisuallyHidden.Root>
            <Dialog.Description>
              Configure application settings including UI preferences and project defaults.
            </Dialog.Description>
          </VisuallyHidden.Root>
          {/* Header */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-gl-border">
            <Dialog.Title className="text-xl font-semibold text-gl-text-primary">
              Settings
            </Dialog.Title>
            <Dialog.Close className="p-1 hover:bg-gl-bg-hover rounded">
              <X className="w-5 h-5 text-gl-text-muted" />
            </Dialog.Close>
          </div>

          {/* Content */}
          <div className="flex-1 overflow-y-auto p-6 space-y-4">
            {/* UI Preferences */}
            <div className="bg-gl-bg-medium rounded-lg p-4">
              <h3 className="text-sm font-medium text-gl-text-primary mb-2">Theme</h3>
              <select value={settings.ui.theme}
                onChange={e => setSettings({...settings, ui: {...settings.ui, theme: e.target.value}})}
                className="w-full px-3 py-2 bg-[#2a2a2a] border border-gl-border rounded text-gray-100 [&>option]:bg-[#2a2a2a] [&>option]:text-gray-100">
                <option value="dark" className="bg-[#2a2a2a] text-gray-100">Dark</option>
                <option value="light" className="bg-[#2a2a2a] text-gray-100">Light</option>
                <option value="system" className="bg-[#2a2a2a] text-gray-100">System</option>
              </select>
            </div>
            <div className="bg-gl-bg-medium rounded-lg p-4">
              <h3 className="text-sm font-medium text-gl-text-primary mb-2">Font Size: {settings.ui.font_size}px</h3>
              <input type="range" min="10" max="18" value={settings.ui.font_size}
                onChange={e => setSettings({...settings, ui: {...settings.ui, font_size: parseInt(e.target.value)}})}
                className="w-full" />
            </div>

            {/* Project Defaults */}
            <div className="bg-gl-bg-medium rounded-lg p-4 space-y-3">
              <h3 className="text-sm font-medium text-gl-text-primary mb-2">Project Defaults</h3>
              <label className="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" checked={settings.project.auto_save}
                  onChange={e => setSettings({...settings, project: {...settings.project, auto_save: e.target.checked}})}
                  className="w-4 h-4 rounded" />
                <span className="text-sm text-gl-text-primary">Enable auto-save</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" checked={settings.project.auto_regen}
                  onChange={e => setSettings({...settings, project: {...settings.project, auto_regen: e.target.checked}})}
                  className="w-4 h-4 rounded" />
                <span className="text-sm text-gl-text-primary">Auto-queue regeneration on edit</span>
              </label>
            </div>
          </div>

          {/* Footer */}
          <div className="flex justify-end gap-3 px-6 py-4 border-t border-gray-700">
            <button onClick={() => onOpenChange(false)} className="px-4 py-2 text-sm bg-gray-700 hover:bg-gray-600 border border-gray-600 rounded-md font-medium text-white transition-colors">
              Cancel
            </button>
            <button onClick={handleSave} disabled={isSaving}
              className="px-4 py-2 text-sm bg-green-600 hover:bg-green-500 border border-green-500 rounded-md font-medium text-white flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed transition-colors">
              <Save className="w-4 h-4" /> Save Settings
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
