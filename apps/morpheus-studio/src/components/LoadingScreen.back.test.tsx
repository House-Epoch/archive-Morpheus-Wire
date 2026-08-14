// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LoadingScreen } from './LoadingScreen';

afterEach(cleanup);

describe('LoadingScreen Back', () => {
  it('does not invent a history.back() destination', () => {
    const back = vi.spyOn(window.history, 'back');
    render(<LoadingScreen statusNote={{ title: 'Opening a project' }} />);

    expect(screen.queryByRole('button', { name: 'Back' })).toBeNull();
    expect(back).not.toHaveBeenCalled();
    back.mockRestore();
  });

  it('calls the caller’s onBack instead of popping history', () => {
    const onBack = vi.fn();
    const back = vi.spyOn(window.history, 'back');
    render(
      <LoadingScreen
        statusNote={{ title: 'Opening a project' }}
        onBack={onBack}
        backLabel="Back to projects"
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Back to projects' }));
    expect(onBack).toHaveBeenCalledTimes(1);
    expect(back).not.toHaveBeenCalled();
    back.mockRestore();
  });
});
