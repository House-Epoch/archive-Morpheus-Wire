import { worldGlbFilename } from '/world-glb-export.js';

const EXAMPLE_SOURCE = [
  'W seed=73 u=m tod=dusk',
  'P hs lab @0,0,0 s=10,8,4 label="Research Laboratory"',
  'P pl tower @8,0,1 s=0.5,0.5,9 label="Communications Tower"',
  'P tk truck @-7,0,4 r=-25 label="Utility Truck"',
  'P ya yard @4,0,-6 s=8,6,0.05 label="Equipment Yard"',
  'P fn fence @0,0,0 ~(@-5,0,-10 @7,0,-10 @7,0,-2 @-5,0,-2 @-5,0,-10) label="Yard Fence"',
  'P tr trees @10,0,-4 n=6 label="Desert Tree"',
  'C ada @-1,0,-5 label="Dr Ada Reyes"',
  'C omar @1,0,-5 label="Omar Chen"',
  'A @t=0 ada face=omar ; omar pose=idle',
  'K @t=0 orbit(lab,a=35)',
  'K @t=0 close(ada)',
  'K @t=0 wide(lab)',
].join('\n');

const elements = {
  prompt: document.querySelector('#scene-prompt'),
  promptCount: document.querySelector('#prompt-count'),
  source: document.querySelector('#spatiallang-source'),
  generate: document.querySelector('#generate-button'),
  compile: document.querySelector('#compile-button'),
  reset: document.querySelector('#reset-button'),
  exportGlb: document.querySelector('#export-glb-button'),
  exportGlbStatus: document.querySelector('#export-glb-status'),
  agentChip: document.querySelector('#agent-chip'),
  agentLabel: document.querySelector('#agent-label'),
  sourceState: document.querySelector('#source-state'),
  compileState: document.querySelector('#compile-state'),
  resultTitle: document.querySelector('#result-title'),
  resultSummary: document.querySelector('#result-summary'),
  diagnostics: document.querySelector('#diagnostics'),
  usage: document.querySelector('#usage-line'),
  sceneName: document.querySelector('#scene-name'),
  fallback: document.querySelector('#fallback-panel'),
  objectCard: document.querySelector('#object-card'),
  objectLabel: document.querySelector('#object-label'),
  objectSemantic: document.querySelector('#object-semantic'),
  objectMeasurement: document.querySelector('#object-measurement'),
  statObjects: document.querySelector('#stat-objects'),
  statCalls: document.querySelector('#stat-calls'),
  statTriangles: document.querySelector('#stat-triangles'),
  statMemory: document.querySelector('#stat-memory'),
  statVisible: document.querySelector('#stat-visible'),
  statScale: document.querySelector('#stat-scale'),
  layoutMode: document.querySelector('#layout-mode'),
  objectDescription: document.querySelector('#object-description'),
  shotLabel: document.querySelector('#shot-label'),
  shotPrev: document.querySelector('#shot-prev'),
  shotNext: document.querySelector('#shot-next'),
  shotFit: document.querySelector('#shot-fit'),
  navigationToggle: document.querySelector('#navigation-toggle'),
  navigationStatus: document.querySelector('#navigation-status'),
  storyboardGallery: document.querySelector('#storyboard-gallery'),
  storyboardSummary: document.querySelector('#storyboard-summary'),
  openLiveWorld: document.querySelector('#open-live-world'),
  closeLiveWorld: document.querySelector('#close-live-world'),
  liveWorldDialog: document.querySelector('#live-world-dialog'),
  liveViewerPanel: document.querySelector('#live-viewer-panel'),
  liveViewerHost: document.querySelector('#live-viewer-host'),
};

let requestToken = '';
let busy = false;
let hasCompiledScene = false;
let currentScene = null;
let renderer = null;
let storyboardObjectUrls = [];

function syncNavigationUi(mode = 'orbit') {
  const walking = mode === 'first-person';
  const action = walking ? 'orbit' : 'walk';
  if (!elements.navigationToggle) return;
  elements.navigationToggle.textContent = walking ? 'Orbit' : 'Walk';
  elements.navigationToggle.setAttribute('aria-pressed', String(walking));
  elements.navigationToggle.setAttribute('aria-label', 'Switch to ' + action + ' navigation');
  elements.navigationToggle.title = 'Switch to ' + action + ' navigation';
  if (elements.navigationStatus) {
    elements.navigationStatus.textContent = walking
      ? 'Walk navigation active. Use W, A, S, and D to move.'
      : 'Orbit navigation active. Drag to orbit and scroll to zoom.';
  }
}

const rendererCallbacks = {
    onCapability(available) {
      elements.fallback.hidden = available;
    },
    onStats(stats) {
      elements.statObjects.textContent = stats.objects.toLocaleString();
      elements.statCalls.textContent = stats.calls.toLocaleString();
      elements.statTriangles.textContent = stats.triangles.toLocaleString();
      elements.statMemory.textContent = stats.memory;
      if (elements.statScale) {
        const width = Number(stats.sceneWidthM || 0);
        const depth = Number(stats.sceneDepthM || 0);
        elements.statScale.textContent = width > 0 || depth > 0
          ? `1 m grid · ${width.toFixed(1)} × ${depth.toFixed(1)} m`
          : stats.scale || '1 m grid';
      }
      if (elements.statVisible) {
        elements.statVisible.textContent = String(stats.visibleLabels ?? 0);
      }
      if (elements.layoutMode) {
        elements.layoutMode.textContent = stats.layoutMode === 'rail' ? 'rail labels' : 'direct labels';
      }
    },
    onSelect(primitive) {
      elements.objectCard.hidden = !primitive;
      if (!primitive) return;
      elements.objectLabel.textContent = primitive.label || primitive.id;
      if (elements.objectDescription) {
        elements.objectDescription.textContent = primitive.description || '';
        elements.objectDescription.hidden = !primitive.description;
      }
      elements.objectSemantic.textContent = primitive.semanticId;
      if (elements.objectMeasurement) {
        const metric = primitive.measurement;
        if (!metric) {
          elements.objectMeasurement.textContent = '';
          elements.objectMeasurement.hidden = true;
        } else {
          const [x, y, z] = metric.position;
          elements.objectMeasurement.textContent =
            `${metric.widthM.toFixed(2)} W × ${metric.depthM.toFixed(2)} D × ${metric.heightM.toFixed(2)} H m` +
            ` · base (${x.toFixed(2)}, ${y.toFixed(2)}, ${z.toFixed(2)}) m` +
            ` · ${metric.footprintAreaM2.toFixed(2)} m²`;
          elements.objectMeasurement.hidden = false;
        }
      }
    },
    onLabelAudit(audit) {
      if (elements.statVisible) elements.statVisible.textContent = String(audit.visible);
      if (elements.layoutMode) {
        elements.layoutMode.textContent = audit.mode === 'rail' ? 'rail labels' : 'direct labels';
      }
    },
    onShots({ count, index, shot }) {
      if (!elements.shotLabel) return;
      if (!count) {
        elements.shotLabel.textContent = 'No K shots';
        return;
      }
      const op = shot?.operation || 'shot';
      const target = shot?.target || '';
      const macro = shot?.macro ? ' · ' + shot.macro : '';
      elements.shotLabel.textContent = `${index + 1}/${count} ${op}${target ? '(' + target + ')' : ''}${macro}`;
    },
    onNavigationMode(mode) {
      syncNavigationUi(mode);
    },
  };

async function ensureLiveRenderer() {
  if (renderer) return renderer;
  elements.liveViewerHost.append(elements.liveViewerPanel);
  elements.liveViewerPanel.hidden = false;
  const { SpatialLangRenderer } = await import('/renderer.js');
  renderer = new SpatialLangRenderer(
    document.querySelector('#world-canvas'),
    document.querySelector('#label-canvas'),
    rendererCallbacks,
  );
  if (currentScene) renderer.loadScene(currentScene);
  return renderer;
}

function disposeLiveRenderer() {
  renderer?.dispose();
  renderer = null;
  elements.liveViewerPanel.hidden = true;
}

async function openLiveWorld() {
  if (!currentScene) return;
  elements.liveWorldDialog.showModal();
  await ensureLiveRenderer();
}

elements.openLiveWorld?.addEventListener('click', openLiveWorld);
elements.closeLiveWorld?.addEventListener('click', () => elements.liveWorldDialog.close());
elements.liveWorldDialog?.addEventListener('close', disposeLiveRenderer);
elements.shotPrev?.addEventListener('click', () => renderer?.prevShot());
elements.shotNext?.addEventListener('click', () => renderer?.nextShot());
elements.shotFit?.addEventListener('click', () => {
  renderer?.fitCamera();
  renderer?.markOverlayDirty();
  renderer?.render();
});
elements.navigationToggle?.addEventListener('click', () => {
  if (renderer) syncNavigationUi(renderer.toggleNavigationMode());
});

function updatePromptCount() {
  elements.promptCount.textContent = elements.prompt.value.length.toLocaleString() + ' / 8,000';
}

function setBusy(active, label) {
  busy = active;
  elements.generate.disabled = active;
  elements.compile.disabled = active;
  elements.reset.disabled = active;
  elements.exportGlb.disabled = active || !hasCompiledScene;
  if (active) {
    elements.compileState.dataset.state = 'working';
    elements.compileState.textContent = label;
  }
}

function setResultState(state, label) {
  elements.compileState.dataset.state = state;
  elements.compileState.textContent = label;
}

function showDiagnostics(items, isError = false) {
  elements.diagnostics.replaceChildren();
  for (const item of items) {
    const row = document.createElement('li');
    row.className = isError || item.severity === 'error' ? 'error' : '';
    row.textContent = item.code ? item.code + ' — ' + item.message : String(item);
    elements.diagnostics.append(row);
  }
}

function renderStoryboard(storyboard) {
  for (const url of storyboardObjectUrls) URL.revokeObjectURL(url);
  storyboardObjectUrls = [];
  elements.storyboardGallery.replaceChildren();
  const frames = storyboard?.frames ?? [];
  frames.forEach((frame, index) => {
    const figure = document.createElement('figure');
    figure.className = 'storyboard-card';
    figure.dataset.operation = frame.operation ?? 'wide';
    const image = document.createElement('img');
    image.loading = index < 2 ? 'eager' : 'lazy';
    image.decoding = 'async';
    const binary = atob(frame.pngBase64);
    const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
    const imageUrl = URL.createObjectURL(new Blob([bytes], { type: 'image/png' }));
    storyboardObjectUrls.push(imageUrl);
    image.src = imageUrl;
    const target = frame.target || 'world';
    const viewKind = ['close', 'cut'].includes(frame.operation) ? 'Interior' : 'Exterior';
    image.alt = `${viewKind} ${frame.operation || 'camera'} view of ${target}`;
    image.width = frame.width;
    image.height = frame.height;
    const caption = document.createElement('figcaption');
    const heading = document.createElement('strong');
    heading.textContent = `${String(index + 1).padStart(2, '0')} - ${target}`;
    const detail = document.createElement('span');
    detail.textContent = `${viewKind} - ${frame.operation || 'view'} - ${frame.visiblePrimitiveCount ?? 0} visible parts`;
    caption.append(heading, detail);
    figure.append(image, caption);
    elements.storyboardGallery.append(figure);
  });
  elements.storyboardGallery.setAttribute('aria-busy', 'false');
  elements.storyboardSummary.textContent = frames.length
    ? `${frames.length} deterministic views - exterior angles, floor cutaways, and key interiors`
    : 'No camera renders were produced for this scene.';
}

function displayScene(payload, title, summary) {
  currentScene = payload.scene;
  if (renderer) renderer.loadScene(currentScene);
  renderStoryboard(payload.storyboard);
  hasCompiledScene = Boolean(currentScene?.primitives?.length);
  elements.openLiveWorld.disabled = !hasCompiledScene;
  elements.exportGlb.disabled = busy || !hasCompiledScene;
  elements.exportGlb.dataset.state = hasCompiledScene ? 'ready' : 'unavailable';
  elements.exportGlbStatus.textContent = hasCompiledScene
    ? 'PNG tour ready. GLB export opens the live renderer only for the export operation.'
    : 'No compiled world is available to export.';
  syncNavigationUi(renderer?.getNavigationMode?.() ?? 'orbit');
  elements.resultTitle.textContent = title;
  elements.resultSummary.textContent = summary;
  elements.sceneName.textContent = title;
  showDiagnostics(payload.diagnostics ?? []);
  setResultState('success', 'Validated');
}

function clearPreview(title, summary) {
  renderer?.clearScene();
  currentScene = null;
  hasCompiledScene = false;
  elements.openLiveWorld.disabled = true;
  for (const url of storyboardObjectUrls) URL.revokeObjectURL(url);
  storyboardObjectUrls = [];
  elements.storyboardGallery.replaceChildren();
  elements.storyboardGallery.setAttribute('aria-busy', 'false');
  elements.storyboardSummary.textContent = 'Camera tour unavailable until the source validates.';
  elements.exportGlb.disabled = true;
  elements.exportGlb.dataset.state = 'unavailable';
  elements.exportGlbStatus.textContent = 'Compile a world to export its complete non-cast geometry.';
  syncNavigationUi('orbit');
  elements.sceneName.textContent = title;
  elements.objectCard.hidden = true;
  if (elements.shotLabel) elements.shotLabel.textContent = 'No K shots';
  elements.resultTitle.textContent = title;
  elements.resultSummary.textContent = summary;
}

function formatExportBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function downloadArrayBuffer(arrayBuffer, filename) {
  const blob = new Blob([arrayBuffer], { type: 'model/gltf-binary' });
  const href = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = href;
  link.download = filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(href), 1000);
}

async function exportWorldGlb() {
  if (busy || !hasCompiledScene) return;
  const previousState = elements.compileState.dataset.state;
  const previousLabel = elements.compileState.textContent;
  const defaultButtonLabel = 'Export World GLB (No Cast)';
  setBusy(true, 'Exporting GLB');
  elements.exportGlb.dataset.state = 'working';
  elements.exportGlb.textContent = 'Building GLB…';
  elements.exportGlbStatus.textContent = 'Rebuilding the complete world without cast or viewport-only helpers…';
  try {
    const liveRenderer = await ensureLiveRenderer();
    const result = await liveRenderer.exportWorldGlb();
    const filename = worldGlbFilename(elements.sceneName.textContent);
    downloadArrayBuffer(result.arrayBuffer, filename);
    elements.exportGlb.dataset.state = 'success';
    elements.exportGlbStatus.textContent =
      `Exported ${filename} · ${formatExportBytes(result.byteLength)} · ` +
      `${result.exportedPrimitiveCount.toLocaleString()} world primitives · ` +
      `${result.excludedCastPrimitiveCount.toLocaleString()} cast primitives omitted.`;
  } catch (error) {
    elements.exportGlb.dataset.state = 'error';
    elements.exportGlbStatus.textContent = error?.message || 'World GLB export failed.';
  } finally {
    if (!elements.liveWorldDialog.open) disposeLiveRenderer();
    elements.exportGlb.textContent = defaultButtonLabel;
    setBusy(false);
    setResultState(previousState, previousLabel);
  }
}

async function api(path, body) {
  const response = await fetch(path, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-SpatialLang-Token': requestToken,
    },
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(payload?.error?.message || 'Request failed');
    error.code = payload?.error?.code || 'REQUEST_FAILED';
    error.payload = payload;
    throw error;
  }
  return payload;
}

function errorMessage(error) {
  const repairLine = error.payload?.error?.repairLine;
  return error.message + (repairLine ? ' · ' + repairLine : '');
}

async function compileCurrent({ initial = false } = {}) {
  if (busy) return;
  setBusy(true, 'Compiling');
  elements.usage.textContent = '';
  try {
    const payload = await api('/api/compile', {
      source: elements.source.value,
      storyboard: true,
      width: 640,
      height: 360,
      maxShots: 20,
    });
    elements.source.value = payload.canonicalSource ?? elements.source.value;
    displayScene(
      payload,
      initial ? 'Reference scene' : 'Compiled scene',
      initial
        ? 'A deterministic labeled example compiled without an LLM request.'
        : 'The edited SpatialLang source passed registry, reference, label, and semantic validation.',
    );
    elements.sourceState.textContent = initial ? 'example' : 'canonical';
  } catch (error) {
    clearPreview('Compilation failed', error.message);
    setResultState('error', 'Rejected');
    showDiagnostics([{ code: error.code, message: errorMessage(error) }], true);
  } finally {
    setBusy(false);
  }
}

async function generateWorld() {
  if (busy) return;
  setBusy(true, 'Grok is planning');
  elements.usage.textContent = '';
  elements.resultTitle.textContent = 'Planning scene…';
  elements.resultSummary.textContent = 'Grok 4.3 is translating the brief into the pinned SpatialLang 3.8 ASCII registry.';
  showDiagnostics([]);
  try {
    const payload = await api('/api/agent/generate', { prompt: elements.prompt.value });
    elements.source.value = payload.canonicalSource ?? payload.agent.source;
    elements.sourceState.textContent = 'grok 4.3';
    displayScene(payload, payload.agent.title, payload.agent.summary);
    const warnings = payload.agent.warnings.map((message) => ({ code: 'AGENT', message, severity: 'warning' }));
    showDiagnostics([...(payload.diagnostics ?? []), ...warnings]);
    if (payload.agent.usage) {
      const usage = payload.agent.usage;
      const tokenText = usage.totalTokens === null ? 'usage unavailable' : usage.totalTokens.toLocaleString() + ' total tokens';
      const retention = payload.agent.zeroDataRetention ? 'zero-data-retention active' : 'store:false request';
      const attempts = payload.agent.generationAttempts > 1 ? ' · ' + payload.agent.generationAttempts + ' attempts' : '';
      elements.usage.textContent = payload.agent.model + ' · ' + tokenText + attempts + ' · ' + retention;
    }
  } catch (error) {
    if (error.payload?.agent?.source) {
      elements.source.value = error.payload.agent.source;
      elements.sourceState.textContent = 'needs repair';
    }
    clearPreview('Generation failed', error.message);
    setResultState('error', 'Agent error');
    showDiagnostics([{ code: error.code, message: errorMessage(error) }], true);
  } finally {
    setBusy(false);
  }
}

async function initialize() {
  elements.source.value = EXAMPLE_SOURCE;
  updatePromptCount();
  try {
    const response = await fetch('/api/status');
    const status = await response.json();
    requestToken = status.requestToken;
    elements.agentChip.dataset.state = status.agentConfigured ? 'online' : 'offline';
    elements.agentLabel.textContent = status.agentConfigured ? status.model + ' ready' : 'Agent key unavailable';
    await compileCurrent({ initial: true });
  } catch {
    elements.agentChip.dataset.state = 'offline';
    elements.agentLabel.textContent = 'Server unavailable';
    setResultState('error', 'Offline');
  }
}

elements.prompt.addEventListener('input', updatePromptCount);
elements.generate.addEventListener('click', generateWorld);
elements.compile.addEventListener('click', () => compileCurrent());
elements.exportGlb.addEventListener('click', exportWorldGlb);
elements.reset.addEventListener('click', () => {
  if (busy) return;
  elements.source.value = EXAMPLE_SOURCE;
  elements.sourceState.textContent = 'example';
  compileCurrent({ initial: true });
});

initialize();
