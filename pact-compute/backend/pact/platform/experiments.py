"""Short admin experiments. The server still applies admission, quotas and holds."""
from concurrent.futures import ThreadPoolExecutor

MIX = [('gemm-burn', {'minutes': 0.1, 'size': 2048, 'dtype': 'float32'}),
       ('memory-stream', {}), ('bert-finetune', {'steps': 50, 'batch_size': 4, 'seq_len': 64}),
       ('llm-inference', {'minutes': 0.2, 'request_rate': 3, 'new_tokens': 16, 'batch_size': 2}),
       ('idle-hold', {})]


def mix(nodes):
    if len(nodes) != len(MIX) or len(set(nodes)) != len(MIX):
        raise ValueError('Specify five distinct node IDs in compute, memory, training, inference, idle order.')
    if any('1650' in node for node in nodes):
        raise ValueError('The GTX 1650 is monitor-only.')
    return [dict(node_id=node, template=name, params=params, max_hours=1/60)
            for node, (name, params) in zip(nodes, MIX)]


def submit_mix(api, project, nodes, pool):
    import time
    requests = mix(nodes)
    parents, holds, balances = set(), [], []
    for item in requests:
        node = api.get('/nodes/' + item['node_id'])
        if node['state'] != 'ready' or node['pool'] != pool or node['provenance'] != 'real':
            raise ValueError(f"{node['id']} is not a ready physical node in {pool}.")
        devices = node.get('gpus', [])
        if node['id'] != item['node_id'] or len(devices) != 1:
            raise ValueError('One pinned physical GPU per node required.')
        gpu = devices[0]
        parent = (gpu.get('uuid') or '').strip().casefold()
        metrics = gpu.get('metrics') or {}
        limit = node.get('labels', {}).get('guarded_mix')
        temp = metrics.get('temp_c')
        if (not parent or parent in parents or '1650' in gpu.get('model','') or gpu.get('sybil')
                or gpu.get('sharing') != 'whole' or gpu.get('health') == 'failed'
                or type(limit) not in (int,float) or type(temp) not in (int,float) or not 0 <= temp < limit < 100
                or not 0 <= time.time()-(gpu.get('metrics_at') or 0) <= 3
                or metrics.get('throttle_available') is False or not isinstance(metrics.get('throttle'), list)
                or any('slowdown' in str(f).lower() or 'thermal' in str(f).lower() for f in metrics['throttle'])):
            raise ValueError('Missing owner opt-in, duplicate device, stale telemetry or incompatible GPU.')
        parents.add(parent)
        item.update(project_id=project, pool=pool)
        item['params'] = {**item['params'], 'research_mix': True}
        quote = api.post('/workloads/estimate', item)
        if quote.get('node_id') != item['node_id'] or not quote['affordable'] or quote['outlook'] != 'now':
            raise ValueError(f"Cannot place {item['template']} immediately. Check version, credits and capacity.")
        holds.append(quote['max_cost_cents'])
        balances.append(quote['available_cents'])
    if sum(holds) > min(balances):
        raise ValueError('Combined reservations exceed available credits.')
    submitted = []
    with ThreadPoolExecutor(max_workers=len(requests)) as workers:
        futures = [(r, workers.submit(api.post, '/workloads', r)) for r in requests]
        errors = []
        for item, future in futures:
            try:
                submitted.append(future.result()['id'])
                print(item['node_id'], item['template'], submitted[-1])
            except (Exception, SystemExit) as exc:
                errors.append(f"{item['node_id']}: {exc}")
        if errors:
            for job in submitted:
                try:
                    api.post(f'/workloads/{job}/cancel')
                except (Exception, SystemExit):
                    errors.append(f'Cancellation unconfirmed for {job}')
            raise ValueError('Partial submission. Check holds and jobs before retrying. ' + ', '.join(errors))


def report(reports):
    directions = []
    for row in reports:
        job, replay = row['workload'], row['reexecution']
        if (row['provenance'] != 'real' or job['status'] != 'succeeded' or len(job['placement']) != 1
                or replay['status'] not in ('identical', 'equivalent', 'mismatch') or not replay.get('node')):
            raise ValueError('Need two completed physical jobs and final L6 comparisons.')
        directions.append(dict(source=job['placement'][0]['node_id'], target=replay['node'],
                               verification_id=replay['workload_id'], status=replay['status'],
                               abs_diff=replay.get('abs_diff'), rel_diff=replay.get('rel_diff')))
    if (len(directions) != 2 or directions[0]['source'] == directions[0]['target']
            or directions[0]['source'] != directions[1]['target'] or directions[0]['target'] != directions[1]['source']):
        raise ValueError('The second comparison must reverse the first pair.')
    return {'directions': directions, 'agreements': sum(r['status'] != 'mismatch' for r in directions),
            'comparisons': 2}
