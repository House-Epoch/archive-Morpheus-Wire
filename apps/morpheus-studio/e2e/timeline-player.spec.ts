import { expect, test, type Page } from '@playwright/test';

/**
 * Timeline clip player (ADR-008): play-through, repeat, single mode, the
 * transport row and keyboard control, driven against the real TimelineBar and
 * store mounted by `e2e/fixtures/timeline-player.html` with three two-second
 * fixture clips. No backend, no session.
 */

test.use({
  // The clip fixtures carry an audio track. The player must start them on the
  // user's click; give the headless browser the same allowance a real one
  // grants after a gesture so the assertions test the player, not the policy.
  launchOptions: { args: ['--autoplay-policy=no-user-gesture-required'] },
});

async function mountPlayer(page: Page, query = '') {
  const consoleErrors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') {
      consoleErrors.push(message.text());
    }
  });
  page.on('pageerror', (error) => {
    consoleErrors.push(`pageerror: ${error.message}`);
  });
  // The harness has no gateway; answer the notify-preference read the bell
  // makes so the only console output under test is the player's own.
  await page.route('**/bridge/**', (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: '{}',
  }));
  await page.goto(`/e2e/fixtures/timeline-player.html${query}`);
  await expect(page.getByTestId('timeline-bar')).toBeVisible();
  await expect(page.getByTestId('timeline-video-playthrough')).toBeVisible();
  return consoleErrors;
}

const activeVideo = (page: Page) => page.locator('video.timeline-clip-player.is-active');
const clipTitle = (page: Page) => page.locator('.timeline-clip-modal-header h3');
const status = (page: Page) => page.getByTestId('timeline-clip-status');

test.describe('timeline clip player', () => {
  test('header camera toggle starts play-through and walks every clip to the end', async ({ page }) => {
    const errors = await mountPlayer(page);

    const headerToggle = page.getByTestId('timeline-video-playthrough');
    await expect(headerToggle).toHaveAttribute('aria-pressed', 'false');
    await headerToggle.click();

    await expect(headerToggle).toHaveAttribute('aria-pressed', 'true');
    await expect(headerToggle).toHaveClass(/is-playthrough/);
    await expect(clipTitle(page)).toHaveText('Clip 1 / 3');
    await expect(status(page)).toHaveText('Playing through');
    await expect(page.getByTestId('timeline-clip-playback-mode')).toHaveClass(/is-playthrough/);
    await expect.poll(() => activeVideo(page).evaluate((node) => !(node as HTMLVideoElement).paused), {
      timeout: 8_000,
    }).toBe(true);

    await expect(clipTitle(page)).toHaveText('Clip 2 / 3', { timeout: 8_000 });
    await expect(clipTitle(page)).toHaveText('Clip 3 / 3', { timeout: 8_000 });
    await expect(status(page)).toHaveText('Sequence finished', { timeout: 8_000 });
    await expect(page.getByRole('button', { name: 'Replay from the first clip' })).toBeVisible();

    await page.getByRole('button', { name: 'Replay from the first clip' }).click();
    await expect(clipTitle(page)).toHaveText('Clip 1 / 3');
    await expect(status(page)).toHaveText('Playing through');

    expect(errors).toEqual([]);
  });

  test('repeat replays one clip and single mode stops after it', async ({ page }) => {
    const errors = await mountPlayer(page);

    await page.getByRole('button', { name: 'Play video clip #2' }).click();
    await expect(clipTitle(page)).toHaveText('Clip 2 / 3');
    await expect(status(page)).toHaveText('Single clip');

    const repeat = page.getByTestId('timeline-clip-repeat');
    await repeat.click();
    await expect(repeat).toHaveAttribute('aria-pressed', 'true');
    await expect(status(page)).toHaveText('Repeating clip');
    await expect.poll(() => activeVideo(page).evaluate((node) => !(node as HTMLVideoElement).paused), {
      timeout: 8_000,
    }).toBe(true);

    // Past one clip length the same clip is still the active one and playing.
    await page.waitForTimeout(3_200);
    await expect(clipTitle(page)).toHaveText('Clip 2 / 3');
    await expect(status(page)).toHaveText('Repeating clip');
    expect(await activeVideo(page).evaluate((node) => (node as HTMLVideoElement).paused)).toBe(false);

    await repeat.click();
    await expect(status(page)).toHaveText('Single clip');
    await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeVisible({ timeout: 8_000 });
    await expect(clipTitle(page)).toHaveText('Clip 2 / 3');

    expect(errors).toEqual([]);
  });

  test('transport, scrubber and keyboard drive the sequence', async ({ page }) => {
    const errors = await mountPlayer(page);

    await page.getByRole('button', { name: 'Play video clip #1' }).click();
    await expect(clipTitle(page)).toHaveText('Clip 1 / 3');

    const scrubber = page.getByRole('group', { name: 'Clip sequence' });
    await expect(scrubber.getByRole('button')).toHaveCount(3);
    await expect(page.locator('.timeline-clip-clock')).toHaveText(/0:0\d \/ 0:06/);

    await page.getByRole('button', { name: 'Next clip', exact: true }).click();
    await expect(clipTitle(page)).toHaveText('Clip 2 / 3');
    await page.getByRole('button', { name: 'Previous clip', exact: true }).click();
    await expect(clipTitle(page)).toHaveText('Clip 1 / 3');
    await expect(page.getByRole('button', { name: 'Previous clip', exact: true })).toBeDisabled();

    await scrubber.getByRole('button', { name: 'Clip 3' }).click();
    await expect(clipTitle(page)).toHaveText('Clip 3 / 3');
    await expect(page.getByRole('button', { name: 'Next clip', exact: true })).toBeDisabled();
    await expect(scrubber.getByRole('button', { name: 'Clip 3' })).toHaveAttribute('aria-current', 'true');

    await page.keyboard.press('ArrowLeft');
    await expect(clipTitle(page)).toHaveText('Clip 2 / 3');

    await expect.poll(() => activeVideo(page).evaluate((node) => !(node as HTMLVideoElement).paused), {
      timeout: 8_000,
    }).toBe(true);
    await page.keyboard.press('Space');
    await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeVisible();
    expect(await activeVideo(page).evaluate((node) => (node as HTMLVideoElement).paused)).toBe(true);
    await page.keyboard.press('Space');
    await expect(page.getByRole('button', { name: 'Pause', exact: true })).toBeVisible();

    await page.keyboard.press('r');
    await expect(page.getByTestId('timeline-clip-repeat')).toHaveAttribute('aria-pressed', 'true');
    await page.keyboard.press('Escape');
    await expect(page.locator('.timeline-clip-modal')).toHaveCount(0);

    expect(errors).toEqual([]);
  });

  test('play-through waits for a clip that is still rendering instead of skipping it', async ({ page }) => {
    const errors = await mountPlayer(page, '?pendingThird=1');

    await page.getByRole('button', { name: 'Play video clip #2' }).click();
    await page.getByTestId('timeline-clip-playback-mode').click();
    await expect(status(page)).toHaveText('Playing through');
    await expect.poll(() => activeVideo(page).evaluate((node) => !(node as HTMLVideoElement).paused), {
      timeout: 8_000,
    }).toBe(true);

    await expect(status(page)).toHaveText('Waiting for the next clip to render', { timeout: 8_000 });
    await expect(clipTitle(page)).toHaveText('Clip 2 / 3');
    await expect(page.getByRole('group', { name: 'Clip sequence' }).getByRole('button', { name: /Clip 3/ })).toBeDisabled();

    expect(errors).toEqual([]);
  });
});
