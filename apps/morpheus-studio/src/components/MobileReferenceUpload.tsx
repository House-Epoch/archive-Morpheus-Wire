import { useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import API from '../services/api';
import { prepareImageUpload } from '../lib/prepareImageUpload';
import { useOverlayLock } from '../hooks/useOverlayLock';
import { useMorpheusStore } from '../store';
import type { Entity } from '../types';

export function MobileReferenceUpload({ projectId, entities, onClose }: {
  projectId: string; entities: Entity[]; onClose(): void;
}) {
  useOverlayLock('mobile-reference-upload', true);
  const [target, setTarget] = useState(entities[0]?.id || '');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  const submit = async () => {
    const entity = entities.find(item => item.id === target);
    if (!file || !entity || inFlight.current) return;
    if (useMorpheusStore.getState().currentProject?.id !== projectId) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    const id = crypto.randomUUID();
    useMorpheusStore.getState().beginReferenceUpload({ id, projectId, entityId: entity.id,
      label: entity.name, stateCount: 0 });
    try {
      const image = await prepareImageUpload(file);
      const result = await API.entities.uploadImage(projectId, entity.id, image);
      if (useMorpheusStore.getState().currentProject?.id === projectId) {
        useMorpheusStore.getState().uploadEntityImage(entity.id, result.imageUrl);
        onClose();
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The reference could not be saved.');
    } finally {
      useMorpheusStore.getState().endReferenceUpload(id);
      inFlight.current = false;
      setBusy(false);
    }
  };
  return createPortal(<div className="edit-media-modal-backdrop">
    <div className="edit-media-modal" role="dialog" aria-modal="true" aria-labelledby="mobile-reference-title">
      <div className="edit-media-modal-header"><span id="mobile-reference-title">Upload references</span>
        <button type="button" className="edit-media-modal-close" disabled={busy} onClick={onClose}>Close</button></div>
      <div className="edit-media-modal-body">
        <p>Choose the identity or location this image should guide. This updates its base reference; existing state overrides stay separate.</p>
        <label>Reference role<select className="edit-media-modal-prompt" style={{ minHeight: 0, maxWidth: '100%' }} value={target} disabled={busy} onChange={event => setTarget(event.target.value)}>
          {entities.map(entity => <option key={entity.id} value={entity.id}>{entity.name} — {entity.type === 'location' ? 'location' : 'identity'} reference</option>)}
        </select></label>
        <label>Reference image<input className="edit-media-modal-prompt" style={{ minHeight: 0, maxWidth: '100%' }} type="file" accept="image/*" disabled={busy}
          onChange={event => setFile(event.target.files?.[0] || null)} /></label>
        {error ? <p role="alert">{error}</p> : null}
      </div>
      <div className="edit-media-modal-footer"><button type="button" className="edit-media-modal-cancel" disabled={busy} onClick={onClose}>Cancel</button>
        <button type="button" className="edit-media-modal-submit" disabled={busy || !file || !target}
          onClick={() => void submit()}>{busy ? 'Saving reference…' : 'Save reference'}</button></div>
    </div>
  </div>, document.body);
}
