"""Runs workload programs as child processes and turns their output into reports, signed receipts and logs."""
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from .. import verification
from ..workloads import TEMPLATES

BACKEND = Path(__file__).resolve().parents[3]  # .../backend, so `python -m pact.platform.workloads.x` resolves
# The agent runs only programs shipped in its own checkout, whatever the server asks: a compromised or spoofed server
# must not be able to start arbitrary Python modules on a teammate's machine.
ALLOWED_MODULES = frozenset(t['module'] for t in TEMPLATES.values() if t.get('module'))
SAFE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
WINDOWS = os.name == 'nt'
RECEIPT_EVERY = 5.0


class Task:
    def __init__(self, spec, workdir, signer, files=None):
        self.spec = spec
        self.files = files if spec.get('template') == 'image-batch' else None
        self.push = None
        self.id, self.fence = spec['id'], spec['fence']
        self.workdir = Path(workdir) / self.id  # the id was checked by Executor.start (no separators or dots)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.signer = signer
        self.process = None
        self.state = 'starting'
        self.started_at = None
        self.process_created_at = None
        self.progress = {}
        self.result = None
        self.shard = None
        self.reader = None
        self.checkpoint = _inside(spec.get('checkpoint'), workdir)  # resume only from this agent's own work tree
        self.logs, self.receipts = [], []
        self.lock = threading.Lock()
        self.stop_deadline = None
        self.message = None
        self.head_file = self.workdir / 'receipt-head.json'
        self.head = spec.get('receipt_head') or '0' * 64  # the server's last stored receipt for this workload
        self.last_receipt = 0.0

    def command(self):
        module = self.spec.get('module')
        params = json.dumps(self.spec.get('params') or {})
        gpus = self.spec.get('gpu_indices') or [0]
        if len(gpus) > 1 and self.spec.get('template') in ('distributed-train', 'resnet50-train', 'bert-finetune', 'lora-finetune'):
            return [sys.executable, '-m', 'torch.distributed.run', f'--nproc_per_node={len(gpus)}', '-m', module, params]
        return [sys.executable, '-m', module, params]

    def environment(self):
        env = dict(os.environ)
        env.update({
            'CUDA_DEVICE_ORDER': 'PCI_BUS_ID',
            'CUDA_VISIBLE_DEVICES': ','.join(str(i) for i in self.spec.get('gpu_indices') or [0]),
            'PACT_PARAMS': json.dumps(self.spec.get('params') or {}),
            'PACT_WORKDIR': str(self.workdir),
            'PACT_WORKLOAD_ID': self.id,
            'PACT_CHECKPOINT_MINUTES': str(self.spec.get('checkpoint_minutes') or 10),
            'PYTHONPATH': str(BACKEND) + os.pathsep + env.get('PYTHONPATH', ''),
            'PYTHONUNBUFFERED': '1',
        })
        if self.spec.get('max_seconds'):
            env['PACT_MAX_SECONDS'] = str(self.spec['max_seconds'])
        if self.spec.get('memory_fraction'):
            env['PACT_MEMORY_FRACTION'] = str(self.spec['memory_fraction'])
        if self.checkpoint and os.path.exists(str(self.checkpoint)):
            env['PACT_RESUME_FROM'] = str(self.checkpoint)
        return env

    def start(self):
        if not self.spec.get('module'):
            self.state, self.message = 'failed', 'This template has no program to run on a node.'
            return
        policy = os.getenv('PACT_ALLOWED_TEMPLATES')
        if policy is not None:
            template = self.spec.get('template')
            if (template not in {s.strip() for s in policy.split(',')}
                    or TEMPLATES.get(template, {}).get('module') != self.spec['module']):
                self.state, self.message = 'failed', 'Refused by local workload policy.'
                return
        if self.spec['module'] not in ALLOWED_MODULES:
            self.state, self.message = 'failed', f'Refused: {self.spec["module"]!r} is not a workload template shipped with this agent.'
            return
        if self.spec.get('template') == 'image-batch':
            if not self.files:
                self.state, self.message = 'failed', 'Owner has not enabled private file jobs.'
                return
            threading.Thread(target=self._fetch, daemon=True, name=f'in-{self.id[:8]}').start()  # heartbeats continue meanwhile
            return
        self._launch()

    def _fetch(self):
        from .files import FileError
        try:
            seconds = self.files.pull(self.spec, self.workdir, lambda: self.stop_deadline is not None)
            with self.lock:
                self.logs.append(f'input files received and checked in {seconds:.2f} s')
            if self.stop_deadline is None:
                self._launch()
                return
            self.state = 'stopped'
        except (FileError, OSError, ValueError, KeyError, TypeError) as error:
            self.message = str(error) if isinstance(error, FileError) else 'The input files could not be prepared.'
            self.state = 'stopped' if self.stop_deadline is not None else 'failed'
        self.files.forget(self.workdir)

    def _deliver(self):
        from .files import FileError
        try:
            self.files.push(self.spec, self.workdir)
            self.state = 'succeeded'
        except (FileError, OSError) as error:
            self.state, self.message = 'failed', str(error) if isinstance(error, FileError) else 'The output could not be returned.'
        self.files.forget(self.workdir)

    def _launch(self):
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, 'CREATE_NO_WINDOW', 0) if WINDOWS else 0
        self.process = subprocess.Popen(self.command(), env=self.environment(), cwd=str(self.workdir), stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', bufsize=1,
                                        creationflags=flags, start_new_session=not WINDOWS)
        self.state, self.started_at = 'running', time.time()
        try:
            import psutil
            self.process_created_at = psutil.Process(self.process.pid).create_time()
        except Exception:
            pass  # process attribution will explicitly report unknown
        self.reader = threading.Thread(target=self._read, daemon=True, name=f'out-{self.id[:8]}')
        self.reader.start()

    def _read(self):
        for line in self.process.stdout:
            line = line.rstrip('\n')
            data = None
            if line.startswith('{"pact"'):
                try:
                    data = json.loads(line)
                except ValueError:
                    data = None
            with self.lock:
                if data is None:
                    self.logs.append(line)
                    continue
                kind = data.pop('pact')
                if kind == 'progress':
                    self.progress = data
                    if time.time() - self.last_receipt >= RECEIPT_EVERY:
                        self._receipt({'workload': self.id, 'fence': self.fence, **data})
                elif kind == 'checkpoint':
                    self.checkpoint = data.get('path')
                    self._receipt({'workload': self.id, 'fence': self.fence, 'checkpoint': data.get('path'), 'step': data.get('step'),
                                   'at': data.get('at')})
                    self.logs.append(f'checkpoint saved: {data.get("path")}')
                elif kind == 'artifact':
                    self._receipt({'workload': self.id, 'fence': self.fence, 'artifact_sha256': data.get('sha256'), 'rows': data.get('rows'),
                                   'at': data.get('at')})
                    self.logs.append(f'artifact {data.get("path")} sha256={data.get("sha256")}')
                elif kind == 'result':
                    if verification.compare_results(data, data)['status'] == 'incomplete':
                        self.logs.append('Rejected malformed result summary')
                        continue
                    self.shard = data.pop('shard_bytes', None)
                    self.result = data
                    self._receipt({'workload': self.id, 'fence': self.fence, 'result': data, 'at': data.get('at')})

    def _receipt(self, payload):
        payload = {k: v for k, v in payload.items() if v is not None}
        if 'step' not in payload and self.progress.get('step') is not None:
            payload['step'] = self.progress['step']
        digest = verification.receipt_hash(self.head, payload)
        self.receipts.append({'payload': payload, 'prev_hash': self.head, 'hash': digest, 'signature': self.signer(digest)})
        self.head = digest
        self.last_receipt = time.time()
        self.head_file.write_text(json.dumps({'id': self.id, 'fence': self.fence, 'hash': digest}))

    def request_stop(self, grace_s):
        if self.process is None and self.state == 'starting' and self.stop_deadline is None:
            self.stop_deadline = time.time() + max(5, grace_s)  # the file transfer sees this and gives up
            return
        if self.process is None or self.process.poll() is not None:
            return
        if self.stop_deadline is None:
            self.stop_deadline = time.time() + max(5, grace_s)
            (self.workdir / 'STOP').write_text('stop')
            try:
                if WINDOWS:
                    self.process.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    os.killpg(self.process.pid, signal.SIGTERM)
            except (OSError, ValueError):
                pass
        elif time.time() > self.stop_deadline:
            self.process.kill()

    def poll(self):
        if self.process is None:
            return self.state
        code = self.process.poll()
        # Drain final stdout before announcing completion; a result often arrives just before exit.
        if code is not None and self.reader is not None:
            self.reader.join(timeout=1)
            if self.reader.is_alive():
                return self.state
        if code is not None and self.state == 'running':
            if self.files and code == 0 and self.stop_deadline is None:
                if self.push is None:  # 'succeeded' is reported only after the server accepted the output file
                    self.push = threading.Thread(target=self._deliver, daemon=True, name=f'up-{self.id[:8]}')
                    self.push.start()
                return self.state
            if self.files:
                self.files.forget(self.workdir)
            if self.stop_deadline is not None:
                self.state = 'stopped'
            else:
                self.state = 'succeeded' if code == 0 else 'failed'
                self.message = None if code == 0 else f'exited with code {code}'
        return self.state

    def report(self):
        state = self.poll()
        with self.lock:
            if getattr(self, '_terminal_shard_report', None):
                return self._terminal_shard_report
            out = {'id': self.id, 'fence': self.fence, 'state': state, 'started_at': self.started_at, 'progress': self.progress or None,
                   'checkpoint': self.checkpoint, 'receipts': self.receipts[:50], 'log_tail': self.logs[-200:] or None, 'message': self.message,
                   'result': self.result}
            if len(self.receipts) > 50 and state in ('succeeded', 'failed', 'stopped'):
                out['state'] = 'running'  # deliver the complete chain before the final report
            if out['state'] == 'succeeded' and self.spec.get('collect_shard') and self.shard:
                out['shard_bytes'] = self.shard
                self._terminal_shard_report = {k: v for k, v in out.items() if v is not None}
            self.receipts = self.receipts[50:]
            self.logs = []
        return {k: v for k, v in out.items() if v is not None}

    @property
    def finished(self):
        return self.state in ('succeeded', 'failed', 'stopped')


def _inside(path, root):
    """`path` if it resolves inside `root`, else None."""
    if not path:
        return None
    try:
        resolved, base = Path(path).resolve(), Path(root).resolve()
    except (OSError, ValueError):
        return None
    return str(resolved) if resolved == base or base in resolved.parents else None


class Executor:
    def __init__(self, workdir, signer, files=None):
        self.workdir = Path(workdir)
        self.files = files
        self.signer = signer
        self.tasks = {}

    def start(self, spec, refusal=None):
        if not SAFE_ID.fullmatch(str(spec.get('id', ''))):
            print(f'refusing a workload with an unsafe id: {str(spec.get("id"))[:80]!r}', flush=True)
            return None
        current = self.tasks.get(spec['id'])
        if current and current.fence == spec['fence']:
            return current
        if current and current.fence > spec['fence']:
            return current
        if current and not current.finished:
            current.request_stop(0)
            return current  # wait for the old process to exit before accepting another fence
        task = Task(spec, self.workdir, self.signer, self.files)
        self.tasks[spec['id']] = task
        if refusal:
            task.state, task.message = 'failed', refusal
        else:
            task.start()
        return task

    def stop(self, workload_id, fence, grace_s):
        task = self.tasks.get(workload_id)
        if task and (fence is None or task.fence == fence):
            task.request_stop(grace_s)

    def reports(self):
        out = []
        for wid, task in list(self.tasks.items()):
            if task.stop_deadline is not None and not task.finished:
                task.request_stop(0)  # escalate to kill after the grace period
            report = task.report()
            out.append(report)
            if task.finished and not task.receipts and not task.logs:
                task.reported = getattr(task, 'reported', 0) + 1
                if task.reported >= 3:  # the server has seen the final state; forget the task
                    del self.tasks[wid]
        return out

    def busy_gpus(self):
        return {i for t in self.tasks.values() if not t.finished for i in t.spec.get('gpu_indices') or []}

    def annotate_processes(self, rows):
        """Attribute current process identities, never names. Creation time fences PID reuse."""
        try:
            import psutil
        except ImportError:
            return [{**r, 'ownership_supported': False} for r in rows]
        tasks = [t for t in list(self.tasks.values()) if t.process is not None and not t.finished]
        for row in rows:
            supported = all(t.process_created_at is not None for t in tasks)
            for proc in row.get('processes', []):
                proc['ours'] = False
                try:
                    process = psutil.Process(proc['pid'])
                    identities = {(p.pid, p.create_time()) for p in [process, *process.parents()]}
                    for task in tasks:
                        if (task.process.pid, task.process_created_at) in identities and row.get('at', 0) >= task.started_at:
                            proc.update(ours=True, workload=task.id, fence=task.fence)
                            break
                except (psutil.Error, OSError):
                    supported = False  # exited, inaccessible or reused PID: don't accuse a workload
            row['ownership_supported'] = supported
        return rows
