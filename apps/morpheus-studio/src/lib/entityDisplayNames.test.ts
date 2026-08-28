import { describe, expect, it } from 'vitest';

import { displayName, displayState, humanizeEntityTags, prettifyId } from './entityDisplayNames';

// The Script tab reads outline items straight off the graph, where cast,
// locations and props are referenced by id. Live on app.morpheuswire.io it
// printed those ids as-is, so every shot card was captioned with database
// keys: "loc_high_forest", "cast_lyra · state_lyra_festival_dance".

describe('prettifyId', () => {
  it('drops the kind prefix and the underscores', () => {
    expect(prettifyId('loc_high_forest')).toBe('High forest');
    expect(prettifyId('subloc_dance_terrace')).toBe('Dance terrace');
    expect(prettifyId('cast_lyra')).toBe('Lyra');
  });

  it('leaves an id with no prefix alone apart from the underscores', () => {
    expect(prettifyId('signal_relay')).toBe('Signal relay');
  });

  it('returns the original when stripping would leave nothing', () => {
    expect(prettifyId('cast_')).toBe('cast_');
    expect(prettifyId('')).toBe('');
  });
});

describe('displayName', () => {
  it('prefers the name the user actually gave the entity', () => {
    expect(displayName('cast_lyra', { cast_lyra: 'Lyra Alsire' })).toBe('Lyra Alsire');
  });

  it('falls back to a readable id when the entity is not loaded yet', () => {
    // Entities arrive after the outline does, so the Script tab renders
    // before the names exist. A readable id beats a raw one.
    expect(displayName('loc_high_forest', {})).toBe('High forest');
    expect(displayName('loc_high_forest')).toBe('High forest');
  });

  it('is empty for an empty id rather than printing punctuation', () => {
    expect(displayName('  ')).toBe('');
  });
});

describe('humanizeEntityTags', () => {
  it('replaces entity ids embedded in visible prose with their names', () => {
    expect(
      humanizeEntityTags(
        'cast_sinatra faces xtr_publisher beside prop_low_table in loc_hotel_suite.',
        {
          cast_sinatra: 'Sinatra',
          xtr_publisher: 'Publisher',
          prop_low_table: 'Low Table',
          loc_hotel_suite: 'Hotel Suite',
        },
      ),
    ).toBe('Sinatra faces Publisher beside Low Table in Hotel Suite.');
  });

  it('uses a readable fallback before entity names load', () => {
    expect(humanizeEntityTags('cast_lyra holds prop_ledger.')).toBe('Lyra holds Ledger.');
  });
});

describe('displayState', () => {
  it('names the entity and its state without repeating the entity', () => {
    expect(
      displayState('cast_lyra', 'state_lyra_festival_dance', { cast_lyra: 'Lyra Alsire' }),
    ).toBe('Lyra Alsire · festival dance');
  });

  it('works with no names loaded', () => {
    expect(displayState('cast_kirya', 'state_kirya_festival')).toBe('Kirya · festival');
  });

  it('falls back to the entity alone when the state adds nothing', () => {
    expect(displayState('cast_lyra', 'state_lyra', { cast_lyra: 'Lyra' })).toBe('Lyra');
    expect(displayState('cast_lyra', '', { cast_lyra: 'Lyra' })).toBe('Lyra');
  });

  it('keeps the state when there is no entity to name it against', () => {
    expect(displayState('', 'state_festival_dance')).toBe('Festival dance');
  });
});
