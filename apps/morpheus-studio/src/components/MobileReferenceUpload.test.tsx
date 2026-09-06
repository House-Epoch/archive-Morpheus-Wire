// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { MobileReferenceUpload } from './MobileReferenceUpload';
import API from '../services/api';
import { useMorpheusStore } from '../store';
import type { Entity, Project } from '../types';

vi.mock('../lib/prepareImageUpload', () => ({ prepareImageUpload: vi.fn(async file => file) }));
const original = useMorpheusStore.getState();
const entity = { id: 'boat', name: 'Blue boat', type: 'prop', status: 'pending' } as Entity;
beforeEach(() => {
  useMorpheusStore.setState(original, true);
  useMorpheusStore.setState({ currentProject: { id: 'project', status: 'entity_review' } as Project, entities: [entity] });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); useMorpheusStore.setState(original, true); });

it('requires an image and locks the spending gate until one exact base upload is saved', async () => {
  let finish!: (value: {imageUrl: string}) => void;
  const upload = vi.spyOn(API.entities, 'uploadImage').mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const close = vi.fn();
  render(<MobileReferenceUpload projectId="project" entities={[entity]} onClose={close} />);
  const save = screen.getByRole('button', { name: 'Save reference' }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  const file = new File(['image'], 'boat.png', { type: 'image/png' });
  fireEvent.change(screen.getByLabelText('Reference image'), { target: { files: [file] } });
  fireEvent.click(save); fireEvent.click(save);
  await waitFor(() => expect(upload).toHaveBeenCalledTimes(1));
  expect(upload).toHaveBeenCalledWith('project', 'boat', file);
  expect(useMorpheusStore.getState().referenceUploads).toHaveLength(1);
  expect(close).not.toHaveBeenCalled();
  finish({imageUrl: 'https://example.test/durable-boat.png'});
  await waitFor(() => expect(close).toHaveBeenCalledOnce());
  expect(useMorpheusStore.getState().referenceUploads).toHaveLength(0);
  expect(useMorpheusStore.getState().entities[0].imageUrl).toBe('https://example.test/durable-boat.png');
});

it('does not present failed uploads as saved references', async () => {
  vi.spyOn(API.entities, 'uploadImage').mockRejectedValue(new Error('Cloud upload unavailable'));
  const close = vi.fn();
  render(<MobileReferenceUpload projectId="project" entities={[entity]} onClose={close} />);
  fireEvent.change(screen.getByLabelText('Reference image'), { target: { files: [new File(['x'], 'boat.png')] } });
  fireEvent.click(screen.getByRole('button', {name: 'Save reference'}));
  await screen.findByText('Cloud upload unavailable');
  expect(close).not.toHaveBeenCalled();
  expect(useMorpheusStore.getState().entities[0].imageUrl).toBeUndefined();
  expect(useMorpheusStore.getState().referenceUploads).toHaveLength(0);
});

it('does not upload into a project that is no longer selected', async () => {
  const upload = vi.spyOn(API.entities, 'uploadImage');
  render(<MobileReferenceUpload projectId="project" entities={[entity]} onClose={vi.fn()} />);
  fireEvent.change(screen.getByLabelText('Reference image'), { target: { files: [new File(['x'], 'boat.png')] } });
  useMorpheusStore.setState({ currentProject: { id: 'other' } as Project });
  fireEvent.click(screen.getByRole('button', { name: 'Save reference' }));
  expect(upload).not.toHaveBeenCalled();
});
