// Automated accessibility checks (axe, WCAG 2.2 A and AA) of the platform console in both themes, at desktop and phone
// width, plus reflow at 320 px and keyboard focus. Fails on any serious or critical problem. Run with scripts/e2e.py.
import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { Admin, adminPassword, enter, type Person } from './people';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'];
const DESKTOP = { width: 1440, height: 1050 }, PHONE = { width: 390, height: 844 };
let admin: Admin;
test.beforeEach(async ({ page, baseURL }) => {
  admin = await Admin.open(baseURL!);
  await page.emulateMedia({ reducedMotion: 'reduce' });  // no half-finished colour transitions in the contrast check
});
test.afterEach(() => admin.close());

async function settled(page: Page) {
  await expect(page.locator('main h1').or(page.getByRole('heading', { name: 'Welcome back' })).first()).toBeVisible();
  await expect(page.locator('main').getByText(/^(Loading|Pricing|Checking)\b.*…$/)).toHaveCount(0);
}

/** axe in both themes at each width, and no sideways scrolling at 320 px. */
async function check(page: Page, name: string, sizes = [DESKTOP, PHONE]) {
  await settled(page);
  const start = await page.evaluate(() => document.documentElement.dataset.theme);
  for (const size of sizes) {
    await page.setViewportSize(size);
    for (const theme of ['dark', 'light']) {
      await page.evaluate(t => { document.documentElement.dataset.theme = t; }, theme);
      // Colours fade, and one fade can start the next: wait until nothing but endless animations is left.
      await expect.poll(() => page.evaluate(() => document.getAnimations().filter(a => a.playState === 'running' && a.effect?.getTiming().iterations !== Infinity).length)).toBe(0);
      const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
      const found = violations.map(v => `${v.impact} ${v.id}: ${v.nodes.slice(0, 3).map(n => `${n.target.join(' ')} (${(n.any[0] ?? n.all[0] ?? n.none[0])?.message ?? ''})`).join(' | ')}`);
      console.log(`    axe ${name} ${size.width} ${theme}: ${violations.length ? found.join('\n        ') : 'clean'}`);
      expect.soft(violations.filter(v => v.impact === 'serious' || v.impact === 'critical').map(v => v.id), `${name} at ${size.width} px, ${theme}`).toEqual([]);
    }
  }
  await page.setViewportSize({ width: 320, height: 800 });
  await expect.soft.poll(() => page.evaluate(() => document.documentElement.scrollWidth), { message: name + ' scrolls sideways at 320 px' }).toBeLessThanOrEqual(320);
  await page.setViewportSize(sizes[0]);
  await page.evaluate(t => { document.documentElement.dataset.theme = t!; }, start);
}
const open = (page: Page, route: string) => page.goto('/#' + route);
const next = (page: Page) => page.getByRole('button', { name: /^Next/ }).click();
const asAdmin = (page: Page) => enter(page, { username: 'admin', password: adminPassword() });

test('sign-in page', async ({ page }) => {
  await page.goto('/');
  await check(page, 'sign-in');
});

test('home of every workspace', async ({ page }) => {
  const people: [Person, string, string][] = [];
  const researcher = await admin.person('researcher'), owner = await admin.person('producer');
  const project = await admin.project([researcher]);
  await admin.post('/workloads', { project_id: project.id, template: 'gemm-burn', name: 'shown-' + project.slug });
  await admin.machine(owner);
  people.push([researcher, '/compute', 'My compute'], [owner, '/machines', 'My GPUs']);
  for (const [person, route, name] of people) {
    await enter(page, person);
    await open(page, route);
    await check(page, name);
  }
  await asAdmin(page);
  await open(page, '/control');
  await check(page, 'Control room');
  await open(page, '/lab');
  await check(page, 'Lab');
});

test('Request a GPU, every step', async ({ page }) => {
  const researcher = await admin.person('researcher');
  await admin.project([researcher]);
  await enter(page, researcher);
  await open(page, '/compute/request');
  await expect(page.getByText(/Project credits available/)).toBeVisible();  // the quote has arrived
  for (const step of ['workload', 'size', 'time', 'review']) {
    await check(page, 'Request a GPU: ' + step);
    if (step !== 'review') await next(page);
  }
});

test('Private images, from upload to deletion', async ({ page }) => {
  const researcher = await admin.person('researcher');
  await admin.project([researcher]);
  await enter(page, researcher);
  await open(page, '/compute/images');
  await expect(page.getByText('No images yet')).toBeVisible();
  await check(page, 'Private images: empty');
  await page.getByRole('button', { name: 'Use sample drawings' }).click();
  await expect(page.getByRole('heading', { name: 'Image results' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'Not done' }).first()).toBeVisible();
  await expect(page.getByRole('link', { name: 'Download result' })).toHaveCount(0);  // nothing has run
  await expect(page.getByRole('button', { name: /^Run on/ })).toBeDisabled();  // no machine, no consent
  await check(page, 'Private images: stored');
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Delete images' }).click();
  await expect(page.getByText('The images are deleted. Their file names stay with the result.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Delete images' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Choose machines' })).toHaveCount(0);  // a deleted set cannot be run
});

test('Checks and studies, and the checks of one job', async ({ page }) => {
  const researcher = await admin.person('researcher'), project = await admin.project([researcher]);
  const job = await admin.post<{ id: string }>('/workloads', { project_id: project.id, template: 'gemm-burn' });
  await enter(page, researcher);
  await open(page, '/lab/checks');
  await expect(page.getByRole('table', { name: 'Ways to share one simulated card' })).toBeVisible({ timeout: 60_000 });
  await expect(page.locator('summary', { hasText: 'RQ5' })).toBeVisible({ timeout: 60_000 });
  await page.locator('summary', { hasText: 'RQ3' }).click();
  await page.getByRole('button', { name: 'Read the rule' }).click();
  await expect(page.getByText(/not supported\./)).toBeVisible();
  await check(page, 'Checks and studies');
  await open(page, '/platform/workloads/' + job.id);
  await expect(page.getByRole('table', { name: 'Verification layers of this job' })).toBeVisible();
  await check(page, 'Six checks of a job');
});

test('Cluster builder, every step', async ({ page }) => {
  const project = await admin.project();
  await asAdmin(page);
  await open(page, '/control/builder');
  await check(page, 'Cluster builder: nodes');
  await page.getByRole('checkbox', { name: new RegExp(project.node) }).check();
  await next(page);
  await page.locator('main select').first().selectOption(project.pool);
  await check(page, 'Cluster builder: pool');
  await next(page);
  await page.getByRole('button', { name: /^MIG slices/ }).click();
  await page.getByRole('button', { name: 'Add slice 3g.40gb' }).click();
  await page.locator('summary', { hasText: 'set single GPUs' }).click();
  await check(page, 'Cluster builder: layout');
  await next(page);
  await check(page, 'Cluster builder: quotas');
  await next(page);
  await expect(page.getByRole('heading', { name: 'Kubernetes YAML' })).toBeVisible();
  await check(page, 'Cluster builder: review');
  await page.getByRole('button', { name: 'Apply changes' }).click();
  await expect(page.getByRole('heading', { name: 'Saved changes' })).toBeVisible();
  await check(page, 'Cluster builder: saved');
});

test('the other Control pages', async ({ page }) => {
  const researcher = await admin.person('researcher'), project = await admin.project([researcher]);
  const job = await admin.post<{ id: string }>('/workloads', { project_id: project.id, template: 'gemm-burn' });
  const soon = Date.now() / 1000 + 7200;
  await admin.post('/grants', { project_id: project.id, pool: project.pool, count: 1, hours: 1 });
  await admin.post('/grants', { project_id: project.id, pool: project.pool, count: 1, hours: 2, starts_at: soon });
  await enter(page, researcher);  // a request comes from a member of the project
  expect((await page.request.post('/api/v2/grants/request', { data: { project_id: project.id, pool: project.pool, count: 1, hours: 2, starts_at: soon } })).ok()).toBeTruthy();
  await asAdmin(page);
  await open(page, '/control/timeline');
  await check(page, 'Allocation timeline');
  for (const [route, name] of [['/platform/fleet', 'GPU fleet'], ['/platform/workloads', 'Workloads'], ['/platform/workloads/' + job.id, 'Workload detail'], ['/platform/health', 'Fleet health'],
    ['/platform/allocations', 'Allocations'], ['/platform/usage', 'Usage and budgets'], ['/platform/people', 'People and access']]) {
    await open(page, route);
    await check(page, name, [DESKTOP]);
  }
});

test('phone menu keeps keyboard focus inside and gives it back', async ({ page }) => {
  await asAdmin(page);
  await page.setViewportSize(PHONE);
  const opener = page.getByRole('button', { name: 'Open navigation' });
  await opener.focus();
  await page.keyboard.press('Enter');
  const menu = page.getByRole('dialog', { name: 'Navigation menu' });
  await expect(menu).toBeVisible();
  for (let i = 0; i < 25; i++) {
    await page.keyboard.press('Tab');
    expect(await menu.evaluate(node => node.contains(document.activeElement))).toBe(true);
  }
  await page.keyboard.press('Escape');
  await expect(menu).toBeHidden();
  await expect(opener).toBeFocused();
});
