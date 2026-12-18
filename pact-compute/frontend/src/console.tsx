// Command console: the pact command line inside the website, for administrators. Each command runs on the server as
// the signed-in administrator (POST /api/v2/console); the list on the right comes from the CLI's own help.
import { useRef, useState, type FormEvent } from 'react';
import { Notice, Page, Panel } from './shared';
import { Button } from './ui';
import { send } from './v2';
import commands from './demoCommands';

type Run = { line: string; exit_code: number; output: string; at: number };

const QUICK: [string, string][] = [
  ['whoami', 'who you are signed in as'], ['fleet', 'every GPU, real and simulated'], ['projects', 'quota, credits, hours left'],
  ['jobs --all', 'all jobs and why any wait'], ['usage --days 1', 'usage per project, last day'], ['k8s', 'Kubernetes / KWOK status'],
  ['offers', 'GPU offers'], ['agreements list', 'agreements'], ['grants', 'time-bound grants'], ['users list', 'accounts'],
  ['integrity --days 1', 'abuse checks'], ['audit --verify', 'check the audit chain'],
];
// KWOK in one click: the cluster status, a job placed by the real KAI scheduler on the KWOK node, and the jobs list.
const KWOK: [string, string, string][] = [
  ['1. Cluster status', 'k8s', 'mode hybrid, kubernetes pools kwok, cluster version, pods'],
  ['2. Run a job on KWOK', 'submit llm-inference --project nlp-lab --pool kwok --hours 1 --name kwok-demo', 'KAI places it as a pod on kwok-a'],
  ['3. See it placed', 'jobs --all', 'the job on kwok-a:N; open it on Workloads for "(KAI Scheduler)"'],
];

export function CommandConsole({ role }: { role: string }) {
  const [line, setLine] = useState('fleet');
  const [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState<Run[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState('');
  const input = useRef<HTMLInputElement>(null);
  if (role !== 'admin') return <Page title="Command console"><Notice type="info">The command console is for administrators.</Notice></Page>;

  async function run(event?: FormEvent, text = line) {
    event?.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true); setError(null);
    try {
      const r = await send<Omit<Run, 'at'>>('POST', '/console', { line: text });
      setRuns(rs => [{ ...r, at: Date.now() }, ...rs].slice(0, 20));
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  const pick = (text: string, go = false) => { setLine(text); input.current?.focus(); if (go) void run(undefined, text); };
  const list = (commands as [string, string][]).filter(([c]) => c !== 'pact' && c.toLowerCase().includes(filter.toLowerCase()));

  return <Page title="Command console" subtitle="The pact command line in the browser: type a command, press Run, read the output. It runs on the server as you.">
    <div className="grid gap-4 xl:grid-cols-[1.6fr_1fr]">
      <div className="space-y-4">
        <Panel title="Run a command" subtitle="Write it as in a terminal, with or without the word pact. Example: job <id>, verify <id>, submit llm-inference --project nlp-lab --pool kwok --hours 1">
          <form className="flex flex-wrap gap-2" onSubmit={run}>
            <label className="min-w-[260px] flex-1">Command<input ref={input} value={line} onChange={e => setLine(e.target.value)} placeholder="fleet"
              className="font-mono" spellCheck={false} autoComplete="off" /></label>
            <div className="flex items-end gap-2"><Button variant="primary" type="submit" disabled={busy || !line.trim()}>{busy ? 'Running…' : 'Run'}</Button>
              <Button variant="outline" type="button" onClick={() => pick(line.trim().split(/\s+/).filter(w => w !== 'pact')[0] + ' -h', true)}>Help for it</Button></div>
          </form>
          <div className="mt-3 flex flex-wrap gap-2">{QUICK.map(([c, what]) =>
            <button key={c} type="button" className="button secondary" title={what} onClick={() => pick(c, true)}><code>{c}</code></button>)}</div>
          {error && <div className="mt-3"><Notice>{error}</Notice></div>}
        </Panel>
        <Panel title="KWOK and the KAI scheduler" subtitle="Pool kwok is a simulated node in a real Kubernetes cluster on this laptop; NVIDIA's KAI Scheduler places its jobs. Press the buttons in order.">
          <div className="flex flex-wrap gap-2">{KWOK.map(([label, c, what]) =>
            <button key={label} type="button" className="button secondary" title={what} disabled={busy} onClick={() => pick(c, true)}>{label}</button>)}</div>
        </Panel>
        <Panel title="Output" subtitle="Newest first. Not saved: the audit chain records which commands ran, not their output.">
          {!runs.length ? <p className="muted">Nothing run yet. Click a command above, or type one and press Run.</p> :
            <div className="space-y-3">{runs.map(r => <div key={r.at}>
              <div className="flex flex-wrap items-center gap-2 text-[12.5px]"><code className="font-semibold">$ {r.line}</code>
                <span className={r.exit_code === 0 ? 'text-success' : 'text-danger'}>{r.exit_code === 0 ? 'ok' : `exit ${r.exit_code}`}</span>
                <span className="text-muted">{new Date(r.at).toLocaleTimeString()}</span>
                <button type="button" className="text-primary underline" onClick={() => pick(r.line.replace(/^pact /, ''))}>edit</button></div>
              <pre className="mt-1 max-h-[480px] overflow-auto rounded-lg bg-panel-2 p-3 font-mono text-[12px] leading-relaxed">{r.output || '(no output)'}</pre>
            </div>)}</div>}
        </Panel>
      </div>
      <Panel title="All commands" subtitle="Click one to put it in the box; then fill in what it asks for (words in CAPITALS) and press Run.">
        <label>Find<input value={filter} onChange={e => setFilter(e.target.value)} placeholder="e.g. offers, verify, k8s" /></label>
        <ul className="mt-3 max-h-[720px] space-y-2 overflow-auto">{list.map(([c, usage]) =>
          <li key={c}><button type="button" className="text-left" onClick={() => pick(c.replace(/^pact /, ''))}>
            <code className="font-semibold text-primary">{c}</code>
            <pre className="whitespace-pre-wrap font-mono text-[11px] text-muted">{usage.replace(/^usage: /, '')}</pre></button></li>)}</ul>
      </Panel>
    </div>
  </Page>;
}
