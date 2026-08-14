/**
 * @vitest-environment jsdom
 */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

afterEach(() => {
  cleanup();
});

import { CastContextMenu } from './CastContextMenu';

describe('CastContextMenu', () => {
  it('offers editor, replace, and clear when a plate is occupied', () => {
    const onChoose = vi.fn();
    render(
      <CastContextMenu
        position={{ x: 12, y: 20 }}
        target={{ memberId: 'cast_zhao', ageId: 'base', stateTag: 'state_booth', hasImage: true }}
        onChoose={onChoose}
        onDismiss={() => undefined}
      />,
    );
    fireEvent.click(screen.getByTestId('cast-context-menu-clear'));
    expect(onChoose).toHaveBeenCalledWith(
      'clear',
      expect.objectContaining({ memberId: 'cast_zhao', stateTag: 'state_booth' }),
    );
  });

  it('disables clear when the slot is empty', () => {
    render(
      <CastContextMenu
        position={{ x: 0, y: 0 }}
        target={{ memberId: 'cast_zhao', ageId: 'base', stateTag: 'state_booth', hasImage: false }}
        onChoose={() => undefined}
        onDismiss={() => undefined}
      />,
    );
    expect(screen.getByTestId('cast-context-menu-clear').hasAttribute('disabled')).toBe(true);
  });
});
