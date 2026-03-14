"use client";

import { useEffect } from "react";
import { X } from "lucide-react";

interface ShortcutSheetProps {
  onClose: () => void;
}

const sections = [
  {
    title: "Navigation",
    shortcuts: [
      { keys: ["←", "↑"], desc: "Previous clip" },
      { keys: ["→", "↓"], desc: "Next clip" },
      { keys: ["Home"], desc: "Jump to start" },
      { keys: ["End"], desc: "Jump to end" },
    ],
  },
  {
    title: "Playback",
    shortcuts: [
      { keys: ["K"], desc: "Play / Pause" },
      { keys: ["J"], desc: "Play reverse" },
      { keys: ["L"], desc: "Play forward" },
      { keys: ["Space"], desc: "Open full preview" },
    ],
  },
  {
    title: "Editing",
    shortcuts: [
      { keys: ["Del", "⌫"], desc: "Delete selected clip" },
      { keys: ["⌘D", "Ctrl+D"], desc: "Duplicate selected clip" },
      { keys: ["["], desc: "Trim start in by 0.5s" },
      { keys: ["]"], desc: "Trim end in by 0.5s" },
    ],
  },
  {
    title: "View",
    shortcuts: [
      { keys: ["?"], desc: "Toggle this cheat sheet" },
      { keys: ["Esc"], desc: "Close overlays" },
    ],
  },
];

function Kbd({ label }: { label: string }) {
  return (
    <kbd className="inline-flex items-center rounded bg-zinc-700 px-2 py-0.5 font-mono text-xs text-zinc-200">
      {label}
    </kbd>
  );
}

export function ShortcutSheet({ onClose }: ShortcutSheetProps) {
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" || e.key === "?") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="relative w-full max-w-lg rounded-xl bg-zinc-900/95 p-6 shadow-2xl ring-1 ring-zinc-700/50"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="mb-5 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-zinc-100">Keyboard Shortcuts</h2>
          <button
            onClick={onClose}
            className="rounded-md p-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100 transition-colors"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Sections */}
        <div className="grid grid-cols-2 gap-x-8 gap-y-5">
          {sections.map((section) => (
            <div key={section.title}>
              <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-zinc-400">
                {section.title}
              </p>
              <ul className="space-y-1.5">
                {section.shortcuts.map((s) => (
                  <li key={s.desc} className="flex items-center justify-between gap-3">
                    <span className="text-xs text-zinc-300">{s.desc}</span>
                    <span className="flex shrink-0 items-center gap-1">
                      {s.keys.map((k) => (
                        <Kbd key={k} label={k} />
                      ))}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <p className="mt-5 text-center text-xs text-zinc-500">Press ? or Esc to close</p>
      </div>
    </div>
  );
}
