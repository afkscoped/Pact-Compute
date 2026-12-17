"""An in-process machine for private-file tests: the real agent Executor, file transfer and signatures over the real HTTP
routes. Only the GPU is absent, so callers must label what they run on it as a processor or fixture run."""
import time
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from pact.db import session
from pact.platform import allocation
from pact.platform.agent.executor import Executor
from pact.platform.agent.files import Files
from pact.platform.inventory import sha
from pact.platform.models import Gpu, Node


class Machine:
    def __init__(self, client, org, pool, workdir, command=None, private=True):
        self.client, self.org, self.command = client, org, command
        self.id, self.token = f'files-{uuid.uuid4().hex[:8]}', 'node_' + uuid.uuid4().hex
        self.key, self.requests = Ed25519PrivateKey.generate(), []
        public = self.key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        with session(write=True) as db:
            db.add(Node(id=self.id, org_id=org, name=self.id, kind='bridge', provenance='real', lifecycle='ready', pool=pool,
                        labels={'private_files': private}, token_digest=sha(self.token), public_key=public, last_seen=time.time()))
            db.flush()
            db.add(Gpu(id=f'{self.id}:0', node_id=self.id, index=0, uuid=f'GPU-{self.id}', model='Test fixture, no GPU', catalog_id='rtx-3060-laptop', vram_mib=6144))
        self.executor = Executor(workdir, lambda digest: self.key.sign(digest.encode()).hex(), Files('http://test', self.token, send=self.send, pause=0.01))
        self.heartbeat()

    def send(self, method, path, body=None, headers=None, limit=None):
        self.requests.append((method, path))
        r = self.client.request(method, path, content=body, headers={'Authorization': 'Bearer ' + self.token, **(headers or {})})
        return r.status_code, r.content

    def heartbeat(self, free=5000):
        with session(write=True) as db:
            db.get(Node, self.id).last_seen = time.time()
            db.get(Gpu, f'{self.id}:0').last_metrics = {'at': time.time(), 'mem_free_mib': free, 'util': 0, 'temp_c': 40, 'power_w': 10}

    def sync(self):
        """One heartbeat: report, then follow the server's commands exactly as the agent loop does."""
        reports = self.executor.reports()
        r = self.client.post('/api/v2/agent/sync', json={'clock': time.time(), 'workloads': reports}, headers={'Authorization': 'Bearer ' + self.token})
        assert r.status_code == 200, r.text
        self.heartbeat()
        for command in r.json()['commands']:
            if command['type'] == 'start':
                spec = command['workload']
                if self.command:
                    from pact.platform.agent.executor import Task
                    Task.command = lambda task: self.command
                self.executor.start(spec)
            elif command['type'] == 'stop':
                self.executor.stop(command['id'], command.get('fence'), 1)
        return reports


def drive(machines, org, done, seconds=60):
    """Run the controller and every machine until done() or the time limit."""
    until = time.time() + seconds
    while time.time() < until:
        with session(write=True) as db:
            allocation.tick(db, org)
        for machine in machines:
            machine.sync()
        if done():
            return True
        time.sleep(0.1)
    return False
