import type { BeatType } from '../types/v2/beats.js';

export interface BeatProjectionAttachment {
  attachmentType: string;
  content?: string | null;
  signalType?: string | null;
  signalContent?: string | null;
}

export interface BeatProjectionInput {
  beatId: string;
  ordinal: number;
  beatType: BeatType | string;
  itemText: string | null;
  verbCanonical?: string | null;
  objectText?: string | null;
  shorthandLine?: string | null;
  isAttempted?: boolean | null;
  attachments?: BeatProjectionAttachment[];
}

const VERB_PHRASES: Record<string, { finite: string; base: string }> = {
  MOVE: { finite: 'moves', base: 'move' },
  TAKE: { finite: 'takes', base: 'take' },
  GIVE: { finite: 'gives', base: 'give' },
  USE: { finite: 'uses', base: 'use' },
  ATTACK: { finite: 'attacks', base: 'attack' },
  DEFEND: { finite: 'defends', base: 'defend' },
  CREATE: { finite: 'creates', base: 'create' },
  DESTROY: { finite: 'destroys', base: 'destroy' },
  OBSERVE: { finite: 'observes', base: 'observe' },
  ENTER: { finite: 'enters', base: 'enter' },
  EXIT: { finite: 'exits', base: 'exit' },
  REVEAL: { finite: 'reveals', base: 'reveal' },
  CONCEAL: { finite: 'conceals', base: 'conceal' },
  PURSUE: { finite: 'pursues', base: 'pursue' },
  FLEE: { finite: 'flees', base: 'flee' },
  TOUCH: { finite: 'touches', base: 'touch' },
  BREAK: { finite: 'breaks', base: 'break' },
  BUILD: { finite: 'builds', base: 'build' },
  SEARCH: { finite: 'searches', base: 'search' },
  WAIT: { finite: 'waits', base: 'wait' },
  EXPRESS: { finite: 'expresses', base: 'express' },
  LOSE: { finite: 'loses', base: 'lose' },
  SAY: { finite: 'says', base: 'say' },
  ASK: { finite: 'asks', base: 'ask' },
  COMMAND: { finite: 'commands', base: 'command' },
  WHISPER: { finite: 'whispers', base: 'whisper' },
  SHOUT: { finite: 'shouts', base: 'shout' },
  PLEAD: { finite: 'pleads', base: 'plead' },
  THREATEN: { finite: 'threatens', base: 'threaten' },
  CONFESS: { finite: 'confesses', base: 'confess' },
  LIE: { finite: 'lies', base: 'lie' },
  NARRATE: { finite: 'narrates', base: 'narrate' },
  DESCRIBE: { finite: 'is described as', base: 'be described as' },
  SHIFT: { finite: 'shifts to', base: 'shift to' },
  WEATHER: { finite: 'takes on', base: 'take on' },
  TIME: { finite: 'holds at', base: 'hold at' },
  ALLY: { finite: 'aligns with', base: 'align with' },
  BETRAY: { finite: 'betrays', base: 'betray' },
  LOVE: { finite: 'loves', base: 'love' },
  FEAR: { finite: 'fears', base: 'fear' },
  TRUST: { finite: 'trusts', base: 'trust' },
  DISTRUST: { finite: 'distrusts', base: 'distrust' },
  SUBMIT: { finite: 'submits to', base: 'submit to' },
  DOMINATE: { finite: 'dominates', base: 'dominate' },
  FORGIVE: { finite: 'forgives', base: 'forgive' },
  ABANDON: { finite: 'abandons', base: 'abandon' },
  FEEL: { finite: 'feels', base: 'feel' },
  REALIZE: { finite: 'realizes', base: 'realize' },
  DECIDE: { finite: 'decides', base: 'decide' },
  REMEMBER: { finite: 'remembers', base: 'remember' },
  FORGET: { finite: 'forgets', base: 'forget' },
  TRANSFORM: { finite: 'transforms into', base: 'transform into' },
  DOUBT: { finite: 'doubts', base: 'doubt' },
  RESOLVE: { finite: 'resolves', base: 'resolve' },
  ENDURE: { finite: 'endures', base: 'endure' },
};

function normalizeWhitespace(value: string | null | undefined): string {
  return (value ?? '').replace(/\[[^\]]+\]/g, '').replace(/\s+/g, ' ').trim();
}

function titleCaseSentence(value: string): string {
  if (!value) return '';
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function ensureSentenceEnding(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return '';
  if (/[.!?]$/.test(trimmed)) return trimmed;
  if (/["”]$/.test(trimmed)) {
    return /[.!?]["”]$/.test(trimmed) ? trimmed : `${trimmed.slice(0, -1)}."`;
  }
  return `${trimmed}.`;
}

function renderQuotedDialogue(content: string): string {
  const cleaned = normalizeWhitespace(content);
  if (!cleaned) return '';
  if ((cleaned.startsWith('"') && cleaned.endsWith('"')) || (cleaned.startsWith('“') && cleaned.endsWith('”'))) {
    return cleaned;
  }

  const punctuated = /[.!?]$/.test(cleaned) ? cleaned : `${cleaned}.`;
  return `"${punctuated}"`;
}

function renderPredicate(verbCanonical: string | null | undefined, objectText: string, isAttempted: boolean): string {
  const verb = normalizeWhitespace(verbCanonical).toUpperCase();
  const phrase = VERB_PHRASES[verb] ?? {
    finite: normalizeWhitespace(verbCanonical).toLowerCase() || 'acts on',
    base: normalizeWhitespace(verbCanonical).toLowerCase() || 'act on',
  };

  if (!isAttempted) {
    return objectText ? `${phrase.finite} ${objectText}` : phrase.finite;
  }

  return objectText ? `tries to ${phrase.base} ${objectText}` : `tries to ${phrase.base}`;
}

function renderSignalSentence(signalType: string | null | undefined, signalContent: string | null | undefined): string | null {
  const content = normalizeWhitespace(signalContent);
  if (!content) return null;

  const label = normalizeWhitespace(signalType).toLowerCase();
  if (label === 'sound') return ensureSentenceEnding(titleCaseSentence(`sound cue: ${content}`));
  if (label === 'visual_cue') return ensureSentenceEnding(titleCaseSentence(`visual cue: ${content}`));
  return ensureSentenceEnding(titleCaseSentence(`narration: ${content}`));
}

export function projectBeatSentence(beat: BeatProjectionInput): string {
  const subject = normalizeWhitespace(beat.itemText) || 'Someone';
  const objectText = normalizeWhitespace(beat.objectText);
  const beatType = normalizeWhitespace(beat.beatType).toLowerCase();
  const attachments = beat.attachments ?? [];

  const dialogueAttachment = attachments.find((attachment) =>
    attachment.attachmentType === 'dialogue' && normalizeWhitespace(attachment.content).length > 0,
  );
  const signalSentences = attachments
    .filter((attachment) => attachment.attachmentType === 'signal')
    .map((attachment) => renderSignalSentence(attachment.signalType, attachment.signalContent))
    .filter((value): value is string => Boolean(value));

  let baseSentence = '';

  if (beatType === 'dialogue') {
    const dialogueContent = dialogueAttachment?.content ?? objectText;
    if (normalizeWhitespace(dialogueContent)) {
      const verbPhrase = renderPredicate(beat.verbCanonical, '', false);
      baseSentence = ensureSentenceEnding(`${subject} ${verbPhrase}, ${renderQuotedDialogue(dialogueContent || '')}`);
    } else {
      baseSentence = ensureSentenceEnding(`${subject} ${renderPredicate(beat.verbCanonical, objectText, false)}`);
    }
  } else if (beatType === 'setting') {
    const predicate = renderPredicate(beat.verbCanonical, objectText, false);
    baseSentence = ensureSentenceEnding(titleCaseSentence(`${subject} ${predicate}`));
  } else if (beatType === 'state') {
    const predicate = renderPredicate(beat.verbCanonical, objectText, Boolean(beat.isAttempted));
    baseSentence = ensureSentenceEnding(`${subject} ${predicate}`);
  } else if (beatType === 'relation') {
    const predicate = renderPredicate(beat.verbCanonical, objectText, Boolean(beat.isAttempted));
    baseSentence = ensureSentenceEnding(`${subject} ${predicate}`);
  } else {
    const predicate = renderPredicate(beat.verbCanonical, objectText, Boolean(beat.isAttempted));
    baseSentence = ensureSentenceEnding(`${subject} ${predicate}`);
  }

  const extras = signalSentences.length > 0 ? ` ${signalSentences.join(' ')}` : '';
  const projected = titleCaseSentence(`${baseSentence}${extras}`.trim());

  if (projected) return projected;
  if (beat.shorthandLine) return ensureSentenceEnding(titleCaseSentence(normalizeWhitespace(beat.shorthandLine)));
  return '';
}

export function projectSceneParagraphs(beats: BeatProjectionInput[]): string[] {
  const ordered = [...beats].sort((left, right) => left.ordinal - right.ordinal);
  const paragraphs: string[] = [];
  let current: string[] = [];

  const flush = () => {
    if (current.length === 0) return;
    paragraphs.push(current.join(' ').trim());
    current = [];
  };

  for (const beat of ordered) {
    const sentence = projectBeatSentence(beat);
    if (!sentence) continue;

    const beatType = normalizeWhitespace(beat.beatType).toLowerCase();
    const hasDialogue = beatType === 'dialogue';
    const startsFreshParagraph = beatType === 'setting';

    if (startsFreshParagraph && current.length > 0) {
      flush();
    }

    current.push(sentence);

    if (startsFreshParagraph || hasDialogue || current.length >= 3) {
      flush();
    }
  }

  flush();
  return paragraphs;
}

export function projectSceneProse(beats: BeatProjectionInput[]): string {
  return projectSceneParagraphs(beats).join('\n\n');
}
