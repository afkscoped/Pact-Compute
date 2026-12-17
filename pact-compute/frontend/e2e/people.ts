// Accounts and data for the browser tests. Every call creates new, uniquely named things, so tests depend on neither
// their order nor each other. Only for a throwaway server (scripts/e2e.py): passwords are the temporary ones it issues.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { expect, request, type APIRequestContext, type Page } from '@playwright/test';

export type Person = { id: string; username: string; password: string; role: string };
const unique = (prefix: string) => prefix + Math.random().toString(36).slice(2, 10);

export function adminPassword(): string {
  const state = process.env.PACT_STATE_DIR || path.resolve('..', '.local');
  return JSON.parse(readFileSync(path.join(state, 'local-credentials.json'), 'utf8')).admin_password;
}

async function ok<T>(response: Awaited<ReturnType<APIRequestContext['get']>>): Promise<T> {
  expect(response.ok(), `${response.url()} answered ${response.status()}`).toBeTruthy();
  return response.json();
}

/** An administrator's API session, separate from the browser page under test. */
export class Admin {
  private constructor(private api: APIRequestContext) {}

  static async open(baseURL: string) {
    const api = await request.newContext({ baseURL });
    await ok(await api.post('/api/v2/auth/login', { data: { username: 'admin', password: adminPassword() } }));
    return new Admin(api);
  }
  close() { return this.api.dispose(); }
  get<T>(url: string) { return this.api.get('/api/v2' + url).then(r => ok<T>(r)); }
  post<T>(url: string, data?: unknown) { return this.api.post('/api/v2' + url, { data }).then(r => ok<T>(r)); }
  patch<T>(url: string, data: unknown) { return this.api.patch('/api/v2' + url, { data }).then(r => ok<T>(r)); }

  async person(role: string): Promise<Person> {
    const username = unique(role.slice(0, 5));
    const made = await this.post<{ id: string; temporary_password: string }>('/users', { username, role });
    return { id: made.id, username, password: made.temporary_password, role };
  }

  /** A funded project with its own pool of two simulated GPUs. */
  async project(members: Person[] = []) {
    const slug = unique('lab'), pool = unique('pool'), node = unique('sim');
    const department = await this.post<{ id: string }>('/departments', { slug: unique('dep'), name: 'Department ' + slug });
    await this.post('/nodes/simulated', { node_id: node, pool, gpu: 'a100-80-pcie', count: 2, sharing: 'fraction' });
    const project = await this.post<{ id: string }>('/projects', { department_id: department.id, slug, name: 'Project ' + slug, quota: 1, limit: 2, pool });
    await this.post(`/credits/projects/${project.id}/fund`, { credits: 100 });
    for (const member of members) await this.post(`/projects/${project.id}/members`, { username: member.username });
    return { id: project.id, slug, name: 'Project ' + slug, pool, node };
  }

  /** A machine as the agent would register it. The hardware is made up; it exists only in the test database. */
  async machine(owner: Person) {
    const node = unique('pc');
    const { enrollment_token } = await this.post<{ enrollment_token: string }>('/nodes/enrollments', { node_id: node, name: node, pool: unique('own'), owner: owner.username });
    const { node_token } = await this.post<{ node_token: string }>('/agent/enroll', { token: enrollment_token,
      inventory: { os: 'Test OS', driver_version: 'test', gpus: [{ index: 0, name: 'NVIDIA GeForce RTX 4050 Laptop GPU', memory_mib: 6144 }] } });
    const sync = await this.api.post('/api/v2/agent/sync', { headers: { Authorization: 'Bearer ' + node_token }, data: {} });
    expect(sync.ok()).toBeTruthy();
    return node;
  }
}

/** Sign in without the form, for tests about something else (the form allows 12 sign-ins a minute). */
export async function enter(page: Page, person: { username: string; password: string }) {
  const response = await page.request.post('/api/v2/auth/login', { data: { username: person.username, password: person.password } });
  expect(response.status()).toBe(200);
  await page.goto('/');
  await expect(page.locator('main h1')).toBeVisible();
}

/** Sign in through the form, as people do. */
export async function signIn(page: Page, person: { username: string; password: string }, workspace: 'operations' | 'producer' | 'consumer') {
  await page.goto('/');
  await page.getByRole('combobox', { name: 'Workspace' }).selectOption(workspace);
  await page.getByLabel('Username', { exact: true }).fill(person.username);
  await page.getByLabel('Password', { exact: true }).fill(person.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('navigation', { name: 'Primary' })).toBeVisible();
}

export async function signOut(page: Page, username: string) {
  await page.getByRole('button', { name: 'Account menu for ' + username }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();
}

/** Status of a direct API call with the page's own session, to check that the server itself refuses. */
export const direct = (page: Page, method: string, url: string, data?: unknown) =>
  page.request.fetch('/api/v2' + url, { method, data }).then(r => r.status());
