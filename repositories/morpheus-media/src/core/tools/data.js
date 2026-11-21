import { createHash } from 'node:crypto';
import { SKILLS } from '../orchestration-skills.js';

export const reference = {
  source_commit: 'live-skills',
  files: SKILLS.map(s => ({
    path: s.path,
    bytes: Buffer.byteLength(s.text),
    sha256: createHash('sha256').update(s.text).digest('hex'),
    text_sha256: createHash('sha256').update(s.text).digest('hex'),
    source_encoding: 'utf-8',
    text: s.text,
  })),
};
export const onboarding = { template: {}, contracts: {} };
export const levels = [];
