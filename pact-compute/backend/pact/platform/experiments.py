"""Short admin experiments. The server still applies admission, quotas and holds."""
from concurrent.futures import ThreadPoolExecutor

MIX = [('gemm-burn', {'minutes': 0.1, 'size': 2048, 'dtype': 'float32'}),
       ('memory-stream', {}), ('bert-finetune', {'steps': 50, 'batch_size': 4, 'seq_len': 64}),
       ('llm-inference', {'minutes': 0.2, 'request_rate': 3, 'new_tokens': 16, 'batch_size': 2}),
       ('idle-hold', {})]


def mix(nodes):
    if len(nodes) != len(MIX) or len(set(nodes)) != len(MIX):
        raise ValueError('Specify five distinct node IDs in compute, memory, training, inference, idle order.')
    if 'nithesh-gtx1650' in nodes[1:]:
        raise ValueError('Use the GTX 1650 only for GEMM in this experiment.')
    return [dict(node_id=node, template=name, params=params, max_hours=1/60)
            for node, (name, params) in zip(nodes, MIX)]


def submit_mix(api, project, nodes, pool):
    requests = mix(nodes)
    for item in requests:
        node = api.get('/nodes/' + item['node_id'])
        if node['state'] != 'ready' or node['pool'] != pool or node['provenance'] != 'real':
            raise ValueError(f"{node['id']} is not a ready physical node in {pool}.")
        item.update(project_id=project, pool=pool)
        quote = api.post('/workloads/estimate', item)
        if quote.get('node_id') != item['node_id'] or not quote['affordable'] or quote['outlook'] != 'now':
            raise ValueError(f"Cannot place {item['template']} immediately. Check version, credits and capacity.")
    with ThreadPoolExecutor(max_workers=len(requests)) as workers:
        futures = [(r, workers.submit(api.post, '/workloads', r)) for r in requests]
        errors = []
        for item, future in futures:
            try:
                print(item['node_id'], item['template'], future.result()['id'])
            except (Exception, SystemExit) as exc:
                errors.append(f"{item['node_id']}: {exc}")
        if errors:
            raise ValueError('Partial submission possible. Check printed job IDs before retrying. ' + ', '.join(errors))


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
