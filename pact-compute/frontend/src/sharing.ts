// One virtual parent, two continuously backlogged jobs. Durations are scenario inputs.
export function sharing(quantum: number, weight: number, stepA: number, stepB: number, switchCost: number, horizon = 10000) {
  if (![100,250,500].includes(quantum) || ![1,3].includes(weight) ||
      ![stepA,stepB,switchCost,horizon].every(Number.isSafeInteger) || Math.min(stepA,stepB) < 1 ||
      Math.max(stepA,stepB) > 1000 || switchCost < 0 || switchCost > 100 || horizon < 1 || horizon > 60000)
    throw new RangeError('Invalid sharing scenario');
  const jobs = [stepA,stepB].map((step,i) => ({name:i ? 'B':'A', weight:i ? 1:weight, step,
    service:0, rows:0, maxWait:0, last:0}));
  const trace = [];
  let now = 0, overhead = 0, previous = '';
  while (now < horizon) {
    // The least normalized service goes first. A late yield reduces its future priority.
    const job = jobs[0].service <= jobs[1].service * weight ? jobs[0] : jobs[1];
    const cost = previous && previous !== job.name ? switchCost : 0;
    if (now + cost + job.step > horizon) break;
    now += cost;
    overhead += cost;
    const wait = now - job.last;
    job.maxWait = Math.max(job.maxWait, wait);
    const count = Math.min(Math.ceil(quantum/job.step), Math.floor((horizon-now)/job.step));
    const duration = count * job.step;
    trace.push({name:job.name, start:now, duration, count, wait, overrun:Math.max(0,duration-quantum)});
    now += duration;
    job.service += duration;
    job.rows += count;
    job.last = now;
    previous = job.name;
  }
  for (const job of jobs) job.maxWait = Math.max(job.maxWait,horizon-job.last);
  const [a,b] = jobs.map(j=>j.service/j.weight);
  const fairness = a+b ? (a+b)**2/(2*(a*a+b*b)) : null;
  return {jobs, trace, overhead, idle:horizon-now, fairness, horizon};
}
