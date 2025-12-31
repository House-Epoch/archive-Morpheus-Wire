"use client";

import { Card, CardHeader, CardTitle, CardContent, CardFooter } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { TagList } from "@/components/tags/TagBadge";
import type { Scene } from "@/lib/supabase";

interface SceneCardProps {
  scene: Scene;
  onWrite?: () => void;
  onAccept?: () => void;
  onEdit?: () => void;
}

export function SceneCard({ scene, onWrite, onAccept, onEdit }: SceneCardProps) {
  const statusColors = {
    pending: "text-[var(--muted)]",
    writing: "text-[var(--accent)]",
    complete: "text-[var(--secondary)]",
    flagged: "text-[var(--destructive)]",
  };
  
  return (
    <Card variant="interactive" className="h-full">
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle>Scene {scene.scene_number}</CardTitle>
          <span className={`text-sm ${statusColors[scene.status]}`}>
            {scene.status}
          </span>
        </div>
        {scene.location_tag && (
          <div className="text-sm text-[var(--muted)]">
            📍 {scene.location_tag}
          </div>
        )}
      </CardHeader>
      
      <CardContent>
        {scene.purpose && (
          <p className="text-sm mb-3">{scene.purpose}</p>
        )}
        
        {scene.characters && scene.characters.length > 0 && (
          <div className="mb-3">
            <div className="text-xs text-[var(--muted)] mb-1">Characters</div>
            <TagList tags={scene.characters} />
          </div>
        )}
        
        {scene.beats && scene.beats.length > 0 && (
          <div className="mb-3">
            <div className="text-xs text-[var(--muted)] mb-1">Beats</div>
            <ul className="text-sm space-y-1">
              {scene.beats.slice(0, 3).map((beat, i) => (
                <li key={i} className="text-[var(--muted)]">• {beat}</li>
              ))}
              {scene.beats.length > 3 && (
                <li className="text-[var(--muted)]">
                  +{scene.beats.length - 3} more...
                </li>
              )}
            </ul>
          </div>
        )}
        
        {scene.conflict_flags && scene.conflict_flags.length > 0 && (
          <div className="mt-3 p-2 bg-[var(--destructive)]10 rounded border border-[var(--destructive)]30">
            <div className="text-xs text-[var(--destructive)] font-medium">
              ⚠️ {scene.conflict_flags.length} conflict(s) detected
            </div>
          </div>
        )}
        
        {scene.word_count > 0 && (
          <div className="text-xs text-[var(--muted)] mt-2">
            {scene.word_count.toLocaleString()} words
          </div>
        )}
      </CardContent>
      
      <CardFooter className="gap-2">
        {scene.status === "pending" && onWrite && (
          <Button size="sm" onClick={onWrite}>
            Write
          </Button>
        )}
        {scene.status === "writing" && onAccept && (
          <Button size="sm" variant="secondary" onClick={onAccept}>
            Accept
          </Button>
        )}
        {onEdit && (
          <Button size="sm" variant="ghost" onClick={onEdit}>
            Edit
          </Button>
        )}
      </CardFooter>
    </Card>
  );
}

