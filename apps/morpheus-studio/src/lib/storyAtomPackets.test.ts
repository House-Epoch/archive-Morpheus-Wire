import { describe, expect, it } from 'vitest';

import {
  formatPacketValue,
  humanizePacketKey,
  isOutlinePackageAvailable,
  isScriptsPackageAvailable,
  outlineEventTitle,
  packetRecordEntries,
  packetRecordTitle,
  scriptsContainerTitle,
  scriptsFrameTitle,
} from './storyAtomPackets';

describe('storyAtomPackets', () => {
  it('treats only available packets as present', () => {
    expect(isOutlinePackageAvailable(null)).toBe(false);
    expect(isOutlinePackageAvailable({ available: false })).toBe(false);
    expect(isOutlinePackageAvailable({ available: true })).toBe(true);
    expect(isScriptsPackageAvailable({ available: true, containers: [] })).toBe(true);
  });

  it('formats packet keys and values without rewriting them', () => {
    expect(humanizePacketKey('turns_on')).toBe('Turns On');
    expect(humanizePacketKey('wardrobe.coat')).toBe('Wardrobe Coat');
    expect(formatPacketValue('Mei keeps the ledger.')).toBe('Mei keeps the ledger.');
    expect(formatPacketValue(['red', 'gold'])).toBe('red · gold');
    expect(formatPacketValue({ nested: true })).toBe('');
  });

  it('reads authored title fields from packet rows', () => {
    expect(packetRecordTitle({ cid: 'cast_mei', strings: { name: 'Mei' } })).toBe('Mei');
    expect(packetRecordEntries({ strings: { speaker: 'Mei', text: 'Hold.' } })).toEqual([
      ['speaker', 'Mei'],
      ['text', 'Hold.'],
    ]);
    expect(outlineEventTitle({
      cid: 'chr_0001',
      chr: { strings: { lane: 'Mei', line: 'Keeps the ledger.' } },
    })).toBe('Mei: Keeps the ledger.');
    expect(scriptsContainerTitle({
      cid: 'scene_0001',
      kind: 'scene',
      strings: { number: 1, title: 'The bell' },
    })).toBe('scene 1 · The bell');
    expect(scriptsFrameTitle({
      cid: 'frame_scene_0001_0001',
      kind: 'frame',
      picture: { strings: { delivery_order: 1, shot: 'close' } },
    })).toBe('frame 1 · close');
  });
});
