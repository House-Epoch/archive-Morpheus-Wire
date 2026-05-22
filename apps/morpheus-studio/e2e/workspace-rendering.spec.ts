import { expect, test, type Page } from '@playwright/test';

async function mountNewProjectWorkspace(page: Page) {
  await page.goto('/');
  await page.evaluate(async () => {
    const ReactModule = await import('/node_modules/.vite/deps/react.js');
    const React = ReactModule.default || ReactModule;
    const ReactDOMClient = await import('/node_modules/.vite/deps/react-dom_client.js');
    const createRoot = ReactDOMClient.createRoot || ReactDOMClient.default?.createRoot;
    const { LeftPanel } = await import('/src/components/LeftPanel.tsx');
    const { DetailPanel } = await import('/src/components/DetailPanel.tsx');
    const { useMorpheusStore } = await import('/src/store/index.ts');

    window.localStorage.clear();
    document.body.innerHTML = '<div id="e2e-root"></div>';

    useMorpheusStore.setState({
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
                shotTypeTag: 'medium',
                shotDescription: 'Nova checks the signal relay.',
                description: 'Nova checks the signal relay.',
                locationId: 'loc_platform',
                cast: ['Nova Vale'],
                props: ['signal relay'],
              },
            ],
          },
        ],
      },
      scriptText: 'Nova checks the signal relay.',
      dialogueBlocks: [],
      storyboardFrames: [],
      timelineFrames: [],
      reports: {},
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
      ],
    });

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
          ),
        ),
      ),
    );
  });
  await expect(page.locator('.left-panel')).toBeVisible();
}

test.describe('@smoke new project workspace rendering', () => {
  test('script review avoids duplicate raw text and cast tab renders deduped state cards', async ({ page }) => {
    await mountNewProjectWorkspace(page);

    await page.locator('.left-panel').getByRole('button', { name: 'Script' }).click();
    await expect(page.locator('.shot-list-card')).toHaveCount(1);
    await expect(page.getByText('Nova checks the signal relay.', { exact: true })).toHaveCount(1);
    await expect(page.locator('.shot-list-raw')).toHaveCount(0);
    await expect(page.getByText('Show raw')).toHaveCount(0);
    await expect(page.getByText('Raw creative output')).toHaveCount(0);
    await expect(page.getByText('FADE IN:')).toHaveCount(0);
    await expect(page.getByText('ELENA VOSS')).toHaveCount(0);

    await page.locator('.left-panel').getByRole('button', { name: 'Cast' }).click();
    await expect(page.locator('.cast-state-group')).toHaveCount(2);
    await expect(page.locator('.cast-state-card')).toHaveCount(5);
    await expect(page.locator('.cast-state-card[data-state-tag="formal_gala"]')).toHaveCount(1);
    await expect(page.locator('.cast-state-card[data-state-tag="rain_drenched"]')).toHaveCount(1);
    await expect(page.locator('.cast-state-card[data-state-tag="travel_cloak"]')).toHaveCount(1);
  });
});
