// "Connect a GPU": what the enrolment panel says while it waits for a teammate's machine (unit-tested with `node --test`).
// Node lifecycle: requested (token issued, agent not seen) -> burn-in (agent connected, checks running) -> ready.
export type EnrollingNode = { lifecycle: string; state: string; gpus: { model: string }[] };
export type EnrollmentStage = { key: 'waiting' | 'checking' | 'ready' | 'attention'; text: string; done: boolean };

export function enrollmentStage(node: EnrollingNode | null): EnrollmentStage {
  if (!node || node.lifecycle === 'requested') {
    return { key: 'waiting', done: false, text: 'Waiting for your machine to connect. Run the command above on it; this updates by itself.' };
  }
  const models = [...new Set(node.gpus.map(g => g.model))].join(', ');
  const found = `${node.gpus.length} GPU${node.gpus.length === 1 ? '' : 's'}${models ? ` (${models})` : ''}`;
  if (node.state === 'ready') return { key: 'ready', done: true, text: `Connected and ready: ${found}. It can now take work.` };
  if (node.state === 'offline') return { key: 'attention', done: false, text: `It connected (${found}) but has stopped reporting. Check that the agent is still running.` };
  if (node.lifecycle === 'burn-in') return { key: 'checking', done: false, text: `Connected: ${found}. Running burn-in checks before it takes work; an operator marks it ready.` };
  return { key: 'attention', done: true, text: `Connected (${found}); the node is ${node.state}.` };
}
