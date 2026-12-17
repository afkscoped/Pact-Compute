import { expect, test } from '@playwright/test';
import { Admin, enter } from './people';

test('a phone-sized photo is shrunk in the browser and stored', async ({ page, baseURL }) => {
  const admin = await Admin.open(baseURL!);
  try {
    const person = await admin.person('researcher');
    await admin.project([person]);
    await enter(page, person);
    await page.goto('/#/compute/images');
    // 12 megapixels of noise: far over the server's limits of 1 MB and 4 megapixels
    const photo = await page.evaluate(async () => {
      const canvas = document.createElement('canvas');
      canvas.width = 4000; canvas.height = 3000;
      const context = canvas.getContext('2d')!;
      const noise = context.createImageData(500, 500);
      for (let i = 0; i < noise.data.length; i++) noise.data[i] = i % 4 === 3 ? 255 : Math.random() * 256;
      for (let x = 0; x < 4000; x += 500) for (let y = 0; y < 3000; y += 500) context.putImageData(noise, x, y);
      return canvas.toDataURL('image/jpeg', 0.9).split(',')[1];
    });
    const buffer = Buffer.from(photo, 'base64');
    expect(buffer.length).toBeGreaterThan(1_000_000);
    await page.getByLabel('Images', { exact: true }).setInputFiles({ name: 'phone.jpg', mimeType: 'image/jpeg', buffer });
    await page.getByRole('button', { name: 'Upload 1' }).click();
    await expect(page.getByRole('button', { name: /^1 images/ })).toBeVisible();
    const [stored] = await (await page.request.get('/api/v2/inputs')).json();
    expect(stored).toMatchObject({ state: 'ready', count: 1 });
  } finally { await admin.close(); }
});
