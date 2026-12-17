import { expect, test } from '@playwright/test';
import { Admin, adminPassword, enter } from './people';

test('admin assigns existing researchers without changing their global role', async ({page,baseURL})=>{
  const admin = await Admin.open(baseURL!);
  try {
    const project = await admin.project();
    const person = await admin.person('researcher');
    await enter(page,{username:'admin',password:adminPassword()});
    await page.goto('/#/platform/people');
    await expect(page.getByText(/department, projects/)).toHaveCount(0);
    await page.getByLabel('Target project',{exact:true}).selectOption(project.id);
    await page.getByLabel('Active researcher',{exact:true}).selectOption(person.username);
    await page.getByRole('button',{name:'Add project member'}).click();
    await expect(page.getByText(person.username+' (member)',{exact:true})).toBeVisible();
    await expect(page.getByRole('button',{name:'Add project member'})).toBeDisabled();
    await enter(page,person);
    const projects = await (await page.request.get('/api/v2/projects')).json();
    expect(projects.some((p:{id:string;role:string})=>p.id===project.id && p.role==='member')).toBeTruthy();
    expect((await page.request.get('/api/v2/users')).status()).toBe(403);
  } finally { await admin.close(); }
});
