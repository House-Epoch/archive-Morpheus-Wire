"use client";

import { parseTag } from "@/lib/tags";

interface TagBadgeProps {
  tag: string;
  size?: "sm" | "md" | "lg";
  showCategory?: boolean;
  onClick?: () => void;
}

export function TagBadge({
  tag,
  size = "md",
  showCategory = false,
  onClick,
}: TagBadgeProps) {
  const parsed = parseTag(tag);
  
  if (!parsed) {
    return (
      <span className="text-[var(--destructive)] text-sm">
        Invalid tag: {tag}
      </span>
    );
  }
  
  const sizeClasses = {
    sm: "px-1.5 py-0.5 text-xs",
    md: "px-2 py-1 text-sm",
    lg: "px-3 py-1.5 text-base",
  };
  
  return (
    <span
      className={`
        inline-flex items-center gap-1 rounded-md font-medium
        ${sizeClasses[size]}
        ${onClick ? "cursor-pointer hover:opacity-80" : ""}
      `}
      style={{
        backgroundColor: `${parsed.color}20`,
        color: parsed.color,
        border: `1px solid ${parsed.color}40`,
      }}
      onClick={onClick}
    >
      {showCategory && (
        <span className="opacity-60">{parsed.category}:</span>
      )}
      <span>{parsed.displayName}</span>
    </span>
  );
}

interface TagListProps {
  tags: string[];
  size?: "sm" | "md" | "lg";
  onTagClick?: (tag: string) => void;
}

export function TagList({ tags, size = "sm", onTagClick }: TagListProps) {
  return (
    <div className="flex flex-wrap gap-1">
      {tags.map((tag) => (
        <TagBadge
          key={tag}
          tag={tag}
          size={size}
          onClick={onTagClick ? () => onTagClick(tag) : undefined}
        />
      ))}
    </div>
  );
}

