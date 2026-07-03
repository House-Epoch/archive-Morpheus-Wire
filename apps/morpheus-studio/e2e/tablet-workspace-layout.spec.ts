import { expect, test, type Page } from '@playwright/test';

/**
 * Tablet workspace layout regression.
 *
 * The desktop two-pane workspace (detail panel + chat, timeline below)
 * renders for every viewport >= 768px — tablets included. A `max-width`
 * rule used to collapse `.workspace-main` into a single stacked column
 * below 1200px, which left both panels unbounded: the detail panel grew
 * to its full content height or collapsed under the chat's min-height,
 * dragging its media-tab strip off-screen. This guards that tablet
 * widths keep the bounded, side-by-side two-pane layout with the media
 * tabs visible.
 */

async function mountWorkspaceShell(page: Page) {
  await page.route('**/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: `<!doctype html>
        <html>
          <head>
            <title>Tablet workspace</title>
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

    await import('/src/App.css');
    const { DetailPanel } = await import('/src/components/DetailPanel.tsx');
    const storeModuleUrl =
      performance
        .getEntriesByType('resource')
        .map((entry) => entry.name)
        .find((name) => name.includes('/src/store/index.ts')) || '/src/store/index.ts';
    const { useMorpheusStore } = await import(storeModuleUrl);
    (window as Window & { __morpheusStore?: typeof useMorpheusStore }).__morpheusStore = useMorpheusStore;

    const cast = Array.from({ length: 8 }).map((_, i) => ({
      id: `cast_${i}`,
      type: 'cast',
      name: `Cast Member ${i + 1}`,
      description: 'Lead engineer in storm gear.',
      storySummary: 'Crosses the platform during the breach.',
      status: 'complete',
      imageUrl: `/cast-0${(i % 3) + 1}.jpg`,
      thumbnailUrl: `/cast-0${(i % 3) + 1}.jpg`,
      stateVariants: [],
    }));
    const locations = Array.from({ length: 6 }).map((_, i) => ({
      id: `loc_${i}`,
      type: 'location',
      name: `Location ${i + 1}`,
      description: 'Rain-slick transit platform.',
      status: 'complete',
      imageUrl: `/location-0${(i % 3) + 1}.jpg`,
      thumbnailUrl: `/location-0${(i % 3) + 1}.jpg`,
      stateVariants: [],
    }));

    useMorpheusStore.setState({
      activeTab: 'cast',
      currentProject: {
        id: 'proj-tablet',
        name: 'Tablet Layout Project',
        description: 'Tablet reflow regression.',
        status: 'reference_review',
        createdAt: new Date(),
        updatedAt: new Date(),
        creativityLevel: 'balanced',
        generationMode: 'assisted',
        progress: 60,
      },
      entities: [...cast, ...locations],
      storyboardFrames: [],
      timelineFrames: [],
      reports: {},
    });

    const stubPanel = (className: string, label: string) =>
      React.createElement(
        'div',
        { className },
        React.createElement(
          'div',
          { style: { padding: '18px', color: 'var(--text-secondary)', fontSize: '13px' } },
          label,
        ),
      );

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
            React.createElement(DetailPanel),
            stubPanel('agent-panel', 'Morpheus chat panel'),
          ),
          stubPanel('timeline-bar', 'Timeline'),
        ),
      ),
    );
    await new Promise((resolve) => window.setTimeout(resolve, 50));
  });
  await page.locator('.detail-panel').waitFor({ state: 'visible' });
}

const TABLET_VIEWPORTS = [
  { name: 'portrait-820', width: 820, height: 1180 },
  { name: 'landscape-1024', width: 1024, height: 768 },
  { name: 'small-768', width: 768, height: 1024 },
];

test.describe('@smoke tablet workspace layout', () => {
  for (const vp of TABLET_VIEWPORTS) {
    test(`keeps the media tabs in a bounded two-pane layout @ ${vp.name}`, async ({ page }) => {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await mountWorkspaceShell(page);

      // The detail panel's media-tab strip must be visible — the bug hid
      // it when the tablet layout collapsed to a stacked single column.
      await expect(page.locator('.detail-tabs')).toBeVisible();
      await expect(page.locator('.detail-tabs .tab').first()).toBeVisible();

      const detailBox = await page.locator('.detail-panel').boundingBox();
      const chatBox = await page.locator('.agent-panel').boundingBox();
      if (!detailBox || !chatBox) {
        throw new Error('Workspace panels were not laid out');
      }

      // Two columns, not stacked: the chat panel sits to the right of the
      // detail panel and shares the same row.
      expect(chatBox.x).toBeGreaterThan(detailBox.x + detailBox.width - 2);
      expect(Math.abs(chatBox.y - detailBox.y)).toBeLessThanOrEqual(4);

      // The detail panel is bounded to the viewport, so its tab strip
      // stays pinned while the card grid scrolls inside it (rather than
      // the whole panel growing past the fold and taking the tabs with it).
      expect(detailBox.y + detailBox.height).toBeLessThanOrEqual(vp.height + 1);

      // Media cards must be compact enough to pack several per row (and
      // keep multiple rows visible) instead of one oversized card that
      // fills the panel. Cast cards are the tall 9:16 worst case.
      const cards = page.locator('.entity-grid-cast .entity-card');
      expect(await cards.count()).toBeGreaterThanOrEqual(4);
      const firstCard = await cards.nth(0).boundingBox();
      const secondCard = await cards.nth(1).boundingBox();
      if (!firstCard || !secondCard) {
        throw new Error('Cast cards were not laid out');
      }
      // At least two cards share the first row (multi-column grid).
      expect(Math.abs(secondCard.y - firstCard.y)).toBeLessThanOrEqual(4);
      expect(secondCard.x).toBeGreaterThan(firstCard.x + firstCard.width - 2);
      // Each card is well under half the detail-panel width.
      expect(firstCard.width).toBeLessThan(detailBox.width * 0.45);
    });
  }
});
