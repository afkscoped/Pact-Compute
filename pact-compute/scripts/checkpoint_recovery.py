"""T16 on the processor: kill the real trainer and compare the resumed run with an uninterrupted one.

python scripts/checkpoint_recovery.py OUT.json [--steps 60] [--python PATH_WITH_TORCH]

CUDA is hidden, so no GPU runs. It shows that resuming is exact. It says nothing about GPU speed or recovery time on a laptop."""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / 'backend/pact/platform/workloads/transformer_train.py'


def run(python, work, steps, kill_after=None, resume=None, minutes='0.0005'):
    env = {k: v for k, v in os.environ.items() if not k.startswith('PACT_')}
    env.update(CUDA_VISIBLE_DEVICES='-1', PYTHONPATH=str(ROOT / 'backend'), PACT_WORKDIR=str(work), PACT_WORKLOAD_ID='t16', PACT_CHECKPOINT_MINUTES=minutes, OMP_NUM_THREADS='2',
               PACT_PARAMS=json.dumps({'steps': steps, 'hidden': 64, 'layers': 1, 'heads': 4, 'vocab': 256, 'seed': 5}))
    if resume:
        env['PACT_RESUME_FROM'] = str(resume)
    started = time.time()
    p = subprocess.Popen([python, '-m', 'pact.platform.workloads.transformer_train'], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    saved, seen, tail = [], [], []
    for line in p.stdout:
        tail = [*tail[-5:], line.strip()]
        if not line.startswith('{'):
            continue
        event = json.loads(line)
        if event['pact'] == 'checkpoint':
            saved.append(event['step'])
            if kill_after and event['step'] >= kill_after:
                p.kill()  # no warning and no chance to save
                break
        elif event['pact'] == 'progress':
            seen.append(event['step'])
    p.wait()
    if not kill_after and p.returncode:
        raise SystemExit('The trainer failed: ' + ' | '.join(tail))
    return {'checkpoints': saved, 'progress': seen, 'seconds': round(time.time() - started, 2)}


def digest(python, path):
    code = ("import torch,hashlib,sys;s=torch.load(sys.argv[1],map_location='cpu',weights_only=True);h=hashlib.sha256();"
            "t=[v for _,v in sorted(s['model'].items())]+[x[k] for _,x in sorted(s['opt']['state'].items()) for k in sorted(x)];"
            "[h.update(v.detach().numpy().tobytes()) for v in t];print(s['step'],h.hexdigest())")
    step, sha = subprocess.check_output([python, '-c', code, str(path)], text=True).split()
    return {'step': int(step), 'model_and_optimizer_sha256': sha}


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('out', type=Path)
    a.add_argument('--steps', type=int, default=60)
    a.add_argument('--python', default=sys.executable)
    args = a.parse_args()
    if args.out.exists():
        raise SystemExit('The output exists. Evidence is never overwritten.')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        whole = run(args.python, tmp / 'whole', args.steps)
        rows = []
        for cut in (args.steps // 4, args.steps // 2, args.steps - 5):
            work = tmp / f'cut{cut}'
            first = run(args.python, work, args.steps, kill_after=cut)
            second = run(args.python, work, args.steps, resume=work / 'transformer.pt')
            final = digest(args.python, work / 'transformer.pt')
            rows.append({'killed_after_step': first['checkpoints'][-1], 'resumed_first_checkpoint': second['checkpoints'][0], 'steps_done_again': max(0, (first['progress'] or [0])[-1] - first['checkpoints'][-1]),
                         'seconds_before_kill': first['seconds'], 'seconds_after_resume': second['seconds'], **final})
        reference = digest(args.python, tmp / 'whole/transformer.pt')
        again = run(args.python, tmp / 'restart', args.steps)
        result = {'protocol': 'T16', 'provenance': 'measured on a processor with CUDA hidden', 'steps': args.steps, 'uninterrupted': {**whole, **reference}, 'killed_and_resumed': rows,
                  'no_checkpoint': {'steps_done_again': args.steps // 2, 'seconds_for_full_restart': again['seconds'], 'note': 'Killed at half way without a checkpoint, all those steps are repeated.'},
                  'identical': all(r['model_and_optimizer_sha256'] == reference['model_and_optimizer_sha256'] and r['step'] == args.steps for r in rows),
                  'steps_paid_once': args.steps, 'worker_sha256': hashlib.sha256(WORKER.read_bytes()).hexdigest(), 'python': platform.python_version(), 'system': platform.system(), 'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                  'torch': subprocess.check_output([args.python, '-c', 'import torch;print(torch.__version__)'], text=True).strip(),
                  'limits': 'Three kill points on one laptop processor and a very small model. It says nothing about GPU recovery time.'}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print('identical' if result['identical'] else 'DIFFERENT', args.out)
    return 0 if result['identical'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
