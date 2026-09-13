import { expect, test, type Page } from '@playwright/test';

async function mountNewProjectWorkspace(page: Page) {
  await page.route('**/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: `<!doctype html>
        <html>
          <head>
            <title>E2E workspace</title>
            <script type="module">
              import RefreshRuntime from '/@react-refresh';
              RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$ = () => {};
              window.$RefreshSig$ = () => (type) => type;
              window.__vite_plugin_react_preamble_installed__ = true;
            </script>
          </head>
          <body><div id="e2e-root"></div></body>
        </html>`,
    });
  });
  await page.goto('/');
  await page.unroute('**/');
  await page.evaluate(async () => {
    const ReactModule = await import('/node_modules/.vite/deps/react.js');
    const React = ReactModule.default || ReactModule;
    const ReactDOMClient = await import('/node_modules/.vite/deps/react-dom_client.js');
    const createRoot = ReactDOMClient.createRoot || ReactDOMClient.default?.createRoot;

    window.localStorage.clear();

    const { LeftPanel } = await import('/src/components/LeftPanel.tsx');
    const { DetailPanel } = await import('/src/components/DetailPanel.tsx');
    const { VideoExportWizard } = await import('/src/components/VideoExportWizard.tsx');
    const storeModuleUrl =
      performance
        .getEntriesByType('resource')
        .map((entry) => entry.name)
        .find((name) => name.includes('/src/store/index.ts')) || '/src/store/index.ts';
    const { useMorpheusStore } = await import(storeModuleUrl);
    (window as Window & { __morpheusStore?: typeof useMorpheusStore }).__morpheusStore = useMorpheusStore;

    const workspaceState = {
      activeTab: 'outline',
      currentProject: {
        id: 'proj-e2e-new-project',
        name: 'E2E New Project',
        description: 'Browser test project for cast state and script rendering.',
        status: 'entity_review',
        createdAt: new Date(),
        updatedAt: new Date(),
        creativityLevel: 'balanced',
        generationMode: 'assisted',
        progress: 50,
      },
      skeletonPlan: {
        scenes: [],
        totalScenes: 1,
        estimatedDuration: 8,
        scriptProjection: {
          scenes: [
            {
              sceneId: 'scene-platform',
              number: 1,
              title: 'Transit Platform',
              locationId: 'loc_platform',
              frames: [
                {
                  localFrame: 1,
                  frameId: 'f_001',
                  description: 'Nova checks the signal relay.',
                  locationId: 'loc_platform',
                  cast: ['Nova Vale'],
                  props: ['signal relay'],
                  dialogueLines: [
                    {
                      speaker: 'Nova',
                      line: "They're early.",
                      dialogueId: 'dlg_f_001_01',
                    },
                  ],
                },
                {
                  localFrame: 2,
                  frameId: 'f_002',
                  description: 'Orin listens from the far gate.',
                  locationId: 'loc_platform',
                  cast: ['Orin Kade'],
                  dialogueLines: [
                    {
                      speaker: 'Nova',
                      line: "They're early.",
                      dialogueId: 'dlg_f_001_01',
                    },
                  ],
                },
              ],
            },
          ],
        },
        outlineSections: [
          {
            id: 'beats',
            title: 'Beats',
            kind: 'beats',
            items: [
              {
                sceneId: 'scene-platform',
                sceneNumber: 1,
                localFrame: 1,
                frameId: 'f_001',
                shotTypeTag: 'medium',
                shotDescription: 'Nova checks the signal relay.',
                description: 'Nova checks the signal relay.',
                locationId: 'loc_platform',
                cast: ['Nova Vale'],
                props: ['signal relay'],
                dialogueLines: [
                  {
                    speaker: 'Nova',
                    line: "They're early.",
                    dialogueId: 'dlg_f_001_01',
                  },
                ],
              },
              {
                sceneId: 'scene-platform',
                sceneNumber: 1,
                localFrame: 2,
                frameId: 'f_002',
                shotTypeTag: 'reaction',
                shotDescription: 'Orin listens from the far gate.',
                description: 'Orin listens from the far gate.',
                locationId: 'loc_platform',
                cast: ['Orin Kade'],
                dialogueLines: [
                  {
                    speaker: 'Nova',
                    line: "They're early.",
                    dialogueId: 'dlg_f_001_01',
                  },
                ],
              },
            ],
          },
        ],
      },
      // The Project surface reads Story Atom events and packets. Both visual
      // frames belong to the same event and reference the same dialogue leaf.
      // Repeating that leaf across the early socket and later frames must not
      // repeat the spoken line in the reading surface.
      outlineSockets: {
        surface: 'outline', ready: true, labels: {}, unresolved: [],
        values: { 'outline.items': [{
          id: 'chr_platform', lane_seq: 1, line: 'Nova checks the signal relay.',
          participants: ['Nova Vale', 'Orin Kade'],
          dialogueLines: [{ id: 'dlg_f_001_01', speaker: 'Nova', text: "They're early." }],
        }] },
      },
      scriptsPackage: {
        available: true, format: 'storyatom.scripts_package.v1', wave: '4',
        containers: [{
          cid: 'scene-platform', kind: 'scene', strings: { title: 'Transit Platform' },
          frames: [
            { cid: 'f_001', picture: { strings: {
              evt_id: 'chr_platform', delivery_order: 1, shot: 'Medium',
              composition: 'Nova checks the signal relay.',
            } }, dialogue: [{ cid: 'dlg_f_001_01', kind: 'dlgx',
              strings: { speaker: 'Nova', text: "They're early." } }] },
            { cid: 'f_002', picture: { strings: {
              evt_id: 'chr_platform', delivery_order: 2, shot: 'Reaction',
              composition: 'Orin listens from the far gate.',
            } }, dialogue: [{ cid: 'dlg_f_001_01', kind: 'dlgx',
              strings: { speaker: 'Nova', text: "They're early." } }] },
          ],
        }],
        orphans: [],
      },
      scriptText: 'Nova checks the signal relay.',
      dialogueBlocks: [
        {
          id: 'dlg_f_001_01',
          text: "They're early.",
          character: 'Nova',
          startFrame: 1,
          endFrame: 2,
          duration: 4,
          linkedFrameIds: ['f_001', 'f_002'],
          primaryVisualFrameId: 'f_001',
          reactionFrameIds: ['f_002'],
          frameSegments: [],
        },
      ],
      storyboardFrames: [
        {
          id: 'f_001',
          sceneId: 'scene-platform',
          sequence: 1,
          description: 'Nova checks the signal relay.',
          shotType: 'Medium',
          status: 'complete',
        },
        {
          id: 'f_002',
          sceneId: 'scene-platform',
          sequence: 2,
          description: 'Orin listens from the far gate.',
          shotType: 'Reaction',
          status: 'complete',
        },
      ],
      timelineFrames: [
        {
          id: 'f_001',
          storyboardId: 'f_001',
          sceneId: 'scene-platform',
          sequence: 1,
          prompt: 'Nova checks the signal relay.',
          status: 'complete',
          duration: 4,
          dialogueId: 'dlg_f_001_01',
          dialogueIds: ['dlg_f_001_01'],
          videoUrl: '/api/projects/proj-e2e-new-project/file/video/clips/f_001.mp4',
        },
        {
          id: 'f_002',
          storyboardId: 'f_002',
          sceneId: 'scene-platform',
          sequence: 2,
          prompt: 'Orin listens from the far gate.',
          status: 'complete',
          duration: 4,
          dialogueId: 'dlg_f_001_01',
          dialogueIds: ['dlg_f_001_01'],
          videoUrl: '/api/projects/proj-e2e-new-project/file/video/clips/f_002.mp4',
        },
      ],
      reports: {
        finalExport: '/api/projects/proj-e2e-new-project/file/video/export/final.mp4',
      },
      entities: [
        {
          id: 'cast_nova',
          type: 'cast',
          name: 'Nova Vale',
          description: 'Lead engineer in storm gear.',
          storySummary: 'Crosses the platform during the breach.',
          status: 'complete',
          stateVariants: [
            {
              tag: 'rain_drenched',
              description: 'Blue coat soaked through; wet hair and reflective shoulders.',
              status: 'ready',
              imageUrl: null,
              triggerFrame: 'f002',
            },
            {
              tag: 'formal_gala',
              description: 'Formal black jacket with silver collar pin.',
              status: 'pending',
              imageUrl: null,
              triggerFrame: 'f009',
            },
          ],
        },
        {
          id: 'cast_nova:formal_gala',
          type: 'cast_variant',
          parentId: 'cast_nova',
          tag: 'formal_gala',
          name: 'Nova Vale - formal gala',
          description: 'Explicit sibling row for formal gala; should dedupe with inline variant.',
          status: 'pending',
          metadata: {
            parent_cast_id: 'cast_nova',
            parent_name: 'Nova Vale',
            state_tag: 'formal_gala',
          },
        },
        {
          id: 'cast_orin',
          type: 'cast',
          name: 'Orin Kade',
          description: 'Transit guard with gray uniform.',
          status: 'ready',
          stateVariants: [],
        },
        {
          id: 'cast_unlinked:travel_cloak',
          type: 'cast_variant',
          name: 'Unlinked Cast',
          description: 'Fallback explicit variant with parent encoded only in the id.',
          status: 'skipped',
          metadata: {
            parent_name: 'Unlinked Cast',
            state_tag: 'travel_cloak',
          },
        },
        {
          id: 'loc_platform',
          type: 'location',
          name: 'Transit Platform',
          description: 'Rain-slicked elevated platform at dusk.',
          status: 'ready',
        },
        {
          id: 'prop_signal_relay',
          type: 'prop',
          name: 'Signal Relay',
          description: 'Hand-held relay the lead inspects.',
          status: 'ready',
          // A prop's states all resolve to the SAME artifact — the renderer
          // draws one all-states grid per prop. The props tab must still show
          // exactly one card; see the props-tab test below.
          stateVariants: [
            { tag: 'powered_on', status: 'ready', imageUrl: 'https://example.test/relay_grid.png' },
            { tag: 'cracked', status: 'ready', imageUrl: 'https://example.test/relay_grid.png' },
          ],
        },
      ],
    };
    useMorpheusStore.setState(workspaceState);

    createRoot(document.getElementById('e2e-root')).render(
      React.createElement(
        'div',
        { className: 'project-workspace-shell' },
        React.createElement(
          'div',
          { className: 'project-workspace' },
          React.createElement(
            'div',
            { className: 'workspace-main' },
            React.createElement(LeftPanel),
            React.createElement(DetailPanel),
            React.createElement(VideoExportWizard),
          ),
        ),
      ),
    );
    await new Promise((resolve) => window.setTimeout(resolve, 0));
    useMorpheusStore.setState(workspaceState);
  });
  await expect(page.locator('.left-panel')).toBeVisible();
}

async function mountLandingPage(page: Page) {
  await page.route('**/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: `<!doctype html>
        <html>
          <head>
            <title>E2E landing</title>
            <script type="module">
              import RefreshRuntime from '/@react-refresh';
              RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$ = () => {};
              window.$RefreshSig$ = () => (type) => type;
              window.__vite_plugin_react_preamble_installed__ = true;
            </script>
          </head>
          <body><div id="e2e-root"></div></body>
        </html>`,
    });
  });
  await page.goto('/');
  await page.unroute('**/');
  await page.evaluate(async () => {
    const ReactModule = await import('/node_modules/.vite/deps/react.js');
    const React = ReactModule.default || ReactModule;
    const ReactDOMClient = await import('/node_modules/.vite/deps/react-dom_client.js');
    const createRoot = ReactDOMClient.createRoot || ReactDOMClient.default?.createRoot;

    await import('/src/App.css');
    const { LandingPage } = await import('/src/components/LandingPage.tsx');

    const noop = () => undefined;
    createRoot(document.getElementById('e2e-root')).render(
      React.createElement(LandingPage, {
        mode: 'lookup',
        email: '',
        busy: false,
        authEnabled: true,
        supportEmail: 'support@morpheuswire.io',
        statusMessage: null,
        protectionMessage: null,
        onEmailChange: noop,
        onLookupSubmit: (event: Event) => event.preventDefault(),
        onCredentialModeChange: noop,
        onReset: noop,
        onSignIn: noop,
        onSignUp: noop,
        onForgotPassword: noop,
        onResetPassword: noop,
      }),
    );
    await new Promise((resolve) => window.setTimeout(resolve, 0));
  });
}

async function mountHomeScreen(page: Page) {
  await page.route('**/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: `<!doctype html>
        <html>
          <head>
            <title>E2E home</title>
            <script type="module">
              import RefreshRuntime from '/@react-refresh';
              RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$ = () => {};
              window.$RefreshSig$ = () => (type) => type;
              window.__vite_plugin_react_preamble_installed__ = true;
            </script>
          </head>
          <body><div id="e2e-root"></div></body>
        </html>`,
    });
  });
  await page.goto('/');
  await page.unroute('**/');
  await page.evaluate(async () => {
    const ReactModule = await import('/node_modules/.vite/deps/react.js');
    const React = ReactModule.default || ReactModule;
    const ReactDOMClient = await import('/node_modules/.vite/deps/react-dom_client.js');
    const createRoot = ReactDOMClient.createRoot || ReactDOMClient.default?.createRoot;

    window.localStorage.clear();
    window.sessionStorage.setItem('morpheus-home-splash-seen', '1');

    await import('/src/App.css');
    const { HomeScreen } = await import('/src/components/HomeScreen.tsx');

    createRoot(document.getElementById('e2e-root')).render(React.createElement(HomeScreen));
    await new Promise((resolve) => window.setTimeout(resolve, 0));
  });
}

async function mountTimelineBar(page: Page) {
  await page.route('**/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: `<!doctype html>
        <html>
          <head>
            <title>E2E timeline</title>
            <script type="module">
              import RefreshRuntime from '/@react-refresh';
              RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$ = () => {};
              window.$RefreshSig$ = () => (type) => type;
              window.__vite_plugin_react_preamble_installed__ = true;
            </script>
          </head>
          <body><div id="e2e-root"></div></body>
        </html>`,
    });
  });
  await page.route('**/bridge/projects/proj-e2e-context-menu/frames/*/revisions', async (route) => {
    const frameId = route.request().url().match(/\/frames\/([^/]+)\/revisions/)?.[1] ?? 'unknown';
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ frame_id: frameId, revisions: [] }),
    });
  });
  await page.goto('/');
  await page.unroute('**/');
  await page.evaluate(async () => {
    const ReactModule = await import('/node_modules/.vite/deps/react.js');
    const React = ReactModule.default || ReactModule;
    const ReactDOMClient = await import('/node_modules/.vite/deps/react-dom_client.js');
    const createRoot = ReactDOMClient.createRoot || ReactDOMClient.default?.createRoot;

    window.localStorage.clear();

    await import('/src/App.css');
    const { TimelineBar } = await import('/src/components/TimelineBar.tsx');
    const storeModuleUrl =
      performance
        .getEntriesByType('resource')
        .map((entry) => entry.name)
        .find((name) => name.includes('/src/store/index.ts')) || '/src/store/index.ts';
    const { useMorpheusStore } = await import(storeModuleUrl);
    (window as Window & { __morpheusStore?: typeof useMorpheusStore }).__morpheusStore = useMorpheusStore;

    useMorpheusStore.setState({
      currentProject: {
        id: 'proj-e2e-context-menu',
        name: 'E2E Context Menu',
        description: 'Timeline context menu regression project.',
        status: 'timeline_review',
        createdAt: new Date(),
        updatedAt: new Date(),
        creativityLevel: 'balanced',
        generationMode: 'assisted',
        progress: 80,
      },
      mediaView: 'image',
      timelineToolMode: 'select',
      selectedFrameId: null,
      dialogueBlocks: [],
      selectedItems: [],
      timelineFrames: [
        {
          id: 'f_001',
          storyboardId: 'f_001',
          sceneId: 'scene-e2e',
          sequence: 1,
          prompt: 'First clip.',
          status: 'complete',
          duration: 4,
          imageUrl: '/timeline-01.jpg',
          thumbnailUrl: '/timeline-01.jpg',
          videoPath: 'video/clips/f_001.mp4',
          videoUrl: '/demo/featured/clips/silent-overview.mp4?clip=1',
        },
        {
          id: 'f_002',
          storyboardId: 'f_002',
          sceneId: 'scene-e2e',
          sequence: 2,
          prompt: 'Second clip.',
          status: 'complete',
          duration: 4,
          imageUrl: '/timeline-02.jpg',
          thumbnailUrl: '/timeline-02.jpg',
          videoPath: 'video/clips/f_002.mp4',
          videoUrl: '/demo/featured/clips/silent-overview.mp4?clip=2',
        },
      ],
    });

    createRoot(document.getElementById('e2e-root')).render(React.createElement(TimelineBar));
    await new Promise((resolve) => window.setTimeout(resolve, 0));
  });
  await expect(page.getByTestId('timeline-bar')).toBeVisible();
}

test.describe('@smoke new project workspace rendering', () => {
  test('script review avoids duplicate raw text and cast tab renders deduped state cards', async ({ page }) => {
    await mountNewProjectWorkspace(page);

    await page.evaluate(async () => {
      const store = (window as Window & {
        __morpheusStore?: { setState: (state: { activeTab: string }) => void };
      }).__morpheusStore;
      store?.setState({ activeTab: 'script' });
    });
    const script = page.getByTestId('project-script-surface');
    await expect(script).toBeVisible();
    const event = script.getByTestId('project-event');
    await expect(event).toHaveCount(1);
    await expect(event).toHaveAttribute('data-chr-event', 'chr_platform');
    await expect(event.locator('[data-dialogue-id="dlg_f_001_01"]')).toHaveCount(1);
    await expect(event.getByTestId('project-event-dialogue')).toContainText("They're early.");
    await expect(page.getByText('Nova checks the signal relay.', { exact: true })).toHaveCount(1);
    await expect(page.getByText("They're early.", { exact: true })).toHaveCount(1);
    const details = event.locator('details');
    await expect(details).not.toHaveAttribute('open');
    await expect(event.getByText('Orin listens from the far gate.', { exact: true })).toBeHidden();
    await details.locator('summary').click();
    await expect(details).toHaveAttribute('open', '');
    await expect(details.getByText('Frame 1', { exact: true })).toBeVisible();
    await expect(details.getByText('Frame 2', { exact: true })).toBeVisible();
    await expect(details.getByText('Orin listens from the far gate.', { exact: true })).toBeVisible();
    await expect(page.getByText('Show raw')).toHaveCount(0);
    await expect(page.getByText('Raw creative output')).toHaveCount(0);
    await expect(page.getByText('FADE IN:')).toHaveCount(0);
    await expect(page.getByText('ELENA VOSS')).toHaveCount(0);

    await page.evaluate(async () => {
      const store = (window as Window & {
        __morpheusStore?: { setState: (state: { activeTab: string }) => void };
      }).__morpheusStore;
      store?.setState({ activeTab: 'cast' });
    });
    await expect(page.locator('.cast-state-group')).toHaveCount(2);
    await expect(page.locator('.cast-state-card')).toHaveCount(5);
    await expect(page.locator('.cast-state-card[data-state-tag="formal_gala"]')).toHaveCount(1);
    await expect(page.locator('.cast-state-card[data-state-tag="rain_drenched"]')).toHaveCount(1);
    await expect(page.locator('.cast-state-card[data-state-tag="travel_cloak"]')).toHaveCount(1);

    await page.evaluate(async () => {
      const store = (window as Window & {
        __morpheusStore?: { setState: (state: { isExportWizardOpen: boolean }) => void };
      }).__morpheusStore;
      store?.setState({ isExportWizardOpen: true });
    });
    await expect(page.getByTestId('video-export-wizard')).toBeVisible();
    await expect(page.getByText('Final video', { exact: true })).toBeVisible();
    await expect(page.getByText('Clips (ZIP)', { exact: true })).toBeVisible();
  });

  test('props tab renders one card per prop, never one per state', async ({ page }) => {
    // A prop is ONE render and ONE artifact: the renderer draws a single
    // all-states grid per prop and stamps that same path onto every state
    // (media_runtime._render_prop_state_grid). The props tab used to push a
    // card per state on top of the prop's own card, so the two-state fixture
    // prop below rendered the identical image three times and offered two
    // upload slots that pointed at paths nothing reads. Cast keeps per-state
    // cards — cast states really are separate renders. Props do not.
    await mountNewProjectWorkspace(page);

    await page.evaluate(async () => {
      const store = (window as Window & {
        __morpheusStore?: { setState: (state: { activeTab: string }) => void };
      }).__morpheusStore;
      store?.setState({ activeTab: 'props' });
    });

    const detail = page.getByTestId('detail-panel');
    await expect(detail.getByTestId('entity-card-prop_signal_relay')).toHaveCount(1);
    // Per-state cards are keyed entity-card-{id}-{tag} and carry a variant tag.
    await expect(detail.locator('[data-testid^="entity-card-prop_signal_relay-"]')).toHaveCount(0);
    await expect(detail.locator('.entity-card[data-variant-tag]')).toHaveCount(0);
    await expect(detail.locator('.entity-grid .entity-card')).toHaveCount(1);
  });

  test('script keeps a linked line when its primaryVisualFrameId drifts off the shown frames', async ({ page }) => {
    // A linked dialogue leaf belongs to the Story Atom event shared by both
    // shown frames. Stale legacy primary/start-frame hints must not hide it or
    // duplicate it onto the reaction frame. Drop the early socket too, so this
    // checks the later packet's linked line rather than a socket fallback.
    await mountNewProjectWorkspace(page);

    await page.evaluate(async () => {
      const store = (window as Window & {
        __morpheusStore?: { setState: (state: { activeTab: string; outlineSockets: null; dialogueBlocks: unknown[] }) => void };
      }).__morpheusStore;
      store?.setState({
        activeTab: 'script',
        outlineSockets: null,
        dialogueBlocks: [
          {
            id: 'dlg_f_001_01',
            text: "They're early.",
            character: 'Nova',
            startFrame: 7,
            endFrame: 9,
            duration: 4,
            linkedFrameIds: ['f_001', 'f_002'],
            primaryVisualFrameId: 'f_999',
            reactionFrameIds: ['f_002'],
            frameSegments: [],
          },
        ],
      });
    });

    const script = page.getByTestId('project-script-surface');
    await expect(script).toBeVisible();
    const event = script.getByTestId('project-event');
    await expect(event).toHaveCount(1);
    await expect(event).toHaveAttribute('data-chr-event', 'chr_platform');
    await expect(event.locator('[data-dialogue-id="dlg_f_001_01"]')).toHaveCount(1);
    await expect(event.getByTestId('project-event-dialogue')).toContainText("They're early.");
    await expect(page.getByText("They're early.", { exact: true })).toHaveCount(1);
    const details = event.locator('details');
    await expect(details).not.toHaveAttribute('open');
    await expect(event.getByText('Orin listens from the far gate.', { exact: true })).toBeHidden();
    await details.locator('summary').click();
    await expect(details).toHaveAttribute('open', '');
    await expect(details.getByText('Frame 1', { exact: true })).toBeVisible();
    await expect(details.getByText('Frame 2', { exact: true })).toBeVisible();
    await expect(details.getByText('Orin listens from the far gate.', { exact: true })).toBeVisible();
  });

  test('reference-upload checkpoint green-highlights cast/locations/props and shows the optional nudge', async ({ page }) => {
    // The mounted workspace is at status 'entity_review' — the window where
    // uploading your own references is the active, optional move.
    await mountNewProjectWorkspace(page);

    const nudge = page.getByTestId('reference-upload-nudge');
    await expect(nudge).toBeVisible();
    await expect(nudge).toContainText('Optional references');
    await expect(nudge).toContainText('cast, location or prop cards');
    await expect(nudge.getByRole('button', { name: 'Upload references' })).toBeVisible();
    await expect(nudge.getByRole('button', { name: 'Continue without uploads' })).toBeVisible();

    // Exactly the Cast / Locations / Props tabs glow green in the DetailPanel
    // strip (LeftPanel uses .tabs-container, so this stays scoped to one strip).
    // Green only lands on populated, clickable tabs — never a disabled one.
    await expect(page.locator('.detail-tabs .tab.reference-upload-ready')).toHaveCount(3);
    await expect(page.locator('.detail-tabs .tab.reference-upload-ready:disabled')).toHaveCount(0);
  });
});

test.describe('@smoke timeline media-tools context menus', () => {
  test('select-tool menu follows the visible media item type', async ({ page }) => {
    await mountTimelineBar(page);

    await page.locator('.timeline-frame-thumb').first().click({ button: 'right' });
    await expect(page.getByTestId('clip-context-menu')).toHaveAttribute('data-variant', 'frame');
    await expect(page.getByTestId('clip-context-menu-edit')).toBeVisible();
    await expect(page.getByTestId('clip-context-menu-regenerate')).toBeVisible();
    await expect(page.getByTestId('clip-context-menu-extend_clip')).toHaveCount(0);

    await page.keyboard.press('Escape');
    await page.getByTestId('timeline-media-toggle-video').click();
    await page.locator('.timeline-video-segment-card').first().click({ button: 'right' });

    await expect(page.getByTestId('clip-context-menu')).toHaveAttribute('data-variant', 'clip');
    await expect(page.getByTestId('clip-context-menu-extend_clip')).toBeVisible();
    await expect(page.getByTestId('clip-context-menu-add_frame_after')).toBeVisible();
    await expect(page.getByTestId('clip-context-menu-transition_after')).toBeVisible();
    await expect(page.getByTestId('clip-context-menu-edit')).toHaveCount(0);

    await page.keyboard.press('e');
    await expect(page.getByTestId('extend-clip-modal')).toBeVisible();
  });

  test('double-left opens the frame media viewer while right-click owns actions', async ({ page }) => {
    await mountTimelineBar(page);

    await page.locator('.timeline-frame-thumb').first().dblclick();
    await expect(page.getByRole('dialog', { name: /Media viewer/i })).toBeVisible();
    await expect(page.getByTestId('clip-context-menu')).toHaveCount(0);

    await page.keyboard.press('Escape');
    await page.locator('.timeline-frame-thumb').first().click({ button: 'right' });
    await expect(page.getByTestId('clip-context-menu')).toHaveAttribute('data-variant', 'frame');
    await expect(page.getByTestId('clip-context-menu-regenerate')).toBeVisible();
  });

  test('regenerate modal submits selected and uploaded reference assets', async ({ page }) => {
    let regeneratePayload: { prompt?: string; reference_rel_paths?: string[] } | null = null;

    await page.route('**/bridge/projects/proj-e2e-context-menu/frames/f_001/reference-assets', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          frame_id: 'f_001',
          active: [
            {
              id: 'frames/composed/f_001_gen.png',
              rel_path: 'frames/composed/f_001_gen.png',
              image_url: '/api/projects/proj-e2e-context-menu/thumbnail/frames/composed/f_001_gen.png?w=180&h=120&fit=contain&format=webp&q=82',
              label: 'Frame 001',
              kind: 'frame',
              active: true,
            },
            {
              id: 'cast/variants/cast_nova_rain.png',
              rel_path: 'cast/variants/cast_nova_rain.png',
              image_url: '/refs/nova-rain.png',
              label: 'Nova rain',
              kind: 'cast',
              active: true,
            },
          ],
          available: [
            {
              id: 'frames/composed/f_001_gen.png',
              rel_path: 'frames/composed/f_001_gen.png',
              image_url: '/api/projects/proj-e2e-context-menu/thumbnail/frames/composed/f_001_gen.png?w=180&h=120&fit=contain&format=webp&q=82',
              label: 'Frame 001',
              kind: 'frame',
              active: true,
            },
            {
              id: 'cast/variants/cast_nova_rain.png',
              rel_path: 'cast/variants/cast_nova_rain.png',
              image_url: '/refs/nova-rain.png',
              label: 'Nova rain',
              kind: 'cast',
              active: true,
            },
            {
              id: 'locations/primary/loc_platform.png',
              rel_path: 'locations/primary/loc_platform.png',
              image_url: '/refs/platform.png',
              label: 'Platform wet',
              kind: 'location',
              active: false,
            },
          ],
        }),
      });
    });
    await page.route('**/bridge/projects/proj-e2e-context-menu/frames/f_001/reference-assets/upload', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          frame_id: 'f_001',
          asset: {
            id: 'media_tools/references/f_001/custom_pose.png',
            rel_path: 'media_tools/references/f_001/custom_pose.png',
            image_url: '/refs/custom-pose.png',
            label: 'Custom pose',
            kind: 'custom',
            active: true,
          },
        }),
      });
    });
    await page.route('**/bridge/projects/proj-e2e-context-menu/frames/f_001/regenerate', async (route) => {
      regeneratePayload = route.request().postDataJSON() as { prompt?: string; reference_rel_paths?: string[] };
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          frame_id: 'f_001',
          head_rel_path: 'frames/composed/f_001_gen.png',
          manifest_commit_id: 'commit-regenerate',
          prompt_used: regeneratePayload.prompt,
        }),
      });
    });

    await mountTimelineBar(page);

    await page.locator('.timeline-frame-thumb').first().click({ button: 'right' });
    // Exercise the menu's documented keyboard shortcut. The menu opens upward
    // from the timeline and can legitimately sit outside a headless runner's
    // click viewport while remaining keyboard-operable.
    await page.keyboard.press('g');

    await expect(page.getByTestId('edit-media-modal')).toHaveAttribute('data-mode', 'regenerate');
    await expect(page.getByTestId('edit-media-modal-prompt')).toHaveValue('First clip.');
    const viewport = page.viewportSize();
    const modalBox = await page.getByTestId('edit-media-modal').boundingBox();
    const promptBox = await page.getByTestId('edit-media-modal-prompt').boundingBox();
    const activeBox = await page.getByTestId('edit-media-reference-active').boundingBox();
    const libraryBox = await page.getByTestId('edit-media-reference-library').boundingBox();
    if (!viewport || !modalBox || !promptBox || !activeBox || !libraryBox) {
      throw new Error('Reference modal layout boxes were not available');
    }
    expect(modalBox.x).toBeGreaterThanOrEqual(0);
    expect(modalBox.y).toBeGreaterThanOrEqual(0);
    expect(modalBox.x + modalBox.width).toBeLessThanOrEqual(viewport.width + 1);
    expect(modalBox.y + modalBox.height).toBeLessThanOrEqual(viewport.height + 1);
    expect(libraryBox.x + libraryBox.width).toBeLessThanOrEqual(viewport.width + 1);
    expect(libraryBox.y + libraryBox.height).toBeLessThanOrEqual(viewport.height + 1);
    expect(activeBox.x).toBeGreaterThan(promptBox.x + promptBox.width);
    expect(Math.abs(activeBox.x - libraryBox.x)).toBeLessThanOrEqual(1);
    expect(libraryBox.y).toBeGreaterThan(activeBox.y);
    await expect(page.getByTestId('edit-media-reference-active').getByText('Frame 001')).toBeVisible();
    await expect(page.getByTestId('edit-media-reference-active').getByText('Nova rain')).toBeVisible();

    await expect(page.getByTestId('edit-media-reference-tab-location')).toBeVisible();
    await expect(page.getByTestId('edit-media-reference-library').getByText('Platform wet')).toBeVisible();
    await page.getByTestId('edit-media-reference-tab-cast').click();
    await expect(page.getByTestId('edit-media-reference-library').getByText('Nova rain')).toHaveCount(0);
    await page.getByLabel('Use Platform wet').click();
    await page.getByTestId('edit-media-reference-upload-input').setInputFiles({
      name: 'custom-pose.png',
      mimeType: 'image/png',
      buffer: Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII=',
        'base64',
      ),
    });
    await expect(page.getByTestId('edit-media-reference-active').getByText('Custom pose')).toBeVisible();

    await page.getByTestId('edit-media-modal-prompt').fill('Regenerate with the correct wet coat');
    await page.getByTestId('edit-media-modal-apply').click();

    await expect.poll(() => regeneratePayload).not.toBeNull();
    expect(regeneratePayload).toMatchObject({
      prompt: 'Regenerate with the correct wet coat',
      reference_rel_paths: [
        'frames/composed/f_001_gen.png',
        'cast/variants/cast_nova_rain.png',
        'locations/primary/loc_platform.png',
        'media_tools/references/f_001/custom_pose.png',
      ],
    });
  });

  test('add frame modal uses surrounding references and submits selected assets', async ({ page }) => {
    let addFramePayload: { prompt?: string; reference_rel_paths?: string[] } | null = null;

    await page.route('**/bridge/projects/proj-e2e-context-menu/add-frame/reference-assets**', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          context_id: 'add_f_002_to_end',
          active: [
            {
              id: 'frames/composed/f_002_gen.png',
              rel_path: 'frames/composed/f_002_gen.png',
              image_url: '/refs/f002.png',
              label: 'Frame 002',
              kind: 'frame',
              active: true,
            },
            {
              id: 'cast/variants/cast_nova_rain.png',
              rel_path: 'cast/variants/cast_nova_rain.png',
              image_url: '/refs/nova-rain.png',
              label: 'Nova rain',
              kind: 'cast',
              active: true,
            },
          ],
          available: [
            {
              id: 'frames/composed/f_002_gen.png',
              rel_path: 'frames/composed/f_002_gen.png',
              image_url: '/refs/f002.png',
              label: 'Frame 002',
              kind: 'frame',
              active: true,
            },
            {
              id: 'cast/variants/cast_nova_rain.png',
              rel_path: 'cast/variants/cast_nova_rain.png',
              image_url: '/refs/nova-rain.png',
              label: 'Nova rain',
              kind: 'cast',
              active: true,
            },
            {
              id: 'props/generated/signal_relay.png',
              rel_path: 'props/generated/signal_relay.png',
              image_url: '/refs/signal-relay.png',
              label: 'Signal relay',
              kind: 'prop',
              active: false,
            },
          ],
        }),
      });
    });
    await page.route('**/bridge/projects/proj-e2e-context-menu/frames/add', async (route) => {
      addFramePayload = route.request().postDataJSON() as { prompt?: string; reference_rel_paths?: string[] };
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          frame_id: 'f_003',
          output_rel_path: 'frames/composed/f_003_gen.png',
          sequence_index: 2,
          artifact_id: 'frame:f_003',
          after_frame_id: 'f_002',
          before_frame_id: null,
          inserted_in_manifest: true,
          inserted_in_graph: true,
        }),
      });
    });

    await mountTimelineBar(page);

    await page.getByTestId('timeline-media-toggle-video').click();
    await page.locator('.timeline-video-segment-card').first().click({ button: 'right' });
    await page.keyboard.press('f');

    await expect(page.getByTestId('add-frame-modal')).toBeVisible();
    const viewport = page.viewportSize();
    const modalBox = await page.getByTestId('add-frame-modal').boundingBox();
    const promptBox = await page.getByTestId('add-frame-prompt').boundingBox();
    const activeBox = await page.getByTestId('add-frame-reference-active').boundingBox();
    const libraryBox = await page.getByTestId('add-frame-reference-library').boundingBox();
    if (!viewport || !modalBox || !promptBox || !activeBox || !libraryBox) {
      throw new Error('Add-frame modal layout boxes were not available');
    }
    expect(modalBox.x).toBeGreaterThanOrEqual(0);
    expect(modalBox.y).toBeGreaterThanOrEqual(0);
    expect(modalBox.x + modalBox.width).toBeLessThanOrEqual(viewport.width + 1);
    expect(modalBox.y + modalBox.height).toBeLessThanOrEqual(viewport.height + 1);
    expect(libraryBox.x + libraryBox.width).toBeLessThanOrEqual(viewport.width + 1);
    expect(libraryBox.y + libraryBox.height).toBeLessThanOrEqual(viewport.height + 1);
    expect(activeBox.x).toBeGreaterThan(promptBox.x + promptBox.width);
    expect(Math.abs(activeBox.x - libraryBox.x)).toBeLessThanOrEqual(1);
    expect(libraryBox.y).toBeGreaterThan(activeBox.y);
    await expect(page.getByTestId('add-frame-reference-active').getByText('Frame 002')).toBeVisible();
    await expect(page.getByTestId('add-frame-reference-active').getByText('Nova rain')).toBeVisible();

    await expect(page.getByTestId('add-frame-reference-tab-prop')).toBeVisible();
    await expect(page.getByTestId('add-frame-reference-library').getByText('Signal relay')).toBeVisible();
    await page.getByTestId('add-frame-reference-tab-cast').click();
    await expect(page.getByTestId('add-frame-reference-library').getByText('Nova rain')).toHaveCount(0);
    await page.getByLabel('Use Signal relay').click();
    await page.getByTestId('add-frame-prompt').fill('Insert a close-up of the relay sparking');
    await page.getByTestId('add-frame-apply').click();

    await expect.poll(() => addFramePayload).not.toBeNull();
    expect(addFramePayload).toMatchObject({
      prompt: 'Insert a close-up of the relay sparking',
      reference_rel_paths: [
        'frames/composed/f_002_gen.png',
        'cast/variants/cast_nova_rain.png',
        'props/generated/signal_relay.png',
      ],
    });
  });

  test('timeline tour launch walks the Select and Gap tools and switches the live cursor', async ({ page }) => {
    await mountTimelineBar(page);

    // Mount the tutorial overlay in a sibling root the way App does, wired to
    // the same launch event, so the contextual button boots the timeline tour
    // against the live TimelineBar anchors and the shared store.
    await page.evaluate(async () => {
      const ReactModule = await import('/node_modules/.vite/deps/react.js');
      const React = ReactModule.default || ReactModule;
      const ReactDOMClient = await import('/node_modules/.vite/deps/react-dom_client.js');
      const createRoot = ReactDOMClient.createRoot || ReactDOMClient.default?.createRoot;
      const { TutorialOverlay } = await import('/src/components/TutorialOverlay.tsx');
      const container = document.createElement('div');
      container.id = 'e2e-tour-root';
      document.body.appendChild(container);
      // A timer tick does not guarantee React's passive effect has registered
      // the launcher. Wait for the listener before exercising the real button.
      let markReady!: () => void;
      const ready = new Promise<void>((resolve) => { markReady = resolve; });
      function TourBridge() {
        const [surface, setSurface] = React.useState<string | null>(null);
        React.useEffect(() => {
          const onStart = () => setSurface('timeline');
          window.addEventListener('morpheus:start-timeline-tour', onStart);
          markReady();
          return () => window.removeEventListener('morpheus:start-timeline-tour', onStart);
        }, []);
        return React.createElement(TutorialOverlay, {
          surface: surface ?? 'home',
          run: surface !== null,
          onFinish: () => setSurface(null),
        });
      }
      createRoot(container).render(React.createElement(TourBridge));
      await ready;
    });

    const toolMode = () =>
      page.evaluate(() => {
        const store = (window as Window & {
          __morpheusStore?: { getState: () => { timelineToolMode: string } };
        }).__morpheusStore;
        return store?.getState().timelineToolMode ?? null;
      });

    await page.getByTestId('timeline-tour-launch').click();

    // Overview → media views → Select tool → Gap tool. showProgress appends
    // "(n/total)" to the primary button, so match its label loosely.
    const next = page.getByRole('button', { name: /Next/i });
    await expect(page.getByText(/every frame and rendered video clip/i)).toBeVisible();
    await next.click();
    await expect(page.getByText(/Switch the strip between/i)).toBeVisible();
    await next.click();
    await expect(page.getByText(/^Select tool/)).toBeVisible();
    await expect.poll(toolMode).toBe('select');
    await next.click();
    await expect(page.getByText(/^Gap tool/)).toBeVisible();
    // The Gap step flips the live cursor so the snap line actually appears.
    await expect.poll(toolMode).toBe('gap');
  });
});

test.describe('@smoke landing brand animation', () => {
  test('uses the reusable ribbon animation in the hero', async ({ page }) => {
    await mountLandingPage(page);

    const ribbon = page.locator('.access-ribbon-anim');
    await expect(ribbon).toBeVisible();
    await expect(ribbon.locator('svg')).toBeVisible();
    await expect(ribbon.locator('path')).toHaveCount(10);

    const animatedPath = ribbon.locator('path').nth(7);
    await expect(animatedPath).toHaveAttribute('d', /M /);
    const firstPath = await animatedPath.getAttribute('d');
    await page.waitForTimeout(120);
    await expect(animatedPath).not.toHaveAttribute('d', firstPath || '');
  });

  test('drifts the demo glow in response to scroll speed', async ({ page }) => {
    await mountLandingPage(page);

    const reactiveDemo = page.locator('.featured-demo-scroll-reactive').first();
    const staticLightLayer = page.locator('.featured-demo-tour-panel').first();
    await expect(reactiveDemo).toBeVisible();
    await expect(staticLightLayer).toBeVisible();
    await expect
      .poll(async () => {
        const shadow = await reactiveDemo.evaluate((element) =>
          getComputedStyle(element).getPropertyValue('--demo-scroll-purple-shadow'),
        );
        return shadow.trim();
      })
      .toMatch(/^12(\.00)?px 28(\.00)?px /);
    await expect
      .poll(async () => {
        const lightY = await reactiveDemo.evaluate((element) =>
          getComputedStyle(element).getPropertyValue('--demo-scroll-light-y'),
        );
        return Number.parseFloat(lightY);
      })
      .toBeGreaterThan(70);
    const staticLightBeforeScroll = await staticLightLayer.evaluate((element) => {
      const style = getComputedStyle(element, '::before');
      return {
        filter: style.filter,
        opacity: style.opacity,
        transform: style.transform,
      };
    });

    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(80);
    await page.evaluate(() => window.scrollTo(0, Math.min(1400, document.body.scrollHeight)));

    await expect
      .poll(async () => {
        const drift = await reactiveDemo.evaluate((element) =>
          getComputedStyle(element).getPropertyValue('--demo-scroll-drift-y'),
        );
        return Math.abs(Number.parseFloat(drift));
      })
      .toBeGreaterThan(0.1);
    await expect
      .poll(async () => {
        const lightX = await reactiveDemo.evaluate((element) =>
          getComputedStyle(element).getPropertyValue('--demo-scroll-light-x'),
        );
        return Math.abs(Number.parseFloat(lightX) - 64);
      })
      .toBeLessThan(0.1);
    const staticLightAfterScroll = await staticLightLayer.evaluate((element) => {
      const style = getComputedStyle(element, '::before');
      return {
        filter: style.filter,
        opacity: style.opacity,
        transform: style.transform,
      };
    });
    expect(staticLightAfterScroll).toEqual(staticLightBeforeScroll);
  });

  test('locks vertical scroll while the storyboard timeline edge-scrolls', async ({ page }) => {
    await mountLandingPage(page);

    const timelineContent = page.locator('.featured-demo-tour-timeline .timeline-bar-content').first();
    await expect(timelineContent).toBeVisible();
    const overflow = await timelineContent.evaluate((element) => {
      const scroller = element as HTMLElement;
      // Edge scrolling is intentionally inactive when all cards fit. Constrain
      // this behavior fixture so the test always exercises an overflowing rail
      // regardless of surrounding landing-page responsive changes.
      scroller.style.width = '280px';
      scroller.style.maxWidth = '280px';
      const rail = scroller.firstElementChild as HTMLElement | null;
      if (rail) rail.style.minWidth = '900px';
      return { clientWidth: scroller.clientWidth, scrollWidth: scroller.scrollWidth };
    });
    expect(overflow.scrollWidth).toBeGreaterThan(overflow.clientWidth);
    await timelineContent.scrollIntoViewIfNeeded();

    const box = await timelineContent.boundingBox();
    expect(box).not.toBeNull();
    if (!box) return;

    const initialScrollY = await page.evaluate(() => window.scrollY);
    await page.mouse.move(box.x + box.width - 4, box.y + box.height / 2);

    await expect
      .poll(async () => timelineContent.evaluate((element) => element.classList.contains('is-vertical-scroll-locked')))
      .toBe(true);
    await expect
      .poll(async () => page.evaluate(() => getComputedStyle(document.body).overflowY))
      .toBe('hidden');

    const testYPositions = [box.y + 10, box.y + box.height / 2, box.y + box.height - 10];
    for (const yPosition of testYPositions) {
      await page.mouse.move(box.x + box.width - 4, yPosition);
      await page.mouse.wheel(0, 540);
      await page.waitForTimeout(80);
      const lockedScrollY = await page.evaluate(() => window.scrollY);
      expect(Math.abs(lockedScrollY - initialScrollY)).toBeLessThanOrEqual(1);
    }

    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await expect
      .poll(async () => timelineContent.evaluate((element) => element.classList.contains('is-vertical-scroll-locked')))
      .toBe(false);
  });

  test('plays the landing preview video through project clips', async ({ page }) => {
    await page.route('**/api/demo/featured', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          version: 1,
          source: 'featured_demo_project',
          sourceProjectId: 'demo-playthrough',
          title: 'Playthrough Demo',
          summary: 'Clip sequence regression project.',
          mediaStyle: 'chiaroscuro_live',
          counts: { cast: 0, locations: 0, props: 0, frames: 2 },
          entities: { cast: [], locations: [], props: [] },
          timeline: [
            {
              id: 'f_001',
              sequence: 1,
              label: 'Frame 001',
              imageUrl: '/demo/featured/frames/frame_001.png',
              thumbnailUrl: '/demo/featured/frames/frame_001.png',
              videoPath: 'video/clips/f_001.mp4',
              videoUrl: '/demo/featured/clips/silent-overview.mp4?clip=1',
              duration: 4,
            },
            {
              id: 'f_002',
              sequence: 2,
              label: 'Frame 002',
              imageUrl: '/demo/featured/frames/frame_002.png',
              thumbnailUrl: '/demo/featured/frames/frame_002.png',
              videoPath: 'video/clips/f_002.mp4',
              videoUrl: '/demo/featured/clips/silent-overview.mp4?clip=2',
              duration: 4,
            },
          ],
          overviewVideoUrl: null,
          coverImageUrl: null,
          posterUrl: '/demo/featured/frames/frame_001.png',
        }),
      });
    });
    await mountLandingPage(page);

    const previewVideo = page.getByTestId('featured-demo-video-playthrough');
    // Wait on the fetched-demo identity before touching the element. The
    // initial fallback preview is intentionally replaced when the route
    // resolves, so scrolling the pre-fetch node races a legitimate remount.
    await expect(previewVideo).toHaveAttribute('data-clip-count', '2');
    await expect(previewVideo).toHaveAttribute('data-active-clip', 'video/clips/f_001.mp4');
    await previewVideo.scrollIntoViewIfNeeded();

    await previewVideo.evaluate((node) => {
      node.dispatchEvent(new Event('ended', { bubbles: true }));
    });

    await expect(previewVideo).toHaveAttribute('data-active-clip', 'video/clips/f_002.mp4');
    await expect(previewVideo).toHaveAttribute('title', 'Frame 002');
    await expect(previewVideo).toHaveAttribute('poster', '/demo/featured/frames/frame_002.png');
  });
});

test.describe('@smoke home project loading', () => {
  test('manage mode renames projects and offers cover regeneration', async ({ page }) => {
    let renamePayload: unknown = null;
    let regenerateCalled = false;

    await page.route('**/bridge/projects?*', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              id: 'project_featured',
              name: 'Featured Build',
              description: 'Featured regression project.',
              status: 'entity_review',
              createdAt: '2026-05-23T00:33:31.488Z',
              updatedAt: '2026-05-23T00:45:35.507Z',
              creativityLevel: 'balanced',
              generationMode: 'assisted',
              progress: 44,
              coverImageUrl: null,
              coverSummary: null,
            },
            {
              id: 'project_manage',
              name: 'Manage Build',
              description: 'Manage regression project.',
              status: 'entity_review',
              createdAt: '2026-05-22T00:33:31.488Z',
              updatedAt: '2026-05-22T00:45:35.507Z',
              creativityLevel: 'balanced',
              generationMode: 'assisted',
              progress: 40,
              coverImageUrl: null,
              coverSummary: 'Old cover.',
            },
          ],
          total: 2,
          limit: 20,
          offset: 0,
          nextOffset: null,
        }),
      });
    });
    await page.route('**/bridge/projects/project_manage', async (route) => {
      renamePayload = route.request().postDataJSON();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ updated: 'project_manage', patch: { name: 'Renamed Build' } }),
      });
    });
    await page.route('**/bridge/projects/project_manage/cover/regenerate', async (route) => {
      regenerateCalled = true;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          applied: true,
          projectId: 'project_manage',
          path: 'reports/project_cover.png',
          imageUrl: '/bridge/projects/project_manage/cover?v=new',
          coverImageUrl: '/bridge/projects/project_manage/cover?v=new',
          coverSummary: 'Fresh cover.',
          generationStatus: 'generated',
          bytes: 12000,
        }),
      });
    });
    await page.route('**/bridge/projects/project_manage/cover?*', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'image/png',
        body: Buffer.from(
          'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII=',
          'base64',
        ),
      });
    });

    await mountHomeScreen(page);
    // The title moved outside the open-project button so rename can use a
    // valid sibling input instead of nesting an interactive element in a
    // button. Scope through the shared card wrapper.
    const manageCard = page.getByTestId('project-card-project_manage').locator('..');
    const normalTitleFontSize = await manageCard
      .locator('.directory-project-card-title')
      .evaluate((element) => getComputedStyle(element).fontSize);
    await page.getByTestId('home-manage-projects-toggle').click();
    await expect(manageCard.locator('.directory-project-card-title')).toHaveCSS(
      'font-size',
      normalTitleFontSize,
    );
    await page.getByTestId('project-card-manage-project_manage').getByText('Edit name').click();
    await page.locator('.directory-project-card-rename-input').fill('Renamed Build');
    await page.locator('.directory-project-card-rename-input').press('Enter');

    await expect(manageCard.getByText('Renamed Build')).toBeVisible();
    expect(renamePayload).toEqual({ name: 'Renamed Build' });

    await page.getByTestId('project-card-manage-project_manage').getByText('Regenerate cover').click();
    await expect.poll(() => regenerateCalled).toBe(true);
  });

  test('manage mode includes the only project in all film builds', async ({ page }) => {
    await page.route('**/bridge/projects?*', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              id: 'project_solo',
              name: 'Solo Build',
              description: 'Only project regression.',
              status: 'entity_review',
              createdAt: '2026-05-23T00:33:31.488Z',
              updatedAt: '2026-05-23T00:45:35.507Z',
              creativityLevel: 'balanced',
              generationMode: 'assisted',
              progress: 44,
              coverImageUrl: null,
              coverSummary: null,
            },
          ],
          total: 1,
          limit: 20,
          offset: 0,
          nextOffset: null,
        }),
      });
    });

    await mountHomeScreen(page);
    await expect(page.getByTestId('featured-project-project_solo')).toBeVisible();
    await expect(page.getByTestId('project-card-manage-project_solo')).toHaveCount(0);

    await page.getByTestId('home-manage-projects-toggle').click();
    await expect(page.getByTestId('project-card-manage-project_solo')).toBeVisible();
    await expect(page.getByText('The featured project is currently the only project in the directory.')).toHaveCount(0);
  });

  test('keeps the loading page visible until the project list completes', async ({ page }) => {
    let releaseProjects!: () => void;
    const projectsReady = new Promise<void>((resolve) => {
      releaseProjects = resolve;
    });
    await page.route('**/bridge/projects?*', async (route) => {
      await projectsReady;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              id: 'the_orchids_test_6_1779494830639',
              name: 'The orchids test 6',
              description: 'Regression project for loading behavior.',
              status: 'entity_review',
              createdAt: '2026-05-23T00:33:31.488Z',
              updatedAt: '2026-05-23T00:45:35.507Z',
              creativityLevel: 'balanced',
              generationMode: 'assisted',
              progress: 44,
              coverImageUrl: null,
              coverSummary: null,
            },
          ],
          total: 1,
          limit: 20,
          offset: 0,
          nextOffset: null,
        }),
      });
    });

    await mountHomeScreen(page);
    await expect(page.getByTestId('home-projects-loading')).toBeVisible();
    await expect(page.locator('.mw-loader')).toBeVisible();
    // Home has no named back destination. LoadingScreen intentionally omits
    // the old history.back button so a reload cannot reopen a prior project.
    await expect(page.locator('.mw-loader-back.nav-back-btn')).toHaveCount(0);
    await expect(page.locator('.mw-loader-topbar')).toHaveCount(0);
    await expect(page.locator('.home-splash-background')).toHaveCount(0);
    await expect(page.locator('img[src="/hero-lighthouse.jpg"]')).toHaveCount(0);
    await expect(page.getByText('Dream queue empty')).toHaveCount(0);

    releaseProjects();
    await expect(page.getByTestId('home-projects-loading')).toHaveCount(0);
    await expect(
      page.getByTestId('featured-project-the_orchids_test_6_1779494830639'),
    ).toBeVisible();
    await expect(page.getByText('Dream queue empty')).toHaveCount(0);
  });
});
