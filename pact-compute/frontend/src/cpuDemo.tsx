import { useState } from 'react';
import { Card } from './ui';
import { send } from './v2';

type Result = {
  model:string; weights:string; crop:string; model_ms:number; server_ms:number; drops:number[];
  predictions:{label:string;probability:number}[];
};
const percent = (value:number) => (100*value).toFixed(2);
const position = (i:number) => 'row '+(1+Math.floor(i/4))+', column '+(1+i%4);

async function prepare(file?:File) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 512;
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = '#f4f4ee';
  ctx.fillRect(0,0,512,512);
  if (file) {
    if (!['image/png','image/jpeg','image/webp'].includes(file.type) || file.size>12000000)
      throw new Error('Choose a PNG, JPEG or WebP up to 12 MB.');
    const bitmap = await createImageBitmap(file);
    const size = Math.min(bitmap.width,bitmap.height);
    ctx.drawImage(bitmap,(bitmap.width-size)/2,(bitmap.height-size)/2,size,size,0,0,512,512);
    bitmap.close();
  } else {
    // Locally drawn clock. The model never receives a label or filename.
    ctx.translate(256,256);
    ctx.fillStyle = '#fafafa';
    ctx.strokeStyle = '#23252b';
    ctx.lineWidth = 22;
    ctx.beginPath(); ctx.arc(0,0,204,0,2*Math.PI); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#151922';
    ctx.font = 'bold 32px sans-serif';
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    for (let i=1;i<=12;i++) ctx.fillText(String(i),159*Math.sin(i*Math.PI/6),-159*Math.cos(i*Math.PI/6));
    ctx.lineWidth = 12;
    ctx.beginPath(); ctx.moveTo(-82,-50); ctx.lineTo(0,0); ctx.lineTo(112,-70); ctx.stroke();
    ctx.strokeStyle = '#b3261e'; ctx.lineWidth = 4;
    ctx.beginPath(); ctx.moveTo(0,0); ctx.lineTo(-27,136); ctx.stroke();
  }
  return canvas.toDataURL('image/jpeg',0.94).split(',')[1];
}

export default function CpuDemo() {
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const [result,setResult] = useState<Result>();
  const [selected,setSelected] = useState(0);
  const [time,setTime] = useState(0);
  const [file,setFile] = useState<File>();
  const [key,setKey] = useState(0);
  const [overlay,setOverlay] = useState(true);
  async function run(sample:boolean) {
    setBusy(true); setError(''); setResult(undefined);
    const start = performance.now();
    try {
      const content = await prepare(sample ? undefined : file);
      const data = await send<Result>('POST','/inputs/cpu',{name:'input.jpg',content});
      setTime(Math.round(performance.now()-start));
      setSelected(data.drops.indexOf(Math.max(...data.drops)));
      setResult(data); setOverlay(true);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not process the image.'); }
    finally { setBusy(false); }
  }
  const best = result?.predictions[0];
  const drop = result?.drops[selected] ?? 0;
  const scale = Math.max(0.000001,...(result?.drops ?? []).map(Math.abs));
  return <Card className="space-y-3 p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">Live image classification</h2>
      <span className="rounded-lg bg-panel-2 px-3 py-1 text-sm">Host CPU · 0 credits · no GPU reservation</span>
    </div>
    <p>Run the drawing or choose a photo you can share. Only a square crop goes to <b>{location.host}</b> when you run it. A shared server sees those pixels. PACT does not save the image or prediction.</p>
    <div className="flex flex-wrap items-end gap-3">
      <button className="rounded-lg bg-primary px-4 py-2 text-white" disabled={busy} onClick={()=>run(true)}>Classify sample clock</button>
      <label className="min-w-0">Choose photo<input key={key} type="file" accept="image/png,image/jpeg,image/webp" disabled={busy}
        onChange={e=>{setFile(e.target.files?.[0]);setResult(undefined);setError('');}} /></label>
      <button className="rounded-lg border border-border px-4 py-2" disabled={busy||!file} onClick={()=>run(false)}>Classify my photo</button>
      <button className="underline" disabled={busy} onClick={()=>{setKey(key+1);setFile(undefined);setError('');setResult(undefined);}}>Clear image</button>
    </div>
    {busy && <p role="status">Scoring the crop and 16 masked versions. The first run also loads the model…</p>}
    {error && <p role="alert">{error}</p>}
    {result && best && <div className="space-y-3">
      <div className="grid gap-5 lg:grid-cols-2">
        <div>
          <div className="relative mx-auto max-w-xs">
            <img className="w-full rounded-lg" src={'data:image/png;base64,'+result.crop} alt="Exact center crop scored by the model" />
            {overlay && <div className="absolute inset-0 grid grid-cols-4 grid-rows-4">{result.drops.map((d,i)=>
              <button key={i} aria-label={position(i)+' score drop '+percent(d)+' percentage points'} aria-pressed={selected===i}
                className="border border-white/50" style={{backgroundColor:'rgba('+(d>=0?'231,94,20':'24,97,205')+','+0.65*Math.abs(d)/scale+')',boxShadow:selected===i?'inset 0 0 0 4px black, inset 0 0 0 6px white':undefined}}
                onClick={()=>setSelected(i)} />)}</div>}
          </div>
          <button className="mt-2 underline" onClick={()=>setOverlay(!overlay)}>{overlay?'Hide explanation':'Show explanation'}</button>
          <p className="text-sm">Select a square. Orange means hiding it lowered the top score, blue means it rose. Intensity is relative to this image.</p>
        </div>
        <div className="space-y-3">
          <h3 className="text-xl font-semibold" role="status">{best.label} · {percent(best.probability)}%</h3>
          {result.predictions.map(p=><div key={p.label}>
            <div className="flex justify-between gap-2"><span>{p.label}</span><b>{percent(p.probability)}%</b></div>
            <div className="h-2 rounded bg-panel-2"><div className="h-full rounded bg-current" style={{width:percent(p.probability)+'%'}} /></div>
          </div>)}
          <p>Lead over {result.predictions[1].label} is {percent(best.probability-result.predictions[1].probability)} percentage points. Scores distribute over 1,000 categories. An unfamiliar object still gets a top label.</p>
          <p className="rounded-lg bg-panel-2 p-3">Replacing {position(selected)} with the training mean changes the {best.label} score from {percent(best.probability)}% to {percent(best.probability-drop)}%. This measures sensitivity to masking. Background details can also influence the prediction.</p>
        </div>
      </div>
      <p className="text-sm">{result.model} · model batch {result.model_ms} ms (17 images) · server {result.server_ms} ms · end to end {time} ms</p>
      <details><summary>Model provenance and timing</summary><p className="break-all">SHA-256 {result.weights}</p><p>ImageNet weights verified on the host. Latency includes explanation. End to end includes browser preparation and transfer. The first request may include cold startup.</p></details>
    </div>}
  </Card>;
}
