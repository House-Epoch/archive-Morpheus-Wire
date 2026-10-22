import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, afterEach, expect, it } from 'vitest';
import { useMorpheusStore } from '../../store';
import { Showcase } from './NativeShowcase';
beforeEach(() => { cleanup(); useMorpheusStore.setState({ currentProject: null }); });
afterEach(cleanup);
it('offers only the two locked views and lets the user return to the graph', () => {
  render(<Showcase />);
  expect(screen.getAllByRole('tab')).toHaveLength(2);
  fireEvent.click(screen.getByRole('tab', {name: 'Video'}));
  expect(screen.getByRole('tab', {name: 'Video'}).getAttribute('aria-selected')).toBe('true');
  fireEvent.click(screen.getByRole('tab', {name: 'Graph Navigator'}));
  expect(screen.getByRole('tab', {name: 'Graph Navigator'}).getAttribute('aria-selected')).toBe('true');
});
