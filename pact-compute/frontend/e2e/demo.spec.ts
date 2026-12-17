import { expect, test } from '@playwright/test';
import { adminPassword, signIn } from './people';

test('walkthrough separates the model, archive and journal', async ({ page }) => {
  await signIn(page, { username: 'admin', password: adminPassword() }, 'operations');
  await page.goto('/#/lab/demo');
  await expect(page.getByText('8.5 cr', { exact:true })).toBeVisible();
  await expect(page.getByText(/21 jobs accrued 7239/)).toBeVisible();
  await expect(page.getByText(/journal balanced/)).toBeVisible();
  await page.getByRole('button', {name:'All rejected'}).click();
  await expect(page.getByText('Net charge', {exact:false}).first()).toContainText('0');
  await page.getByRole('button', {name:'Full refund'}).click();
  await expect(page.getByText(/reverse 90 accepted/)).toBeVisible();
  await page.getByText(/CLI reference/).click();
  await expect(page.getByText(/usage: pact submit/)).toBeVisible();
});
