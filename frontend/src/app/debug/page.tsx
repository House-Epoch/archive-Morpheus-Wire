"use client";

import { useState } from "react";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input, Textarea, Label } from "@/components/ui/Input";
import {
  storiesAPI,
  actsAPI,
  scenesAPI,
  entityProfilesAPI,
  chronographAPI,
  emotionalLibraryAPI,
  conflictsAPI,
  tasksAPI,
  outlineCardsAPI,
} from "@/lib/api";

type TestResult = {
  endpoint: string;
  status: "pending" | "success" | "error";
  data?: unknown;
  error?: string;
  duration?: number;
};

export default function DebugPage() {
  const [results, setResults] = useState<TestResult[]>([]);
  const [testStoryId, setTestStoryId] = useState("");
  const [isRunning, setIsRunning] = useState(false);

  const addResult = (result: TestResult) => {
    setResults((prev) => [...prev, result]);
  };

  const runTest = async (
    name: string,
    fn: () => Promise<unknown>
  ): Promise<unknown> => {
    const start = Date.now();
    try {
      const data = await fn();
      addResult({
        endpoint: name,
        status: "success",
        data,
        duration: Date.now() - start,
      });
      return data;
    } catch (error) {
      addResult({
        endpoint: name,
        status: "error",
        error: error instanceof Error ? error.message : String(error),
        duration: Date.now() - start,
      });
      return null;
    }
  };

  const runAllTests = async () => {
    setIsRunning(true);
    setResults([]);

    // Test Stories API
    const stories = await runTest("GET /stories", () => storiesAPI.list());
    
    if (Array.isArray(stories) && stories.length > 0) {
      const storyId = (stories[0] as { id: string }).id;
      setTestStoryId(storyId);

      await runTest(`GET /stories/${storyId}`, () => storiesAPI.get(storyId));
      
      // Test Acts API
      const acts = await runTest(`GET /acts/by-story/${storyId}`, () =>
        actsAPI.listByStory(storyId)
      );

      if (Array.isArray(acts) && acts.length > 0) {
        const actId = (acts[0] as { id: string }).id;
        await runTest(`GET /acts/${actId}`, () => actsAPI.get(actId));
        
        // Test Scenes API
        await runTest(`GET /scenes/by-act/${actId}`, () =>
          scenesAPI.listByAct(actId)
        );
      }

      // Test Entity Profiles API
      await runTest(`GET /entity-profiles/by-story/${storyId}`, () =>
        entityProfilesAPI.listByStory(storyId)
      );

      // Test Outline Cards API
      await runTest(`GET /outline-cards/by-story/${storyId}`, () =>
        outlineCardsAPI.listByStory(storyId)
      );

      // Test Chronograph API
      await runTest(`GET /chronograph/story/${storyId}/data`, () =>
        chronographAPI.getData(storyId)
      );

      // Test Conflicts API
      await runTest(`GET /conflicts/story/${storyId}`, () =>
        conflictsAPI.getByStory(storyId)
      );

      // Test Tasks API
      await runTest(`GET /tasks/story/${storyId}`, () =>
        tasksAPI.getByStory(storyId)
      );
    }

    // Test Emotional Library API
    await runTest("GET /emotional-library", () => emotionalLibraryAPI.getAll());

    setIsRunning(false);
  };

  const clearResults = () => {
    setResults([]);
    setTestStoryId("");
  };

  return (
    <div className="min-h-screen p-8">
      <div className="max-w-6xl mx-auto">
        <div className="flex items-center justify-between mb-8">
          <div>
            <h1 className="text-3xl font-bold">Debug Test Bed</h1>
            <p className="text-[var(--muted)]">
              Test API operations and UI components
            </p>
          </div>
          <div className="flex gap-2">
            <Button onClick={runAllTests} disabled={isRunning}>
              {isRunning ? "Running..." : "Run All Tests"}
            </Button>
            <Button variant="secondary" onClick={clearResults}>
              Clear
            </Button>
          </div>
        </div>

        {testStoryId && (
          <div className="mb-4 p-3 bg-[var(--card)] rounded-lg">
            <span className="text-sm text-[var(--muted)]">Test Story ID: </span>
            <code className="text-sm">{testStoryId}</code>
          </div>
        )}

        {/* Results */}
        <div className="space-y-4">
          <h2 className="text-xl font-semibold">Test Results</h2>
          {results.length === 0 ? (
            <Card>
              <CardContent className="py-8 text-center text-[var(--muted)]">
                Click &quot;Run All Tests&quot; to test API endpoints
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-2">
              {results.map((result, i) => (
                <TestResultCard key={i} result={result} />
              ))}
            </div>
          )}
        </div>

        {/* Manual Test Section */}
        <ManualTestSection storyId={testStoryId} onResult={addResult} />

        {/* Component Test Section */}
        <ComponentTestSection />
      </div>
    </div>
  );
}

function TestResultCard({ result }: { result: TestResult }) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div
      className={`p-3 rounded-lg border cursor-pointer ${
        result.status === "success"
          ? "border-green-500/30 bg-green-500/10"
          : result.status === "error"
          ? "border-red-500/30 bg-red-500/10"
          : "border-[var(--border)] bg-[var(--card)]"
      }`}
      onClick={() => setExpanded(!expanded)}
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span
            className={`text-sm ${
              result.status === "success"
                ? "text-green-500"
                : result.status === "error"
                ? "text-red-500"
                : "text-[var(--muted)]"
            }`}
          >
            {result.status === "success" ? "✓" : result.status === "error" ? "✗" : "○"}
          </span>
          <code className="text-sm">{result.endpoint}</code>
        </div>
        {result.duration && (
          <span className="text-xs text-[var(--muted)]">{result.duration}ms</span>
        )}
      </div>
      {expanded && (
        <div className="mt-2 pt-2 border-t border-[var(--border)]">
          <pre className="text-xs overflow-auto max-h-48 p-2 bg-black/20 rounded">
            {result.error
              ? result.error
              : JSON.stringify(result.data, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}

function ManualTestSection({
  storyId,
  onResult,
}: {
  storyId: string;
  onResult: (result: TestResult) => void;
}) {
  const [newStoryTitle, setNewStoryTitle] = useState("");
  const [newStoryPrompt, setNewStoryPrompt] = useState("");

  const createTestStory = async () => {
    if (!newStoryTitle) return;
    const start = Date.now();
    try {
      const data = await storiesAPI.create({
        title: newStoryTitle,
        prompt: newStoryPrompt,
        genre: "Fantasy",
        length_tier: "medium_production",
      });
      onResult({
        endpoint: "POST /stories (create)",
        status: "success",
        data,
        duration: Date.now() - start,
      });
      setNewStoryTitle("");
      setNewStoryPrompt("");
    } catch (error) {
      onResult({
        endpoint: "POST /stories (create)",
        status: "error",
        error: error instanceof Error ? error.message : String(error),
        duration: Date.now() - start,
      });
    }
  };

  const generateOutline = async () => {
    if (!storyId) return;
    const start = Date.now();
    try {
      const data = await storiesAPI.generateOutline(storyId);
      onResult({
        endpoint: `POST /stories/${storyId}/generate-outline`,
        status: "success",
        data,
        duration: Date.now() - start,
      });
    } catch (error) {
      onResult({
        endpoint: `POST /stories/${storyId}/generate-outline`,
        status: "error",
        error: error instanceof Error ? error.message : String(error),
        duration: Date.now() - start,
      });
    }
  };

  return (
    <div className="mt-8 space-y-4">
      <h2 className="text-xl font-semibold">Manual Tests</h2>

      <Card>
        <CardHeader>
          <CardTitle>Create Test Story</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div>
            <Label htmlFor="test-title">Title</Label>
            <Input
              id="test-title"
              value={newStoryTitle}
              onChange={(e) => setNewStoryTitle(e.target.value)}
              placeholder="Test Story Title"
            />
          </div>
          <div>
            <Label htmlFor="test-prompt">Prompt</Label>
            <Textarea
              id="test-prompt"
              value={newStoryPrompt}
              onChange={(e) => setNewStoryPrompt(e.target.value)}
              placeholder="Story prompt..."
              rows={2}
            />
          </div>
          <Button onClick={createTestStory} disabled={!newStoryTitle}>
            Create Story
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Story Operations</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <Button
            variant="secondary"
            onClick={generateOutline}
            disabled={!storyId}
          >
            Generate Outline for Test Story
          </Button>
          {!storyId && (
            <p className="text-xs text-[var(--muted)]">
              Run tests first to select a story
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function ComponentTestSection() {
  return (
    <div className="mt-8 space-y-4">
      <h2 className="text-xl font-semibold">Component Tests</h2>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Button Variants</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button variant="primary">Primary</Button>
            <Button variant="secondary">Secondary</Button>
            <Button variant="ghost">Ghost</Button>
            <Button variant="destructive">Destructive</Button>
            <Button disabled>Disabled</Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Button Sizes</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2 items-center">
            <Button size="sm">Small</Button>
            <Button size="md">Medium</Button>
            <Button size="lg">Large</Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Entity Symbols</CardTitle>
          </CardHeader>
          <CardContent className="flex gap-4">
            <span className="glyph text-2xl" style={{ color: "#4A90D9" }}>◆</span>
            <span className="glyph text-2xl" style={{ color: "#E53935" }}>■</span>
            <span className="glyph text-2xl" style={{ color: "#7CB342" }}>▲</span>
            <span className="glyph text-2xl" style={{ color: "#FFB300" }}>⬡</span>
            <span className="glyph text-2xl" style={{ color: "#8E24AA" }}>⇄</span>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Status Colors</CardTitle>
          </CardHeader>
          <CardContent className="flex gap-2">
            <span className="px-2 py-1 rounded text-xs bg-gray-500/20 text-gray-400">pending</span>
            <span className="px-2 py-1 rounded text-xs bg-blue-500/20 text-blue-400">writing</span>
            <span className="px-2 py-1 rounded text-xs bg-green-500/20 text-green-400">complete</span>
            <span className="px-2 py-1 rounded text-xs bg-orange-500/20 text-orange-400">flagged</span>
            <span className="px-2 py-1 rounded text-xs bg-red-500/20 text-red-400">error</span>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

