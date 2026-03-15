/**
 * Package normalizer for Lucidboard.
 *
 * Transforms the three StagedPromptPackage shapes into a unified TimelineCard[].
 */

import type {
  TimelineCard,
  StoryboardPackage,
  ComicPackage,
  VideoPackage,
  RawStoryboardFrame,
  RawComicPage,
  RawComicPanel,
  RawVideoScene,
  RawVideoFrame,
} from "./lucidboard-types";

export function normalizePackage(
  pkg: Record<string, unknown>,
  format: string,
): TimelineCard[] {
  switch (format) {
    case "storyboard":
      return normalizeStoryboard(pkg as unknown as StoryboardPackage);
    case "comic":
      return normalizeComic(pkg as unknown as ComicPackage);
    case "video":
      return normalizeVideo(pkg as unknown as VideoPackage);
    default:
      return normalizeStoryboard(pkg as unknown as StoryboardPackage);
  }
}

function normalizeStoryboard(pkg: StoryboardPackage): TimelineCard[] {
  const frames = pkg.frames || [];
  return frames.map((frame: RawStoryboardFrame, i: number): TimelineCard => ({
    id: `frame-${i}`,
    itemPath: `frames.${i}`,
    label: `Frame ${frame.frame_number ?? i + 1}`,
    groupLabel: `Scene ${frame.scene ?? 1}`,
    groupNumber: frame.scene ?? 1,
    imagePrompt: frame.image_prompt || "",
    imageUrl: frame.image_url || null,
    generatedAt: frame.generated_at || null,
    modelUsed: frame.model_used || null,
    aspectRatio: "16:9",
    camera: frame.camera || "MS",
    characters: frame.characters || [],
    props: frame.props || [],
    location: frame.location || "",
    caption: frame.caption,
    beat: frame.beat,
    notes: frame.notes,
    dialogue: frame.dialogue ?? "",
  }));
}

function normalizeComic(pkg: ComicPackage): TimelineCard[] {
  const pages = pkg.pages || [];
  const cards: TimelineCard[] = [];

  pages.forEach((page: RawComicPage, pi: number) => {
    const panels = page.panels || [];
    panels.forEach((panel: RawComicPanel, ni: number) => {
      cards.push({
        id: `page-${pi}-panel-${ni}`,
        itemPath: `pages.${pi}.panels.${ni}`,
        label: `P${page.page_number ?? pi + 1} Panel ${panel.panel_number ?? ni + 1}`,
        groupLabel: `Page ${page.page_number ?? pi + 1}`,
        groupNumber: page.page_number ?? pi + 1,
        imagePrompt: panel.image_prompt || "",
        imageUrl: panel.image_url || null,
        generatedAt: panel.generated_at || null,
        modelUsed: panel.model_used || null,
        aspectRatio: "3:4",
        camera: panel.camera || "MS",
        characters: panel.characters || [],
        props: panel.props || [],
        location: panel.location || "",
        dialogue: panel.dialogue,
        beat: panel.beat,
      });
    });
  });

  return cards;
}

function normalizeVideo(pkg: VideoPackage): TimelineCard[] {
  const scenes = pkg.scenes || [];
  const cards: TimelineCard[] = [];

  scenes.forEach((scene: RawVideoScene, si: number) => {
    const frames = scene.frames || [];
    frames.forEach((frame: RawVideoFrame, fi: number) => {
      cards.push({
        id: `scene-${si}-frame-${fi}`,
        itemPath: `scenes.${si}.frames.${fi}`,
        label: `S${scene.scene_number ?? si + 1} F${frame.frame_number ?? fi + 1}`,
        groupLabel: `Scene ${scene.scene_number ?? si + 1}${scene.title ? `: ${scene.title}` : ""}`,
        groupNumber: scene.scene_number ?? si + 1,
        imagePrompt: frame.image_prompt || "",
        imageUrl: frame.image_url || null,
        generatedAt: frame.generated_at || null,
        modelUsed: frame.model_used || null,
        aspectRatio: "16:9",
        camera: frame.camera || "MS",
        characters: frame.characters || [],
        props: frame.props || [],
        location: frame.location || "",
        videoUrl: frame.video_url || null,
        videoPrompt: frame.video_prompt,
        dialoguePrompt: frame.dialogue_prompt,
        soundPrompt: frame.sound_prompt,
        duration: frame.duration,
      });
    });
  });

  return cards;
}
