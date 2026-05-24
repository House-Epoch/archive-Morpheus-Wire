import { expect, test } from '@playwright/test';

const demoManifest = {
  version: 1,
  title: 'The Test Gambit',
  summary: 'A compact public project demo used to verify the landing walkthrough.',
  mediaStyle: 'live_clear',
  counts: { cast: 4, locations: 1, props: 1, frames: 2 },
  entities: {
    cast: [
      {
        id: 'cast_1',
        name: 'Ada',
        role: 'cast',
        imageUrl: '/cast-01.jpg',
        thumbnailUrl: '/cast-01.jpg',
        imageKind: 'reference',
      },
      {
        id: 'cast_2',
        name: 'Bela',
        role: 'cast',
        imageUrl: '/cast-02.jpg',
        thumbnailUrl: '/cast-02.jpg',
        imageKind: 'reference',
      },
      {
        id: 'cast_3',
        name: 'Cy',
        role: 'cast',
        imageUrl: '/cast-03.jpg',
        thumbnailUrl: '/cast-03.jpg',
        imageKind: 'reference',
      },
      {
        id: 'cast_4',
        name: 'Dee',
        role: 'cast',
        imageUrl: '/storyboard-01.jpg',
        thumbnailUrl: '/storyboard-01.jpg',
        imageKind: 'reference',
      },
    ],
    locations: [
      {
        id: 'loc_1',
        name: 'Stage',
        role: 'locations',
        imageUrl: '/location-01.jpg',
        thumbnailUrl: '/location-01.jpg',
        imageKind: 'reference',
      },
    ],
    props: [
      {
        id: 'prop_1',
        name: 'Letter',
        role: 'props',
        imageUrl: '/storyboard-02.jpg',
        thumbnailUrl: '/storyboard-02.jpg',
        imageKind: 'reference',
      },
    ],
  },
  timeline: [
    {
      id: 'f_001',
      sequence: 1,
      label: 'Frame 001',
      beat: 'Opening frame for the public walkthrough.',
      imageUrl: '/timeline-01.jpg',
      thumbnailUrl: '/timeline-01.jpg',
      duration: 4,
      castIds: ['cast_1'],
      locationId: 'loc_1',
      propIds: ['prop_1'],
      emotion: 'focused',
      dialogue: [],
      videoPath: 'demo/clip-001.mp4',
      videoUrl: '/demo/clip-001.mp4',
    },
    {
      id: 'f_002',
      sequence: 2,
      label: 'Frame 002',
      beat: 'Second frame for the public walkthrough.',
      imageUrl: '/timeline-02.jpg',
      thumbnailUrl: '/timeline-02.jpg',
      duration: 4,
      castIds: ['cast_2'],
      locationId: 'loc_1',
      propIds: [],
      emotion: 'resolved',
      dialogue: [{ speakerTag: 'Ada', text: 'Keep the frame and line connected.' }],
      videoPath: 'demo/clip-002.mp4',
      videoUrl: '/demo/clip-002.mp4',
    },
  ],
  overviewVideoUrl: '/demo/clip-001.mp4',
  coverImageUrl: '/closing-bg.jpg',
  posterUrl: '/timeline-01.jpg',
};

test.describe('landing featured demo walkthrough', () => {
  test('keeps reference upload animation active and defers offscreen video clips', async ({ page }) => {
    await page.route('**/api/demo/featured', (route) => route.fulfill({ json: demoManifest }));
    await page.route('**/demo/featured/manifest.json', (route) => route.fulfill({ json: demoManifest }));

    await page.goto('/?surface=studio');
    await expect(page.getByText('The Test Gambit').first()).toBeVisible();

    const generatedSlots = page.locator(
      '.featured-demo-tour-reference-grid .featured-demo-card-generating .overflow-media-slot',
    );
    await expect(generatedSlots).toHaveCount(3);
    await expect(generatedSlots.first()).toHaveCSS('animation-name', 'featuredDemoGeneratedImage');

    const receivingSlot = page.locator(
      '.featured-demo-tour-reference-grid .featured-demo-card-receiving .overflow-media-slot',
    );
    await expect(receivingSlot).toHaveCSS('animation-name', 'featuredDemoReceiveImage');

    const generatedImagesLoaded = await generatedSlots.evaluateAll((slots) =>
      slots.every((slot) => {
        const image = slot.querySelector('img');
        return Boolean(image?.complete && image.naturalWidth > 0);
      }),
    );
    expect(generatedImagesLoaded).toBe(true);

    const offscreenVideo = page.getByTestId('featured-demo-video-playthrough').last();
    await expect(offscreenVideo).toHaveAttribute('preload', 'none');
    await expect(offscreenVideo).not.toHaveAttribute('src', /clip-/);
  });
});
