// The role guides on the Learn page describe the console as it is: each role finds its own guide selected, every step
// opens a page that role can use, and the things a step names are on that page. Run with scripts/e2e.py.
import { expect, test } from '@playwright/test';
import { Admin, enter } from './people';

const HEADINGS: Record<string, Record<string, string[]>> = {  // role -> page -> headings its guide sends people to
  admin: { '/control': ['Waiting work', 'Alerts board'], '/platform/people': ['Add a person', 'Import a class list'], '/platform/fleet': ['Enroll a real GPU', 'Add simulated capacity'],
    '/control/builder': ['Choose nodes'], '/platform/allocations': ['Grant GPUs'], '/platform/usage': ['Budgets', 'Open disputes'], '/platform/health': ['Problems'] },
  operator: { '/control': ['Waiting work'], '/platform/health': ['Problems'], '/platform/fleet': [], '/control/builder': ['Choose nodes'], '/incidents': [] },
  researcher: { '/compute': ['Credits by project', 'Active work'], '/compute/request': ['What do you want to run?', 'Live quote'], '/platform/workloads': ['Workload list'], '/platform/allocations': ['Request GPUs'] },
  producer: { '/machines': ['Connect a GPU'], '/market': [] },
  consumer: { '/compute/request': ['Live quote'], '/compute': ['Active work', 'Recently finished'], '/credits': [], '/agreements': [], '/market': [], '/bookings': [] },
  reviewer: { '/agreements': [] },
  auditor: { '/control': ['Queue tree', 'Alerts board'], '/platform/people': ['Directory'], '/platform/usage': ['Open disputes', 'Ledger check'], '/platform/workloads': ['Workload list'], '/platform/integrity': ['Findings', 'Audit chain'] },
};

for (const [role, pages] of Object.entries(HEADINGS)) {
  test(`the ${role} guide matches the console`, async ({ page, baseURL }) => {
    const admin = await Admin.open(baseURL!);
    const person = await admin.person(role);
    await admin.project([person]);
    await admin.close();
    await enter(page, person);
    await page.goto('/#/learn');
    const guide = page.locator('section', { has: page.getByRole('heading', { name: 'Guides by role' }) });
    await expect(guide.getByRole('group', { name: 'Role' }).locator('button[aria-pressed="true"]')).toHaveCount(1);
    const links = await guide.getByRole('link', { name: 'Go there' }).evaluateAll(all => all.map(a => a.getAttribute('href')!.slice(1)));
    expect([...new Set(links)].sort()).toEqual(Object.keys(pages).sort());
    for (const [route, headings] of Object.entries(pages)) {
      await page.goto('/#' + route);
      await expect(page.locator('main h1')).toBeVisible();
      await expect(page.locator('main').getByText('Page unavailable.')).toHaveCount(0);
      for (const name of headings) await expect(page.locator('main').getByRole('heading', { name }).first(), `${role} ${route}: ${name}`).toBeVisible();
    }
  });
}
