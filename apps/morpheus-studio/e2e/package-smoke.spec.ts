import { expect, test } from '@playwright/test';

test('frozen Story Atom graph walks every Studio gate without provider work @package-smoke', async ({ page }) => {
  const consoleErrors: string[] = [];
  const failedRequests: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  page.on('requestfailed', (request) => {
    failedRequests.push(`${request.method()} ${request.url()} ${request.failure()?.errorText ?? ''}`);
  });

  const responsePromise = page.waitForResponse('**/api/dev/storyatom-package-smoke');
  await page.goto('/?package-smoke=1');
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  const payload = await response.json();
  expect(payload).toMatchObject({
    packageCount: 327,
    providerCalls: 0,
    billingWrites: 0,
    mediaExecution: 'disabled',
  });

  await expect(page.getByTestId('package-smoke-studio')).toBeVisible();
  await expect(page.getByText('327')).toBeVisible();
  await expect(page.getByText('0', { exact: true })).toHaveCount(2);

  const next = page.getByTestId('package-smoke-next');
  for (let index = 1; index < payload.snapshots.length; index += 1) {
    await next.click();
    const expectedMoment = String(payload.snapshots[index].moment)
      .replaceAll('_', ' ')
      .replace(/\b\w/g, (character) => character.toUpperCase());
    await expect(page.getByTestId('package-smoke-moment')).toHaveText(expectedMoment);
  }
  await expect(page.getByTestId('package-smoke-moment')).toContainText('Export Complete');
  await expect(next).toBeDisabled();
  await expect(next).toContainText('Walkthrough complete');

  expect(failedRequests).toEqual([]);
  expect(consoleErrors).toEqual([]);
});
