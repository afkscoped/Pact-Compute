// One journey per role through the platform console, and what that role must be refused. Run with scripts/e2e.py.
import { expect, test, type Page } from '@playwright/test';
import { Admin, adminPassword, direct, enter, signIn } from './people';

let admin: Admin;
let errors: string[];
test.beforeEach(async ({ page, baseURL }) => {
  admin = await Admin.open(baseURL!);
  errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => { if (response.status() >= 500) errors.push(response.status() + ' ' + response.url()); });
});
test.afterEach(async () => {
  await admin.close();
  expect(errors).toEqual([]);
});

const nav = (page: Page) => page.getByRole('navigation', { name: 'Primary' });
const next = (page: Page) => page.getByRole('button', { name: /^Next/ }).click();

test('administrator: control room, timeline and building a pool', async ({ page }) => {
  const project = await admin.project();
  await signIn(page, { username: 'admin', password: adminPassword() }, 'operations');
  await expect(page.getByRole('heading', { name: 'Control room', level: 1 })).toBeVisible();
  await expect(page.getByText(project.node, { exact: true })).toBeVisible();  // fleet map
  await expect(page.getByRole('heading', { name: 'Queue tree' })).toBeVisible();
  await expect(page.getByText(project.name, { exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Alerts board' })).toBeVisible();
  await nav(page).getByRole('link', { name: 'Allocation timeline' }).click();
  await expect(page.getByRole('heading', { name: 'Allocation timeline', level: 1 })).toBeVisible();

  await nav(page).getByRole('link', { name: 'Cluster builder' }).click();
  await page.getByRole('checkbox', { name: new RegExp(project.node) }).check();
  await next(page);
  const pool = 'built' + project.pool;
  await page.locator('main select').first().selectOption({ label: 'New pool…' });
  await page.getByLabel(/^New pool name/).fill(pool);
  await next(page);
  await page.getByRole('button', { name: /^Whole GPUs/ }).click();
  await next(page);
  await page.getByLabel('Quota (GPUs), ' + project.name).fill('2');
  await next(page);
  const changes = page.locator('section', { has: page.getByRole('heading', { name: 'Review the changes' }) });
  await expect(changes.getByText('pool ' + pool, { exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Kubernetes YAML' })).toBeVisible();
  expect((await admin.get<{ pool: string }>('/nodes/' + project.node)).pool).toBe(project.pool);  // a preview saves nothing

  await admin.patch(`/projects/${project.id}/quota`, { weight: 5 });  // somebody else changes a quota meanwhile
  await page.getByRole('button', { name: 'Apply changes' }).click();
  await expect(page.getByRole('alert')).toContainText('make a new preview');
  expect((await admin.get<{ pool: string }>('/nodes/' + project.node)).pool).toBe(project.pool);

  await page.getByRole('button', { name: 'New preview' }).click();
  await page.getByRole('button', { name: 'Apply changes' }).click();
  await expect(page.getByRole('heading', { name: 'Saved changes' })).toBeVisible();
  expect((await admin.get<{ pool: string }>('/nodes/' + project.node)).pool).toBe(pool);
});

test('operator: builds a pool, but not quotas, schedulers or accounts', async ({ page }) => {
  const project = await admin.project(), operator = await admin.person('operator');
  await signIn(page, operator, 'operations');
  await nav(page).getByRole('link', { name: 'Cluster builder' }).click();
  await page.getByRole('checkbox', { name: new RegExp(project.node) }).check();
  await next(page);
  await page.locator('main select').first().selectOption(project.pool);
  await expect(page.getByRole('radio', { name: /Kubernetes/ })).toBeDisabled();
  await next(page);
  await page.getByRole('button', { name: /^Whole GPUs/ }).click();
  await next(page);
  await expect(page.getByText('Only an administrator can change quotas.')).toBeVisible();
  await expect(page.getByRole('spinbutton')).toHaveCount(0);
  await next(page);
  await page.getByRole('button', { name: 'Apply changes' }).click();
  await expect(page.getByRole('heading', { name: 'Saved changes' })).toBeVisible();

  const plan = { node_ids: [project.node], pool: project.pool };
  expect(await direct(page, 'POST', '/cluster/build', { ...plan, kubernetes: true })).toBe(403);
  expect(await direct(page, 'POST', '/cluster/build', { ...plan, quotas: [{ project_id: project.id, quota: 1, limit: 2, weight: 1 }] })).toBe(403);
  expect(await direct(page, 'POST', '/users', { username: 'nobody-new', role: 'consumer' })).toBe(403);
  expect(await direct(page, 'PATCH', `/projects/${project.id}/quota`, { quota: 2 })).toBe(403);
  expect(await direct(page, 'PUT', '/settings/cluster', {})).toBe(403);
});

test('researcher: requests a GPU with a live quote and follows it live', async ({ page }) => {
  const researcher = await admin.person('researcher');
  const project = await admin.project([researcher]), other = await admin.project();
  await signIn(page, researcher, 'operations');
  await expect(page.getByRole('heading', { name: 'My compute', level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Live updates on/ })).toBeVisible();
  await nav(page).getByRole('link', { name: 'Request a GPU' }).click();
  await page.getByRole('button', { name: /^GEMM/ }).click();
  await next(page);
  await page.getByRole('button', { name: /^Half a GPU/ }).click();
  await next(page);
  await expect(page.getByRole('combobox', { name: /^Project/ })).toHaveValue(project.id);
  const job = 'burn-' + project.slug;
  await page.getByLabel(/^Name/).fill(job);
  const quote = page.locator('section', { has: page.getByRole('heading', { name: 'Live quote' }) });
  await expect(quote.getByText('Starts now')).toBeVisible();
  await expect(quote.getByText('Pool ' + project.pool, { exact: false })).toBeVisible();
  await next(page);
  await page.getByRole('button', { name: 'Submit workload' }).click();
  await expect(page.getByRole('heading', { name: job, level: 1 })).toBeVisible();
  await nav(page).getByRole('link', { name: 'Overview' }).click();
  await expect(page.locator('main').getByRole('link', { name: new RegExp(job) })).toBeVisible();

  // The ticker names the job as soon as something happens to it, without a reload.
  const jobs = await admin.get<{ id: string; name: string }[]>('/workloads?status=');
  const id = jobs.find(w => w.name === job)!.id;
  await admin.post(`/workloads/${id}/cancel`);
  await page.getByRole('button', { name: /^Live updates on/ }).click();
  await page.getByRole('menuitem', { name: new RegExp(id.slice(0, 8)) }).first().click();
  await expect(page).toHaveURL(new RegExp('/platform/workloads/' + id));

  await expect(page.getByRole('button', { name: 'Control room' })).toHaveCount(0);
  expect(await direct(page, 'GET', '/monitoring')).toBe(403);
  expect(await direct(page, 'GET', '/settings')).toBe(403);
  expect(await direct(page, 'POST', '/workloads', { project_id: other.id, template: 'gemm-burn' })).toBe(403);
  expect(await direct(page, 'POST', '/cluster/build', { node_ids: [project.node], pool: project.pool })).toBe(403);
  expect(JSON.stringify(await (await page.request.get('/api/v2/projects')).json())).not.toContain(other.slug);
});

test('GPU owner: sees only their own machine and how to connect another', async ({ page, context }) => {
  const owner = await admin.person('producer'), neighbour = await admin.person('producer');
  const mine = await admin.machine(owner), theirs = await admin.machine(neighbour);
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await signIn(page, owner, 'producer');
  await expect(page.getByRole('heading', { name: 'My GPUs', level: 1 })).toBeVisible();
  await expect(page.getByText(mine, { exact: true })).toBeVisible();
  await expect(page.getByText(/^GPU 0 · .*RTX 4050/)).toBeVisible();
  await expect(page.getByText(theirs, { exact: true })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Connect a GPU' })).toBeVisible();
  await page.getByRole('listitem').filter({ hasText: 'Check the driver' }).getByRole('button', { name: 'Copy command' }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('nvidia-smi');
  await expect(page.getByRole('button', { name: 'Control room' })).toHaveCount(0);

  expect(await direct(page, 'GET', '/nodes/' + mine)).toBe(200);
  expect(await direct(page, 'GET', '/nodes/' + theirs)).toBe(404);
  expect(await direct(page, 'POST', `/nodes/${mine}/lifecycle`, { target: 'ready' })).toBe(403);
  expect(await direct(page, 'POST', '/nodes/enrollments', { node_id: 'another-pc', name: 'x' })).toBe(403);
  expect(await direct(page, 'GET', '/budgets')).toBe(403);
});

test('auditor: reads every control page and changes nothing', async ({ page }) => {
  const auditor = await admin.person('auditor'), project = await admin.project([auditor]);
  const job = await admin.post<{ id: string; name: string }>('/workloads', { project_id: project.id, template: 'gemm-burn', name: 'audited-' + project.slug });
  await signIn(page, auditor, 'operations');
  await expect(page.getByRole('heading', { name: 'Control room', level: 1 })).toBeVisible();
  await expect(nav(page).getByRole('link', { name: 'Cluster builder' })).toHaveCount(0);
  for (const [link, heading] of [['Allocation timeline', 'Allocation timeline'], ['GPU fleet', 'GPU fleet'], ['Workloads', 'Workloads'], ['Alerts and health', 'Fleet health'],
    ['Quotas and grants', 'Allocations'], ['Usage and budgets', 'Usage and budgets'], ['People and access', 'People and access']]) {
    await nav(page).getByRole('link', { name: link }).click();
    await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
    await expect(page.locator('main').getByText('Loading…')).toHaveCount(0);
    await expect(page.locator('main').getByRole('alert')).toHaveCount(0);
    await expect(page.locator('main').getByRole('button', { name: /^(Submit|Create|Add|Grant|Request|Approve|Revoke|Extend|Drain|Suspend|Acknowledge|Schedule|Import|Cancel|Resume)/ }), link).toHaveCount(0);
  }
  await page.goto('/#/platform/workloads/' + job.id);
  await expect(page.getByRole('heading', { name: job.name, level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: /^(Cancel|Resume)$/ })).toHaveCount(0);

  for (const [method, url, data] of [['POST', '/workloads', { project_id: project.id, template: 'gemm-burn' }], ['POST', `/workloads/${job.id}/cancel`], ['POST', `/workloads/${job.id}/resume`],
    ['POST', '/grants/request', { project_id: project.id, pool: project.pool, hours: 1 }], ['POST', `/projects/${project.id}/members`, { username: 'admin' }],
    ['POST', `/nodes/${project.node}/lifecycle`, { target: 'maintenance' }], ['POST', '/cluster/build', { node_ids: [project.node], pool: project.pool }], ['PUT', '/settings/cluster', {}]] as const)
    expect(await direct(page, method, url, data), `${method} ${url}`).toBe(403);
});

test('an account keeps its own home after a reload and cannot open another role\'s page by address', async ({ page }) => {
  const researcher = await admin.person('researcher');
  await enter(page, researcher);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'My compute', level: 1 })).toBeVisible();
  await page.goto('/#/control/builder');
  await expect(page.getByText('This page is not part of the researcher role.', { exact: false })).toBeVisible();
  await expect(page.getByRole('checkbox')).toHaveCount(0);
});

test('researcher previews two half shares and reopens the simulated batch', async ({ page }) => {
  const person = await admin.person('researcher');
  const project = await admin.project([person]);
  await admin.post('/nodes/simulated', { node_id: project.node + 'b', pool: project.pool, count: 1, sharing: 'fraction' });
  await enter(page, person);
  await nav(page).getByRole('link', { name: 'Cluster and slicing' }).click();
  await page.getByText('Simulated time sharing on one GPU').click();
  await page.getByLabel('Target quantum').selectOption('250');
  await page.getByLabel('Service weights').selectOption('3');
  await expect(page.getByText(/Jain fairness/)).toBeVisible();
  await page.getByText('Distribute a synthetic embedding batch').click();
  await page.getByRole('combobox', { name: 'Pool', exact: true }).selectOption(project.pool);
  await page.getByLabel('GPU per worker').selectOption('fraction-0.5');
  await page.getByRole('button', {name:'Preview distribution'}).click();
  await expect(page.getByText(/rows 8–15/)).toBeVisible();
  expect(await admin.get('/workloads?project=' + project.id)).toEqual([]);
  await page.getByRole('button', {name:'Submit simulated batch'}).click();
  await page.getByRole('link', {name:/^Batch .* rows 0-7/}).click();
  await expect(page.getByText('Simulation produces no embedding files.')).toBeVisible();
  await expect(page.getByRole('link', {name:'Rows 8–15'})).toBeVisible();
});

test('administrator closes simulated work and sees a persisted sandbox refund', async ({ page }) => {
  const project = await admin.project();
  const job = await admin.post<{id:string}>('/workloads', {project_id:project.id, pool:project.pool,
    template:'embeddings', params:{images:12,sim_seconds:2}});
  await signIn(page, {username:'admin',password:adminPassword()}, 'operations');
  await page.goto('/#/platform/workloads/'+job.id);
  await page.getByText(/Work journal sandbox/).click({timeout:45000});
  await page.getByRole('button',{name:'Record sandbox close'}).click();
  await expect(page.getByText(/12 accepted .* 0 refunded/)).toBeVisible();
  await page.getByLabel(/Refund the first N rows/).fill('5');
  await page.getByRole('button',{name:'Record sandbox reversal'}).click();
  await expect(page.getByText(/12 accepted .* 5 refunded/)).toBeVisible();
  await page.reload();
  await page.getByText(/Work journal sandbox/).click();
  await expect(page.getByText(/released 0, net 70000/)).toBeVisible();
});

test('billing inspector shows delayed or missing evidence without inventing steps', async ({page}) => {
  const project = await admin.project();
  const job = await admin.post<{id:string}>('/workloads', {project_id:project.id, pool:project.pool,
    template:'embeddings', params:{images:12,sim_seconds:2}});
  await signIn(page, {username:'admin',password:adminPassword()}, 'operations');
  await page.route('**/api/v2/workloads/'+job.id+'/verify', async route=>{
    const response = await route.fetch();
    const json = await response.json();
    json.statement.window_count = 2;
    json.statement.outside_windows = 1;
    json.statement.window_trace = [
      {start:10,end:20,status:'verified',sequences:[1,2],step_change:3,billable_mc:600,new_cents:0,carry_mc:600},
      {start:20,end:30,status:'unverified',sequences:[],step_change:null,billable_mc:0,new_cents:0,carry_mc:600},
    ];
    await route.fulfill({response,json});
  });
  await page.goto('/#/platform/workloads/'+job.id);
  await page.getByText('Trace this bill',{exact:true}).click();
  await expect(page.getByText(/Receipt sequences received here: none.*unknown/)).toBeVisible();
  await page.getByLabel('Inspect a billing window').selectOption('10');
  await expect(page.getByText(/Receipt sequences received here: 1, 2.*attempt: 3/)).toBeVisible();
  await expect(page.getByText(/leaves 600 millicents/)).toBeVisible();
});
