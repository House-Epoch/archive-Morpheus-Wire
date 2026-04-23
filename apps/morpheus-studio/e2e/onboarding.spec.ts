import { expect, test } from '@playwright/test';
import { onboardingProject } from './fixtures/workflow-fixtures';
import { mockAuthenticatedStudio } from './helpers/auth';
import { buildDesktopProject, mockDesktopBridge } from './helpers/desktop';

test.beforeEach(async ({ page }) => {
  await mockAuthenticatedStudio(page);
});

test('onboarding step 1 gates progression until story input exists', async ({ page }) => {
  const blankOnboardingProject = {
    ...onboardingProject,
    description: '',
  };

  await mockDesktopBridge(page, {
    projects: [
      buildDesktopProject({
        ...blankOnboardingProject,
        projectDir: `/tmp/${blankOnboardingProject.id}`,
      }),
    ],
  });

  await page.goto('/');
  await expect(page.locator('.home-splash')).toHaveCount(0);
  await page.getByTestId(`featured-project-${blankOnboardingProject.id}`).click();

  const nextButton = page.getByTestId('onboarding-next');
  await expect(page.getByTestId('onboarding-wizard')).toBeVisible();
  await expect(nextButton).toBeDisabled();

  await page.getByTestId('onboarding-idea').fill('Build a storm-lit clocktower chase with a sharp sci-fi noir tone.');
  await expect(nextButton).toBeEnabled();

  await nextButton.click();

  await expect(page.getByText('How much creative freedom?')).toBeVisible();
  await expect(page.getByTestId('onboarding-submit')).toBeVisible();
});
