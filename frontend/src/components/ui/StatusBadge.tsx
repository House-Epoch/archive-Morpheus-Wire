"use client";

import React from "react";
import { clsx } from "clsx";

type Status =
  | "draft"
  | "outlining"
  | "writing"
  | "review"
  | "complete"
  | "completed"
  | "flagged"
  | "pending"
  | "in_progress"
  | "failed"
  | "archived"
  | "approved"
  | "rejected"
  | "dismissed";

interface StatusBadgeProps {
  status: Status | string;
  size?: "sm" | "md" | "lg";
  showIcon?: boolean;
  pulse?: boolean;
}

const statusConfig: Record<
  Status,
  { color: string; bg: string; icon: string; label: string }
> = {
  draft: {
    color: "text-gray-400",
    bg: "bg-gray-500/20",
    icon: "○",
    label: "Draft",
  },
  outlining: {
    color: "text-blue-400",
    bg: "bg-blue-500/20",
    icon: "◐",
    label: "Outlining",
  },
  writing: {
    color: "text-yellow-400",
    bg: "bg-yellow-500/20",
    icon: "✎",
    label: "Writing",
  },
  review: {
    color: "text-purple-400",
    bg: "bg-purple-500/20",
    icon: "◉",
    label: "In Review",
  },
  complete: {
    color: "text-green-400",
    bg: "bg-green-500/20",
    icon: "✓",
    label: "Complete",
  },
  completed: {
    color: "text-green-400",
    bg: "bg-green-500/20",
    icon: "✓",
    label: "Completed",
  },
  flagged: {
    color: "text-red-400",
    bg: "bg-red-500/20",
    icon: "⚠",
    label: "Flagged",
  },
  pending: {
    color: "text-gray-400",
    bg: "bg-gray-500/20",
    icon: "◌",
    label: "Pending",
  },
  in_progress: {
    color: "text-blue-400",
    bg: "bg-blue-500/20",
    icon: "◐",
    label: "In Progress",
  },
  failed: {
    color: "text-red-400",
    bg: "bg-red-500/20",
    icon: "✗",
    label: "Failed",
  },
  archived: {
    color: "text-gray-500",
    bg: "bg-gray-600/20",
    icon: "▣",
    label: "Archived",
  },
  approved: {
    color: "text-green-400",
    bg: "bg-green-500/20",
    icon: "✓",
    label: "Approved",
  },
  rejected: {
    color: "text-red-400",
    bg: "bg-red-500/20",
    icon: "✗",
    label: "Rejected",
  },
  dismissed: {
    color: "text-gray-500",
    bg: "bg-gray-600/20",
    icon: "−",
    label: "Dismissed",
  },
};

const sizeClasses = {
  sm: "text-xs px-1.5 py-0.5",
  md: "text-sm px-2 py-1",
  lg: "text-base px-3 py-1.5",
};

export function StatusBadge({
  status,
  size = "md",
  showIcon = true,
  pulse = false,
}: StatusBadgeProps) {
  const config = statusConfig[status as Status] || {
    color: "text-gray-400",
    bg: "bg-gray-500/20",
    icon: "?",
    label: status,
  };

  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-full font-medium",
        config.color,
        config.bg,
        sizeClasses[size]
      )}
    >
      {showIcon && <span className="leading-none">{config.icon}</span>}
      <span>{config.label}</span>
      {pulse && (
        <span className="relative flex h-2 w-2 ml-1">
          <span
            className={clsx(
              "animate-ping absolute inline-flex h-full w-full rounded-full opacity-75",
              config.bg.replace("/20", "/50")
            )}
          />
          <span
            className={clsx(
              "relative inline-flex rounded-full h-2 w-2",
              config.bg.replace("/20", "")
            )}
          />
        </span>
      )}
    </span>
  );
}

// Convenience components for common statuses
export function DraftBadge() {
  return <StatusBadge status="draft" />;
}

export function WritingBadge() {
  return <StatusBadge status="writing" pulse />;
}

export function CompleteBadge() {
  return <StatusBadge status="complete" />;
}

export function FlaggedBadge() {
  return <StatusBadge status="flagged" showIcon />;
}

export default StatusBadge;
