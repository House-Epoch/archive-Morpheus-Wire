/**
 * Shared prompt inference utilities.
 * Consumed by board-prompt-builder.ts and image-generator.ts.
 */

/** Infer mood label from beat/action text. */
export function inferMood(text: string): string {
  const lower = text.toLowerCase();
  const MOOD_MAP: Array<[string, string]> = [
    ['joyful', 'joyful'], ['happy', 'joyful'], ['laugh', 'joyful'], ['cheerful', 'joyful'],
    ['bustling', 'joyful'], ['lively', 'joyful'], ['fun', 'joyful'], ['celebrate', 'joyful'],
    ['tense', 'tense'], ['nervous', 'tense'], ['anxious', 'tense'],
    ['grim', 'grim'], ['dark', 'grim'], ['bleak', 'grim'],
    ['calm', 'calm'], ['quiet', 'calm'], ['peaceful', 'calm'], ['serene', 'calm'],
    ['mysterious', 'mysterious'], ['eerie', 'mysterious'], ['strange', 'mysterious'],
    ['melancholic', 'melancholic'], ['sad', 'melancholic'], ['grief', 'melancholic'],
    ['epic', 'epic'], ['grand', 'epic'], ['monumental', 'epic'],
  ];
  for (const [keyword, mood] of MOOD_MAP) {
    if (lower.includes(keyword)) return mood;
  }
  return 'dramatic';
}

/** Infer shot type from character count and dialogue presence. */
export function inferShotType(numChars: number, hasDialogue: boolean): string {
  if (numChars === 0) return 'wide establishing shot';
  if (hasDialogue && numChars <= 2) return 'medium close-up shot';
  if (numChars > 3) return 'wide shot showing group';
  return 'medium shot';
}
