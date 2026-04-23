"use client";

import React from "react";

interface StoryProgressProps {
  totalScenes: number;
  completedScenes: number;
  inProgressScenes: number;
  pendingScenes: number;
  flaggedScenes: number;
  totalWordCount: number;
  targetWordCount?: number;
}

export function StoryProgress({
  totalScenes,
  completedScenes,
  inProgressScenes,
  pendingScenes,
  flaggedScenes,
  totalWordCount,
  targetWordCount,
}: StoryProgressProps) {
  const completionPercent =
    totalScenes > 0 ? (completedScenes / totalScenes) * 100 : 0;
  const inProgressPercent =
    totalScenes > 0 ? (inProgressScenes / totalScenes) * 100 : 0;
  const flaggedPercent =
    totalScenes > 0 ? (flaggedScenes / totalScenes) * 100 : 0;

  const wordProgress = targetWordCount
    ? Math.min((totalWordCount / targetWordCount) * 100, 100)
    : null;

  return (
    <div className="bg-gray-800 rounded-lg p-4 space-y-4">
      {/* Scene Progress Bar */}
      <div className="space-y-2">
        <div className="flex justify-between text-sm">
          <span className="text-gray-400">Scene Progress</span>
          <span className="text-white font-medium">
            {completedScenes} / {totalScenes} scenes
          </span>
        </div>

        <div className="relative h-3 bg-gray-700 rounded-full overflow-hidden">
          {/* Completed (green) */}
          <div
            className="absolute left-0 top-0 h-full bg-green-500 transition-all duration-500"
            style={{ width: `${completionPercent}%` }}
          />
          {/* In Progress (blue) */}
          <div
            className="absolute top-0 h-full bg-blue-500 transition-all duration-500"
            style={{
              left: `${completionPercent}%`,
              width: `${inProgressPercent}%`,
            }}
          />
          {/* Flagged (red) */}
          <div
            className="absolute top-0 h-full bg-red-500 transition-all duration-500"
            style={{
              left: `${completionPercent + inProgressPercent}%`,
              width: `${flaggedPercent}%`,
            }}
          />
        </div>

        {/* Legend */}
        <div className="flex flex-wrap gap-4 text-xs">
          <div className="flex items-center gap-1.5">
            <div className="w-2.5 h-2.5 rounded-full bg-green-500" />
            <span className="text-gray-400">Complete ({completedScenes})</span>
          </div>
          <div className="flex items-center gap-1.5">
            <div className="w-2.5 h-2.5 rounded-full bg-blue-500" />
            <span className="text-gray-400">
              In Progress ({inProgressScenes})
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <div className="w-2.5 h-2.5 rounded-full bg-gray-600" />
            <span className="text-gray-400">Pending ({pendingScenes})</span>
          </div>
          {flaggedScenes > 0 && (
            <div className="flex items-center gap-1.5">
              <div className="w-2.5 h-2.5 rounded-full bg-red-500" />
              <span className="text-gray-400">Flagged ({flaggedScenes})</span>
            </div>
          )}
        </div>
      </div>

      {/* Word Count */}
      <div className="border-t border-gray-700 pt-4">
        <div className="flex justify-between items-end">
          <div>
            <div className="text-2xl font-bold text-white">
              {totalWordCount.toLocaleString()}
            </div>
            <div className="text-xs text-gray-500">words written</div>
          </div>

          {targetWordCount && (
            <div className="text-right">
              <div className="text-sm text-gray-400">
                {Math.round(wordProgress!)}% of target
              </div>
              <div className="text-xs text-gray-500">
                {targetWordCount.toLocaleString()} target
              </div>
            </div>
          )}
        </div>

        {targetWordCount && (
          <div className="mt-2 h-1.5 bg-gray-700 rounded-full overflow-hidden">
            <div
              className="h-full bg-purple-500 transition-all duration-500"
              style={{ width: `${wordProgress}%` }}
            />
          </div>
        )}
      </div>

      {/* Completion Percentage Circle */}
      <div className="flex justify-center pt-2">
        <div className="relative w-24 h-24">
          <svg className="w-full h-full transform -rotate-90">
            {/* Background circle */}
            <circle
              cx="48"
              cy="48"
              r="40"
              fill="none"
              stroke="#374151"
              strokeWidth="8"
            />
            {/* Progress circle */}
            <circle
              cx="48"
              cy="48"
              r="40"
              fill="none"
              stroke="#10B981"
              strokeWidth="8"
              strokeLinecap="round"
              strokeDasharray={`${completionPercent * 2.51} 251`}
              className="transition-all duration-500"
            />
          </svg>
          <div className="absolute inset-0 flex items-center justify-center">
            <span className="text-xl font-bold text-white">
              {Math.round(completionPercent)}%
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

export default StoryProgress;
