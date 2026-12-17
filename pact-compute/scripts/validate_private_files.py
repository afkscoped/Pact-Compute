"""Run the private-image path end to end with the real pretrained model on this computer's PROCESSOR.

    python scripts/validate_private_files.py --worker-python .venv-agent/Scripts/python.exe --out reports/private-files

It starts a throwaway server and database in a temporary folder, uploads images, runs the real worker program twice (two
machine identities, one repeat), checks the labels against a direct run of the model, and writes a dated JSON record.
No GPU is used and no network service is contacted, so the record is labelled "cpu-reference": it shows that files,
digests, consent, signatures and model output work together. It says nothing about GPU speed, power or a second laptop."""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECT = '''
import json, sys
from pathlib import Path
import torch
from PIL import Image
from pact.gpu_task import load_weights
torch.set_num_threads(2)
model, weights, digest = load_weights(torch)
out = []
for path in sorted(Path(sys.argv[1]).glob("*.png")):
    with Image.open(path) as image, torch.inference_mode():
        scores, labels = model(weights.transforms()(image.convert("RGB"))[None]).softmax(1)[0].topk(5)
    out.append([[int(c), round(float(s), 6)] for s, c in zip(scores, labels)])
print(json.dumps({"weights": digest, "rows": out}))
'''


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--worker-python', type=Path, required=True, help='Python with torch, torchvision and the cached weights')
    cli.add_argument('--out', type=Path, default=ROOT.parent / 'reports' / 'private-files')
    args = cli.parse_args()
    folder = tempfile.TemporaryDirectory(prefix='pact-files-', ignore_cleanup_errors=True)
    state = Path(folder.name)
    os.environ.update(PYTHON_DOTENV_DISABLED='1', PACT_DATABASE_URL='sqlite:///' + (state / 'run.db').as_posix(), PACT_STATE_DIR=str(state),
                      PACT_ADMIN_PASSWORD=uuid.uuid4().hex, PACT_RUNNER_TOKEN=uuid.uuid4().hex, PACT_CPU_REFERENCE='1')
    sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'tests')]
    from fastapi.testclient import TestClient
    from file_agent import Machine, drive
    from pact import security
    from pact.api import app
    from pact.db import session
    from pact.platform import inputs
    from pact.platform.models import InputFile, Workload
    worker = [str(args.worker_python.resolve()), '-m', 'pact.platform.workloads.image_batch']
    os.environ['TORCH_HOME'] = str(ROOT / '.local' / 'torch')
    with TestClient(app) as web:
        web.post('/api/v2/auth/login', json={'username': 'admin', 'password': os.environ['PACT_ADMIN_PASSWORD']}).raise_for_status()
        dept = web.post('/api/v2/departments', json={'slug': 'check', 'name': 'Check'}).json()
        project = web.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': 'check', 'name': 'Check', 'quota': 4, 'pool': 'check'}).json()
        web.post(f'/api/v2/credits/projects/{project["id"]}/fund', json={'credits': 50}).raise_for_status()
        machines = [Machine(TestClient(app), security.ORG_ID, 'check', state / name, command=worker) for name in ('first', 'second', 'repeat')]
        made = web.post('/api/v2/inputs', json={'project_id': project['id'], 'request_id': uuid.uuid4().hex}).json()
        pixels = state / 'direct'
        pixels.mkdir()
        with session() as db:
            for i in range(made['count']):
                (pixels / f'{i}.png').write_bytes(db.get(InputFile, (made['id'], i)).content)
        began = time.perf_counter()
        sent = web.post(f'/api/v2/inputs/{made["id"]}/submit', json={'machines': [m.id for m in machines[:2]], 'consent': True, 'replay_on': machines[2].id,
                                                                     'cpu_reference': True})
        sent.raise_for_status()

        def done():
            with session() as db:
                rows = [db.get(Workload, w['id']) for w in sent.json()]
                return all(w.status in ('failed', 'cancelled') or w.verification.get('reexecution', {}).get('status') not in (None, 'pending') for w in rows)
        finished = drive(machines, security.ORG_ID, done, 240)
        seconds = time.perf_counter() - began
        out = web.get(f'/api/v2/inputs/{made["id"]}').json()
        direct = json.loads(subprocess.run([worker[0], '-c', DIRECT, str(pixels)], env={**os.environ, 'PYTHONPATH': str(ROOT / 'backend')},
                                           capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1])
    gap, agree = 0.0, 0
    for row, want in zip(out['rows'], direct['rows']):
        got = {p['class_index']: p['probability'] for p in row.get('predictions', [])}
        agree += [c for c, _ in want] == list(got)
        gap = max([gap, *(abs(got.get(c, 0) - s) for c, s in want)])
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(['git', 'status', '--porcelain', '--', 'backend', 'tests', 'scripts'], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    checks = {'finished': finished, 'every_row_returned_in_order': out['complete'], 'same_top5_as_direct_run': agree == made['count'], 'probability_gap_below_1e-4': gap < 1e-4,
              'weights_match': all(p['manifest'] and p['manifest']['weights'] == direct['weights'] for p in out['parts']),
              'repeat_agrees': all(p['replay'] in ('identical', 'equivalent') for p in out['parts']),
              'identical_images_give_identical_rows': out['rows'][0].get('predictions') == out['rows'][2].get('predictions'),
              'no_files_left_on_machines': not [p for m in ('first', 'second', 'repeat') for p in (state / m).rglob('*') if p.suffix == '.png' or p.name == 'output.json']}
    record = {'schema': 'private-files/1', 'at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'provenance': 'cpu-reference',
              'proves': 'Files, digests, consent, leases, signatures, ordering and real model output work together in one process tree on one computer.',
              'does_not_prove': 'GPU execution, GPU speed or power, transfer over a network, or any other laptop.',
              'command': 'python scripts/validate_private_files.py --worker-python .venv-agent/Scripts/python.exe', 'commit': head, 'uncommitted_changes': dirty,
              'system': {'python': platform.python_version(), 'os': platform.platform()}, 'model': inputs.MODEL, 'weights_sha256': direct['weights'],
              'inputs': {'source': 'four drawings made by pact.platform.inputs.samples', 'digest': out['digest'], 'count': out['count']},
              'tolerance': 1e-4, 'largest_probability_gap': round(gap, 8), 'wall_seconds': round(seconds, 2), 'checks': checks, 'passed': all(checks.values()),
              'parts': [{k: p[k] for k in ('start', 'end', 'status', 'message', 'output_sha256', 'manifest', 'runtime', 'timings', 'replay')} for p in out['parts']],
              'rows': [{'sha256': r['sha256'], 'duplicate_of': r['duplicate_of'], 'predictions': r.get('predictions')} for r in out['rows']]}
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f'cpu-reference-{time.strftime("%Y%m%d-%H%M%S")}.json'
    path.write_text(json.dumps(record, indent=1) + '\n', encoding='utf-8')
    print(json.dumps({'record': path.name, 'record_sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'passed': record['passed'], 'checks': checks}, indent=1))
    return 0 if record['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
