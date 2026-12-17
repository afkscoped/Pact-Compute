// Run only against the two isolated presenter profiles. Never log sign-in or image data.
import { chromium } from 'playwright';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

const browser = await chromium.launch({channel:'msedge', headless:true});
try {
  for (const [profile,port] of [['independent',8771],['replay',8773]]) {
    const origin = 'http://127.0.0.1:'+port;
    const context = await browser.newContext({serviceWorkers:'block'});
    const page = await context.newPage();
    let external = 0, errors = 0;
    page.setDefaultTimeout(120000);
    await context.route('**/*',route=>{
      if (new URL(route.request().url()).origin===origin) return route.continue();
      external++;
      return route.abort();
    });
    page.on('pageerror',()=>errors++);
    const health = await (await context.request.get(origin+'/api/health',{maxRedirects:0})).json();
    assert.equal(health.demo_profile,profile);
    const results = [];
    for (const [user,workspace,file] of [['admin','operations','local'],['priya','consumer','platform'],
      ['demo-producer','producer','market'],['demo-consumer','consumer','market'],['demo-reviewer','operations','market']]) {
      await page.goto(origin+'/?start=sign-in');
      await page.getByRole('combobox',{name:'Workspace'}).selectOption(workspace);
      await page.getByLabel('Username',{exact:true}).fill(user);
      const accounts = JSON.parse(readFileSync(new URL('../.local/'+profile+'/'+file+'-credentials.json',import.meta.url)));
      await page.getByLabel('Password',{exact:true}).fill(accounts[user==='admin'?'admin_password':user]);
      await page.getByRole('button',{name:'Sign in',exact:true}).click();
      await page.getByRole('navigation',{name:'Primary'}).waitFor();
      await page.goto(origin+'/#/lab/demo');
      const classify = async button => {
        const pending = page.waitForResponse(r=>r.url()===origin+'/api/v2/inputs/cpu');
        await page.getByRole('button',{name:button}).click();
        const response = await pending;
        assert.equal(response.status(),200);
        const data = await response.json();
        assert.equal(data.device,'cpu');
        assert.equal(data.drops.length,16);
        assert.equal(data.predictions.length,5);
        assert.ok(data.drops.some(d=>Math.abs(d)>0));
        await page.getByRole('button',{name:'Hide explanation'}).waitFor();
        await page.getByRole('button',{name:/row 1, column 1 score drop/}).click();
        const explanation = page.getByText(/Replacing row 1, column 1/);
        await explanation.waitFor();
        const initial = data.predictions[0].probability;
        const expected = 'from '+(initial*100).toFixed(2)+'% to '+((initial-data.drops[0])*100).toFixed(2)+'%';
        assert.ok((await explanation.innerText()).includes(expected));
        assert.ok((await page.getByRole('heading',{name:'Live image classification'}).count())===1);
        await page.getByRole('button',{name:'Clear image'}).click();
        await page.getByRole('button',{name:'Hide explanation'}).waitFor({state:'hidden'});
        return data;
      };
      const data = await classify('Classify sample clock');
      results.push({user,top:data.predictions[0],batch_ms:data.model_ms,server_ms:data.server_ms});
      if (user==='admin') {
        // Use a synthetic fixture for the file picker too, never a personal photo.
        await page.getByLabel('Choose photo').setInputFiles({name:'fixture.png',mimeType:'image/png',
          buffer:Buffer.from(data.crop,'base64')});
        await classify('Classify my photo');
      }
    }
    assert.equal(errors,0);
    assert.equal(external,0);
    console.log(JSON.stringify({profile,external,errors,upload:true,results}));
    await context.close();
  }
} catch (error) {
  console.error('CPU preflight failed:',error.name,'at',error.stack?.split('\n').find(line=>line.trim().startsWith('at ')&&line.includes('check-cpu.mjs'))?.trim());
  process.exitCode=1;
} finally { await browser.close(); }
