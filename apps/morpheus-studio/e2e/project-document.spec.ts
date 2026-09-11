import { test, expect } from '@playwright/test';

test('persisted film and comic retain event cards while authored dialogue enriches', async ({ page }) => {
  await page.goto('/e2e/fixtures/project-document.html');
  const events = page.getByTestId('project-event');
  await expect(events).toHaveCount(5);
  await expect(page.locator('[data-dialogue-id]')).toHaveCount(3);
  await expect(page.getByText('Dialogue is still being written.')).toHaveCount(0);
  await page.getByRole('button', {name: 'Partial film', exact: true}).click();
  await expect(events).toHaveCount(2);
  await expect(page.locator('[data-dialogue-id]')).toHaveCount(0);
  await events.first().evaluate(node => node.setAttribute('data-retained-proof', 'yes'));
  await page.getByRole('button', {name: 'Enrich film', exact: true}).click();
  await expect(events.first()).toHaveAttribute('data-retained-proof', 'yes');
  await expect(page.locator('[data-dialogue-id]')).toHaveCount(2);
  await page.getByRole('button', {name: 'Completed comic', exact: true}).click();
  await expect(page.getByRole('navigation', {name: 'Project journey'})).toContainText('Pages');
  await expect(page.getByRole('navigation', {name: 'Project journey'})).not.toContainText('Video');
  await expect(events).toHaveCount(2);
  await page.setViewportSize({width: 390, height: 844});
  await expect(events.first()).toBeVisible();
  await expect(page.getByText('Dialogue is still being written.')).toHaveCount(0);
});
