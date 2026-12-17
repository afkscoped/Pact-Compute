"""Synthetic fixtures only. No device, owner data or paid credits."""
import base64
import hashlib
import io
from types import SimpleNamespace

import numpy as np
import pytest

from pact.platform.agent.executor import Task
from pact.platform.shard_files import decode, encode
from pact.platform.workloads.sdk import summary_digest


def fixture(start, n):
    values = np.full((n,960), start+1, dtype='<f4')
    raw = encode(values)
    params = dict(group_version=1, seed=123, row_start=start, images=n, batch_size=4)
    summary = [float(np.linalg.norm(values[0].astype(float)))]*min(n,64) + [1.0]*min(n-1,8)
    result = dict(summary=summary, digest=summary_digest(summary), rows=n, seed=123,
                  output_sha256=hashlib.sha256(raw).hexdigest(),
                  manifest=dict(version=1, row_start=start, template='embeddings', precision='fp16',
                                preprocessing='synthetic-f32-chw-224-v1', model='a'*64, inputs='b'*64, batch=4))
    return raw, params, result


def test_bounded_decoder():
    raw, params, result = fixture(0,128)
    assert len(base64.b64encode(raw)) < 660000
    assert decode(raw, params, result).shape == (128,960)
    with pytest.raises(ValueError):
        decode(raw[:-1], params, result)
    for data in (np.zeros((960,128)), np.full((128,960),np.nan), np.ones((128,960))*2):
        blob = encode(data.astype('<f4'))
        with pytest.raises(ValueError):
            decode(blob, params, dict(result,output_sha256=hashlib.sha256(blob).hexdigest()))


def test_terminal_retry_includes_receipts(tmp_path):
    task = Task(dict(id='demo',fence=2,collect_shard=True), tmp_path, lambda _: 'sig')
    task.shard = 'blob'
    task.state = 'succeeded'
    task.receipts = [{'hash':'demo'}]
    report = task.report()
    assert report['shard_bytes'] == 'blob' and report['receipts']
    assert task.report() == report


def test_assemble_orders_rows_and_rejects_unverified_and_stale(monkeypatch):
    from pact.platform import groups
    from pact.platform.shard_files import assemble
    jobs, objects = [], {}
    for start,n in ((2,3),(0,2)):
        raw, params, result = fixture(start,n)
        spec = dict(group_mode='real',group_digest='123',group_workers=2,group_rows=5,params=params)
        job = SimpleNamespace(id=str(start),spec=spec,kind='batch',fence=1,status='succeeded',
                              provenance='real',disputed_cents=0,charged_cents=0,
                              verification=dict(receipts_ok=True,result=result,
                                  reexecution=dict(status='identical',full_output_match=True)))
        jobs.append(job)
        objects[job.id] = job
        objects[job.id,1] = SimpleNamespace(content=raw)
    db = SimpleNamespace(get=lambda cls, key:objects.get(key))
    monkeypatch.setattr(groups,'summary',lambda db,w:groups.aggregate(w.spec,jobs))
    array = np.load(io.BytesIO(assemble(db,jobs[0])), allow_pickle=False)
    assert array.shape == (5,960)
    assert array[:,0].tolist() == [1,1,3,3,3]
    jobs[1].verification['reexecution']['status'] = 'pending'
    with pytest.raises(ValueError,match='verification'):
        assemble(db,jobs[0])
    jobs[1].verification['reexecution']['status'] = 'identical'
    jobs[1].fence = 2
    with pytest.raises(ValueError,match='Missing'):
        assemble(db,jobs[0])


from test_platform_allocation import world  # noqa: E402,F401


def test_signed_shard_storage_and_access(world):
    import time
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from fastapi import HTTPException
    from pact.db import session
    from pact.platform import allocation, inventory, verification
    from pact.platform.api import batch_output
    from pact.platform.models import Workload

    pool = 'file-' + str(time.time_ns())
    raw, params, result = fixture(0,3)
    keys = [Ed25519PrivateKey.generate() for _ in range(2)]
    with session(write=True) as db:
        nodes = []
        for i,key in enumerate(keys):
            node, token = inventory.create_enrollment(db, world['admin'], pool+str(i), 'Fixture', pool)
            pem = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
            node, _ = inventory.enroll(db, token, {'gpus': [dict(index=0,name='RTX 4050 Laptop GPU',
                memory_mib=6144,uuid=pool+str(i))]}, pem)
            node.lifecycle, node.last_seen = 'ready', time.time()
            nodes.append(node)
        w = allocation.submit(db, world['asha'], world['vision'], 'embeddings', pool=pool, params=params)
        w.spec = dict(w.spec,group_mode='real',group_version=1,group_digest=pool,group_workers=1,
                      group_rows=3,group_id=pool)
        wid = w.id
        def finish(job, index):
            node = nodes[index]
            job.status, job.provenance = 'admitted','real'
            job.placement = [dict(node_id=node.id,gpu_id=node.id+':0',units=1)]
            payload = dict(workload=job.id, fence=job.fence, result=result)
            digest = verification.receipt_hash('0'*64, payload)
            receipt = dict(payload=payload, prev_hash='0'*64, hash=digest, signature=keys[index].sign(digest.encode()).hex())
            report = dict(id=job.id,fence=job.fence,state='succeeded',receipts=[receipt])
            if not index:
                report['shard_bytes'] = base64.b64encode(raw).decode()
            allocation.apply_report(db,node,report,time.time())
            assert job.status == 'succeeded'
        finish(w,0)
        rerun = db.get(Workload,w.verification['reexecution']['workload_id'])
        finish(rerun,1)
        assert w.verification['reexecution']['full_output_match']
    assert batch_output(wid,world['asha']).body == raw
    with pytest.raises(HTTPException) as exc:
        batch_output(wid,world['ravi'])
    assert exc.value.status_code == 404


def test_batch_release_requires_current_ready_attempts(monkeypatch):
    from pact.platform import groups
    def peer(name):
        return SimpleNamespace(spec=dict(node_id=name,group_mode='real',group_workers=2),
            kind='batch',org_id='o',created_at=100,status='admitted',fence=1,placement=[dict(node_id=name)])
    a,b = peer('a'),peer('b')
    db = SimpleNamespace(get=lambda cls,k:SimpleNamespace(id=k,org_id='o',provenance='real'))
    monkeypatch.setattr(groups,'cohort',lambda *_:[a,b])
    monkeypatch.setattr(groups,'eligibility',lambda *_:None)
    monkeypatch.setattr(groups.allocation,'event',lambda *args,**kw:None)
    monkeypatch.setattr(groups.allocation,'set_json',lambda w,col,k,v:w.spec.update({k:v}))
    monkeypatch.setattr(groups.allocation,'stop',lambda db,w,target,msg:setattr(w,'status',target))
    b.status = 'pending'
    assert not groups.batch_ready(db,a,101)
    b.status = 'admitted'
    assert not groups.batch_ready(db,a,102)
    a.fence += 1
    assert not groups.batch_ready(db,b,103)
    assert not groups.batch_ready(db,a,109)
    assert groups.batch_ready(db,b,110)
    assert a.spec['dispatch_release']['at'] == b.spec['dispatch_release']['at'] == 110
    assert groups.batch_ready(db,a,111)
    assert not groups.batch_ready(db,a,119)
    assert a.status == 'cancelled'
    a,b = peer('a'),peer('b')
    assert not groups.batch_ready(db,a,131)
    assert a.status == b.status == 'cancelled'
