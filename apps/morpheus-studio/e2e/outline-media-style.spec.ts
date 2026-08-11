import { expect, test, type Page } from '@playwright/test';

/**
 * The Outline tab's "Project setup" panel: it reads the onboarding form back,
 * and the media style is the one field that stays changeable afterwards.
 *
 * The two API surfaces it depends on are stubbed here, so this covers the
 * component's own decisions — which fields it shows, when a change is free,
 * and whether a paid change is quoted before it runs — without a backend.
 */

const PROJECT_ID = 'proj-e2e-style';

interface StubOptions {
  /** Rendered media in the project. 0/0 makes every switch free. */
  renderedStills?: number;
  renderedClips?: number;
  /** Styles that already have a branch — switching back to these is free. */
  branches?: string[];
}

async function mountOutline(page: Page, options: StubOptions = {}) {
  const stills = options.renderedStills ?? 0;
  const clips = options.renderedClips ?? 0;
  const branches = options.branches ?? [];

  await page.route('**/api/projects/*/concept', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        title: 'Lu Xian',
        logline: 'A pavilion on the canal.',
        synopsis: 'A pavilion on the canal.',
        tone: 'wistful',
        genre: 'historical drama',
        mediaStyle: 'live_clear',
        mediaStylePrefix: 'live action, modern digital photography aesthetic.',
        projectScopes: ['short_story'],
        frameBudget: 24,
        creativityLevel: 'balanced',
      }),
    });
  });

  await page.route('**/api/projects/*/media-style', async (route) => {
    if (route.request().method() === 'POST') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          mediaStyle: 'new_digital_anime',
          mediaStylePrefix: 'anime modern.',
          mode: 'restyle',
          imageCount: stills,
          restyleCredits: Math.max(1, Math.ceil(stills * 0.05)),
          clipCount: clips,
          branchAvailable: false,
          currentMediaStyle: 'live_clear',
          creditsPerImage: 0.05,
          archivedBranch: 'live_clear',
          restoredBranch: '',
          restoredCount: 0,
          missingCount: 0,
          needsRestyleJob: true,
        }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        mediaStyle: 'live_clear',
        mediaStylePrefix: 'live action, modern digital photography aesthetic.',
        renderedStills: stills,
        renderedClips: clips,
        changeIsFree: stills === 0 && clips === 0,
        branches: branches.map((style) => ({
          mediaStyle: style,
          createdAt: '2026-08-10T00:00:00Z',
          stillCount: stills,
          clipCount: clips,
        })),
      }),
    });
  });

  await page.route('**/api/projects/*/media-style/quote*', async (route) => {
    const url = new URL(route.request().url());
    const style = url.searchParams.get('style') || '';
    const restored = branches.includes(style);
    const free = stills === 0 && clips === 0;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        mediaStyle: style,
        mediaStylePrefix: '',
        mode: free ? 'free' : restored ? 'restore' : 'restyle',
        imageCount: free || restored ? 0 : stills,
        restyleCredits: free || restored ? 0 : Math.max(1, Math.ceil(stills * 0.05)),
        clipCount: free || restored ? 0 : clips,
        branchAvailable: restored,
        currentMediaStyle: 'live_clear',
        creditsPerImage: 0.05,
      }),
    });
  });

  await page.route('**/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: `<!doctype html>
        <html>
          <head>
            <title>E2E outline media style</title>
            <!-- The real stylesheet, so this covers how the panel LOOKS as
                 well as what it says: a picker whose cards overflow their row
                 or a dialog that renders behind the outline is a defect the
                 DOM assertions below cannot see. -->
            <link rel="stylesheet" href="/src/index.css" />
            <link rel="stylesheet" href="/src/App.css" />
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

  await page.evaluate(async (projectId) => {
    const ReactModule = await import('/node_modules/.vite/deps/react.js');
    const React = ReactModule.default || ReactModule;
    const ReactDOMClient = await import('/node_modules/.vite/deps/react-dom_client.js');
    const createRoot = ReactDOMClient.createRoot || ReactDOMClient.default?.createRoot;

    window.localStorage.clear();
    const { OutlineReview } = await import('/src/components/OutlineReview.tsx');
    const storeModuleUrl =
      performance
        .getEntriesByType('resource')
        .map((entry) => entry.name)
        .find((name) => name.includes('/src/store/index.ts')) || '/src/store/index.ts';
    const { useMorpheusStore } = await import(storeModuleUrl);

    useMorpheusStore.setState({
      currentProject: {
        id: projectId,
        name: 'Lu Xian',
        description: '',
        status: 'entity_review',
        createdAt: new Date(),
        updatedAt: new Date(),
        creativityLevel: 'balanced',
        generationMode: 'assisted',
        progress: 42,
        projectScopes: ['short_story'],
      },
      skeletonPlan: {
        scenes: [{ id: 'scene_1', title: 'The pavilion', description: 'Night on the canal.' }],
        summary: { storyPremise: 'A pavilion on the canal.' },
      },
      entities: [
        { id: 'cast_mei', type: 'cast', name: 'Mei', description: '', status: 'complete' },
        { id: 'loc_quay', type: 'location', name: 'Quay', description: '', status: 'complete' },
      ],
      workers: [],
    });

    createRoot(document.getElementById('e2e-root')).render(
      React.createElement(OutlineReview),
    );
  }, PROJECT_ID);

  await expect(page.getByTestId('onboarding-summary')).toBeVisible();
}

test.describe('@smoke outline project-setup panel', () => {
  test('reads the onboarding form back, media style included', async ({ page }) => {
    await mountOutline(page);

    const panel = page.getByTestId('onboarding-summary');
    await expect(panel.getByTestId('onboarding-summary-style')).toHaveText('Live Clear');
    await expect(panel).toContainText('Short Story');
    await expect(panel).toContainText('24 frames');
    await expect(panel).toContainText('Balanced');
  });

  test('a project with nothing rendered switches style with no dialog', async ({ page }) => {
    await mountOutline(page, { renderedStills: 0, renderedClips: 0 });

    await page.getByRole('button', { name: 'Change style' }).click();
    await expect(page.getByTestId('outline-style-picker')).toContainText(
      'Nothing has rendered yet',
    );
    await page.locator('[data-style-id="new_digital_anime"]').click();
    // Free swap: applied straight away, no confirmation.
    await expect(page.getByTestId('restyle-confirm')).toHaveCount(0);
  });

  test('a rendered project quotes the restyle and names the video cost', async ({ page }) => {
    await mountOutline(page, { renderedStills: 40, renderedClips: 6 });

    await page.getByRole('button', { name: 'Change style' }).click();
    await page.locator('[data-style-id="new_digital_anime"]').click();

    const dialog = page.getByTestId('restyle-confirm');
    await expect(dialog).toBeVisible();
    // 40 images at 0.05 CR each = 2 credits.
    await expect(dialog.getByTestId('restyle-credits')).toHaveText('2 CR');
    // Video is not restyled, it is re-made — and it is not in that figure.
    await expect(dialog).toContainText('6 clip(s) re-rendered from the new frames');
    await expect(dialog).toContainText('normal video rate');
    await expect(dialog).toContainText('switch back');
    // The dialog is fixed-position over the tab; if it ever renders inline it
    // pushes the outline down instead of covering it.
    const box = (await dialog.boundingBox())!;
    const viewport = page.viewportSize()!;
    expect(box.y).toBeGreaterThan(0);
    expect(box.y + box.height).toBeLessThanOrEqual(viewport.height + 1);
  });

  test('a style the project already rendered is marked as saved', async ({ page }) => {
    await mountOutline(page, {
      renderedStills: 12,
      renderedClips: 0,
      branches: ['western_comic'],
    });

    await page.getByRole('button', { name: 'Change style' }).click();
    await expect(page.locator('[data-style-id="western_comic"]')).toContainText('saved');
    // Restoring a branch is free, so it must not raise the paid dialog.
    await page.locator('[data-style-id="western_comic"]').click();
    await expect(page.getByTestId('restyle-confirm')).toHaveCount(0);
  });
});
