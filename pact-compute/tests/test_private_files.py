"""Private input files: cleaning, consent, tenant isolation, attempt leases, signed output, replay and deletion.

The worker here is a small fixture program (no model, no GPU). scripts/validate_private_files.py runs the real model."""
import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-files-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import select  # noqa: E402

from file_agent import Machine, drive  # noqa: E402
from pact import security  # noqa: E402
from pact.api import app  # noqa: E402
from pact.db import LedgerEntry, Member, session  # noqa: E402
from pact.platform import inputs  # noqa: E402
from pact.platform.agent.executor import Executor, Task  # noqa: E402
from pact.platform.agent.files import FileError, Files  # noqa: E402
from pact.platform.models import FileOutput, InputFile, InputSet, Node, Receipt, Workload  # noqa: E402

PASSWORD = 'private-files-password'
WORKER = '''
import hashlib, json, os
from pathlib import Path
from pact.platform.workloads import sdk
p, folder = sdk.params(), Path(sdk.workdir())
lease = json.loads((folder / "inputs" / "manifest.json").read_text())
items = []
for r in lease["rows"]:
    data = (folder / "inputs" / f"{r['row']}.png").read_bytes()
    assert hashlib.sha256(data).hexdigest() == r["sha256"]
    first = data[60] % 900
    items.append({"row": r["row"], "sha256": r["sha256"], "predictions": [
        {"class_index": first + i, "label": f"label {first + i}", "probability": v} for i, v in enumerate([0.5, 0.2, 0.1, 0.05, 0.01])]})
raw = json.dumps({"version": 1, "task": p["task"], "inputs_sha256": p["inputs_sha256"], "items": items}).encode()
(folder / "output.json").write_bytes(raw)
sdk.result(sdk.summary_digest([0.5] * len(items)), [0.5] * len(items), rows=len(items), rejected_rows=[], output_sha256=hashlib.sha256(raw).hexdigest(),
           manifest={"version": 1, "inputs": p["inputs_sha256"], "row_start": p["row_start"], "weights": "a" * 64}, runtime={"device": DEVICE}, timings={"model_s": 0.1})
'''


def worker(device='cuda', edit=''):
    return [sys.executable, '-c', WORKER.replace('DEVICE', repr(device)) + edit]


def picture(colour=(200, 30, 30), kind='PNG', size=(64, 48), **kw):
    out = io.BytesIO()
    Image.new('RGB', size, colour).save(out, format=kind, **kw)
    return out.getvalue()


def upload(client, project, files=None, **more):
    body = {'project_id': project, 'request_id': uuid.uuid4().hex, **more}
    if files:
        body['images'] = [{'name': n, 'content': base64.b64encode(raw).decode()} for n, raw in files]
    return client.post('/api/v2/inputs', json=body)


@pytest.fixture(autouse=True)
def restore_command(monkeypatch):
    monkeypatch.setattr(Task, 'command', Task.command)  # machines replace it; put the real one back afterwards


@pytest.fixture(scope='module')
def world():
    with TestClient(app) as admin:
        assert admin.post('/api/v2/auth/login', json={'username': 'admin', 'password': os.environ['PACT_ADMIN_PASSWORD']}).status_code == 200
        s = uuid.uuid4().hex[:6]
        people = {}
        with session(write=True) as db:
            for name in ('owner', 'colleague', 'stranger'):
                db.add(Member(org_id=security.ORG_ID, username=f'{name}{s}', password=security.password_digest(PASSWORD), role='consumer'))
        for name in ('owner', 'colleague', 'stranger'):
            people[name] = TestClient(app)
            assert people[name].post('/api/v2/auth/login', json={'username': f'{name}{s}', 'password': PASSWORD}).status_code == 200
        dept = admin.post('/api/v2/departments', json={'slug': f'fd{s}', 'name': 'Files'}).json()
        project = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': f'fp{s}', 'name': 'Files', 'quota': 4, 'pool': f'files{s}'}).json()
        for name in ('owner', 'colleague'):
            assert admin.post(f'/api/v2/projects/{project["id"]}/members', json={'username': f'{name}{s}'}).status_code == 200
        assert admin.post(f'/api/v2/credits/projects/{project["id"]}/fund', json={'credits': 500}).status_code == 200
        yield SimpleNamespace(admin=admin, project=project['id'], pool=f'files{s}', machine=TestClient(app), **people)


def jobs(set_id, *states):
    with session() as db:
        rows = [w for w in db.scalars(select(Workload).where(Workload.template == 'image-batch')) if w.spec['params']['input_set'] == set_id]
        return rows and all(w.status in (states or ('succeeded', 'failed', 'cancelled')) for w in rows)


# ---------------------------------------------------------------- upload

def test_images_are_rewritten_without_metadata_or_the_original_bytes(world):
    exif = Image.Exif()
    exif[0x010E] = 'home address in the description'
    raw = picture(kind='JPEG', exif=exif)
    made = upload(world.owner, world.project, [('../../my cat?.jpg', raw)]).json()
    with session() as db:
        row = db.get(InputFile, (made['id'], 0))
        assert b'home address' in raw and b'home address' not in row.content and row.content != raw
        with Image.open(io.BytesIO(row.content)) as image:
            assert image.size == (256, 256) and not image.getexif() and not image.info
        assert '/' not in row.name and '?' not in row.name
        assert db.get(InputSet, made['id']).digest == hashlib.sha256(inputs.canonical(db.get(InputSet, made['id']).manifest)).hexdigest()


@pytest.mark.parametrize('raw,why', [
    (b'<script>alert(1)</script>', 'readable'), (b'\x89PNG\r\n\x1a\n' + b'0' * 50, 'readable'), (picture()[:-30], 'readable'),
    (picture(size=(3000, 3000)), 'four megapixels'), (picture(kind='GIF'), 'readable')])
def test_bad_files_are_refused_and_nothing_is_stored(world, raw, why):
    with session() as db:
        before = len(list(db.scalars(select(InputSet.id))))
    r = upload(world.owner, world.project, [('good.png', picture()), ('bad.png', raw)])
    assert r.status_code in (400, 413) and why in r.json()['detail']
    with session() as db:
        assert len(list(db.scalars(select(InputSet.id)))) == before


def test_limits_and_animation(world):
    with pytest.raises(inputs.InputError, match='between 1 byte'):
        inputs.normalise(b'x' * (inputs.MAX_BYTES + 1))
    frames = io.BytesIO()
    Image.new('RGB', (9, 9)).save(frames, format='WEBP', save_all=True, append_images=[Image.new('RGB', (9, 9), (255, 0, 0))])
    with pytest.raises(inputs.InputError, match='Animated'):
        inputs.normalise(frames.getvalue())
    with pytest.raises(inputs.InputError, match='between 1 and 32'):
        inputs.create(None, None, None, [('a', b'')] * 33)
    with pytest.raises(inputs.InputError, match='together'):
        inputs.create(None, None, None, [('a', b'x' * 900_000)] * 20)


def test_a_repeated_upload_returns_the_same_set(world):
    body = {'project_id': world.project, 'request_id': 'ab' * 16}
    first, second = world.owner.post('/api/v2/inputs', json=body).json(), world.owner.post('/api/v2/inputs', json=body).json()
    assert first['id'] == second['id'] and first['count'] == 4


# ---------------------------------------------------------------- consent and isolation

def test_only_the_uploader_sees_the_images(world, tmp_path):
    made = upload(world.owner, world.project, [('secret-name.png', picture())]).json()
    for other in (world.colleague, world.stranger, world.admin):
        for call in (other.get(f'/api/v2/inputs/{made["id"]}'), other.get(f'/api/v2/inputs/{made["id"]}/output'),
                     other.post(f'/api/v2/inputs/{made["id"]}/withdraw'), other.post(f'/api/v2/inputs/{made["id"]}/submit', json={'machines': ['x'], 'consent': True})):
            assert call.status_code == 404 and 'secret-name' not in call.text
        assert made['id'] not in other.get('/api/v2/inputs').text
    assert upload(world.stranger, world.project).status_code == 403
    assert world.owner.get(f'/api/v2/inputs/{made["id"]}').json()['rows'][0]['name'] == 'secret-name.png'


def test_the_uploader_can_see_each_stored_image_beside_its_result(world):
    made = upload(world.owner, world.project, [('a.png', picture()), ('b.png', picture((20, 160, 40)))]).json()
    got = world.owner.get(f'/api/v2/inputs/{made["id"]}/files/1')
    assert got.status_code == 200 and got.headers['content-type'] == 'image/png' and 'no-store' in got.headers['cache-control']
    image = Image.open(io.BytesIO(got.content))
    assert image.size == (256, 256) and image.getpixel((128, 128)) == (20, 160, 40)
    assert hashlib.sha256(got.content).hexdigest() == world.owner.get(f'/api/v2/inputs/{made["id"]}').json()['rows'][1]['sha256']
    assert world.owner.get(f'/api/v2/inputs/{made["id"]}/files/7').status_code == 404
    for other in (world.colleague, world.stranger, world.admin):
        assert other.get(f'/api/v2/inputs/{made["id"]}/files/0').status_code == 404
    assert world.owner.post(f'/api/v2/inputs/{made["id"]}/withdraw').status_code == 200
    assert world.owner.get(f'/api/v2/inputs/{made["id"]}/files/0').status_code == 410


def test_consent_and_owner_permission_come_first(world, tmp_path):
    off = Machine(world.machine, security.ORG_ID, world.pool, tmp_path / 'off', private=False)
    on = Machine(world.machine, security.ORG_ID, world.pool, tmp_path / 'on')
    made = upload(world.owner, world.project).json()
    go = lambda **body: world.owner.post(f'/api/v2/inputs/{made["id"]}/submit', json=body)  # noqa: E731
    assert go(machines=[on.id], consent=False).status_code == 400
    refused = go(machines=[off.id], consent=True)
    assert refused.status_code == 409 and 'not switched on private file jobs' in refused.json()['detail']
    on.heartbeat(free=200)
    assert 'needs 1000 MiB' in go(machines=[on.id], consent=True).json()['detail']
    with session() as db:
        assert db.get(InputSet, made['id']).consent is None
    direct = world.owner.post('/api/v2/workloads', json={'project_id': world.project, 'template': 'image-batch', 'params': {'input_set': made['id']}})
    assert direct.status_code == 400 and direct.json()['code'] == 'private_files'
    seen = {m['id']: m for m in world.owner.get('/api/v2/inputs/options').json()['machines']}
    assert seen[off.id]['eligible'] is False and off.id not in world.stranger.get('/api/v2/inputs/options').text


# ---------------------------------------------------------------- end to end

def test_files_travel_to_two_machines_and_come_back_in_order(world, tmp_path):
    a, b = (Machine(world.machine, security.ORG_ID, world.pool, tmp_path / n, command=worker()) for n in 'ab')
    made = upload(world.owner, world.project, [(f'{i}.png', picture((40 * i, 9, 9))) for i in range(5)]).json()
    sent = world.owner.post(f'/api/v2/inputs/{made["id"]}/submit', json={'machines': [a.id, b.id], 'consent': True})
    assert sent.status_code == 200, sent.text
    again = world.owner.post(f'/api/v2/inputs/{made["id"]}/submit', json={'machines': [a.id, b.id], 'consent': True})
    assert [w['id'] for w in again.json()] == [w['id'] for w in sent.json()]  # a double click adds no job
    assert world.owner.get(f'/api/v2/inputs/{made["id"]}/output').status_code == 409
    assert drive([a, b], security.ORG_ID, lambda: jobs(made['id']))
    out = world.owner.get(f'/api/v2/inputs/{made["id"]}').json()
    assert out['complete'] and [r['row'] for r in out['rows']] == list(range(5)) and all(len(r['predictions']) == 5 for r in out['rows'])
    assert [(p['start'], p['end'], p['machine'], p['status']) for p in out['parts']] == [(0, 3, a.id, 'succeeded'), (3, 5, b.id, 'succeeded')]
    rows = lambda m: {p.split('/')[-1].split('?')[0] for _, p in m.requests if '/inputs/' in p}  # noqa: E731
    assert rows(a) == {'0', '1', '2'} and rows(b) == {'3', '4'}  # each machine saw only its own rows
    download = world.owner.get(f'/api/v2/inputs/{made["id"]}/output')
    assert download.status_code == 200 and download.headers['cache-control'].startswith(('private', 'no-store'))
    assert not list(tmp_path.rglob('*.png')) and not list(tmp_path.rglob('output.json'))  # nothing stays on the machines
    with session() as db:
        w = db.get(Workload, out['parts'][0]['job'])
        assert w.verification['receipts_ok'] is True and w.verification['reexecution']['status'] == 'not_sampled'
        stored = json.dumps([r.payload for r in db.scalars(select(Receipt).where(Receipt.workload_id == w.id))]) + json.dumps(w.spec)
        assert '0.png' not in stored
    # A finished attempt no longer opens the files.
    assert a.send('GET', f'/api/v2/agent/workloads/{out["parts"][0]["job"]}/inputs/0?fence=1')[0] == 404


def test_leases_name_one_machine_one_attempt_and_its_rows(world, tmp_path):
    a, b = (Machine(world.machine, security.ORG_ID, world.pool, tmp_path / n, command=worker()) for n in 'ab')
    made = upload(world.owner, world.project).json()
    w = world.owner.post(f'/api/v2/inputs/{made["id"]}/submit', json={'machines': [a.id, b.id], 'consent': True}).json()[0]
    path = f'/api/v2/agent/workloads/{w["id"]}/inputs'
    assert a.send('GET', f'{path}?fence=0')[0] == 404  # not admitted yet
    with session(write=True) as db:
        from pact.platform import allocation
        allocation.tick(db, security.ORG_ID)
        fence = db.get(Workload, w['id']).fence
    assert a.send('GET', f'{path}?fence={fence}')[0] == 200 and a.send('GET', f'{path}/1?fence={fence}')[0] == 200
    assert b.send('GET', f'{path}?fence={fence}')[0] == 404
    assert a.send('GET', f'{path}/2?fence={fence}')[0] == 404  # the other machine's row
    assert a.send('GET', f'{path}?fence={fence - 1}')[0] == 404
    assert world.owner.get(f'{path}?fence={fence}').status_code == 401
    junk = b'{}'
    assert a.send('POST', f'/api/v2/agent/workloads/{w["id"]}/output?fence={fence}', junk, {'X-Content-SHA256': hashlib.sha256(junk).hexdigest()})[0] == 400
    assert world.owner.post(f'/api/v2/inputs/{made["id"]}/withdraw').json()['state'] == 'withdrawn'
    assert a.send('GET', f'{path}?fence={fence}')[0] == 404
    with session() as db:
        assert all(f.content is None for f in db.scalars(select(InputFile).where(InputFile.set_id == made['id'])))
    drive([a, b], security.ORG_ID, lambda: jobs(made['id']), 20)
    with session() as db:
        assert db.get(Workload, w['id']).status == 'cancelled' and not db.get(FileOutput, (w['id'], fence))
        assert db.scalar(select(LedgerEntry.held_delta).where(LedgerEntry.key == f'prelease:{w["id"]}')) < 0  # the hold went back


@pytest.mark.parametrize('command,why', [
    (worker(device='cpu'), 'processor instead of the GPU'),
    (worker(edit='\n(folder / "output.json").write_text("{}")'), 'no longer allows|does not match|file'),
    (worker(edit='\n(folder / "output.json").unlink()'), 'without a usable output'),
    ([sys.executable, '-c', 'raise SystemExit(3)'], 'code 3')])
def test_a_wrong_or_missing_output_fails_the_job(world, tmp_path, command, why):
    import re
    m = Machine(world.machine, security.ORG_ID, world.pool, tmp_path / 'm', command=command)
    made = upload(world.owner, world.project).json()
    world.owner.post(f'/api/v2/inputs/{made["id"]}/submit', json={'machines': [m.id], 'consent': True})
    assert drive([m], security.ORG_ID, lambda: jobs(made['id']))
    part = world.owner.get(f'/api/v2/inputs/{made["id"]}').json()
    assert part['parts'][0]['status'] == 'failed' and re.search(why, part['parts'][0]['message']) and not part['complete']
    assert all(r['missing'] for r in part['rows']) and not list(tmp_path.rglob('*.png'))


@pytest.mark.parametrize('edit,status', [('', 'identical'), ('other', 'mismatch')])
def test_a_named_second_machine_repeats_the_work(world, tmp_path, edit, status):
    a, b = (Machine(world.machine, security.ORG_ID, world.pool, tmp_path / n, command=worker()) for n in 'ab')
    spare = Machine(world.machine, security.ORG_ID, world.pool, tmp_path / 'c', command=worker())
    if edit:
        b.command = [sys.executable, '-c', WORKER.replace('DEVICE', "'cuda'").replace('% 900', '% 400 + 500')]
    made = upload(world.owner, world.project).json()
    sent = world.owner.post(f'/api/v2/inputs/{made["id"]}/submit', json={'machines': [a.id], 'consent': True, 'replay_on': b.id})
    assert sent.status_code == 200, sent.text

    def finished():
        with session() as db:
            return db.get(Workload, sent.json()[0]['id']).verification.get('reexecution', {}).get('status') not in (None, 'pending')
    assert drive([a, b, spare], security.ORG_ID, finished)
    part = world.owner.get(f'/api/v2/inputs/{made["id"]}').json()['parts']
    assert len(part) == 1 and part[0]['replay'] == status
    assert not spare.requests  # a disagreement never sends private images to a machine nobody named


# ---------------------------------------------------------------- output checks, transfer retries, expiry

def test_output_validation_rejects_each_kind_of_damage():
    rows = [{'row': 0, 'sha256': 'a' * 64, 'bytes': 1}, {'row': 1, 'sha256': 'b' * 64, 'bytes': 1}]
    s = SimpleNamespace(task='classify', digest='d' * 64, manifest={'rows': rows})
    w = SimpleNamespace(spec={'params': {'row_start': 0, 'rows': 2}})
    good = [{'class_index': i, 'label': 'x', 'probability': p} for i, p in enumerate([0.5, 0.2, 0.1, 0.05, 0.01])]

    def doc(**change):
        d = {'version': 1, 'task': 'classify', 'inputs_sha256': 'd' * 64, 'items': [{'row': r['row'], 'sha256': r['sha256'], 'predictions': good} for r in rows]}
        d.update(change)
        return json.dumps(d).encode()
    assert inputs.check_output(doc(), w, s)
    one = {'row': 0, 'sha256': 'a' * 64}
    two = {'row': 1, 'sha256': 'b' * 64, 'predictions': good}
    assert inputs.check_output(doc(items=[{**one, 'error': 'unreadable'}, two]), w, s)
    for bad in (doc(items=[two]), doc(items=[two, {**one, 'predictions': good}]), doc(inputs_sha256='e' * 64), doc(items=[{**one, 'predictions': good[:4]}, two]),
                doc(items=[{**one, 'predictions': good[::-1]}, two]), doc(items=[{**one, 'predictions': [{**good[0], 'probability': float('nan')}, *good[1:]]}, two]),
                doc(items=[{**one, 'error': 'x', 'predictions': good}, two]), b'[' * 100_000, b'\xff'):
        with pytest.raises(inputs.InputError):
            inputs.check_output(bad, w, s)
    s.task = 'embed'
    unit = [1.0] + [0.0] * 959
    both = lambda v: doc(task='embed', items=[{**one, 'embedding': v}, {'row': 1, 'sha256': 'b' * 64, 'embedding': unit}])  # noqa: E731
    assert inputs.check_output(both(unit), w, s)
    for v in (unit[:-1], [2.0] + unit[1:], ['1'] + unit[1:]):
        with pytest.raises(inputs.InputError):
            inputs.check_output(both(v), w, s)


def test_transfer_retries_then_gives_up_and_checks_every_digest(tmp_path):
    png, calls = b'pixels', []
    lease = {'digest': 'd', 'rows': [{'row': 0, 'sha256': hashlib.sha256(png).hexdigest(), 'bytes': 6}]}
    spec = {'id': 'w', 'fence': 1, 'params': {'inputs_sha256': 'd'}}

    def flaky(method, path, **_):
        calls.append(path)
        if len(calls) == 1:
            raise OSError('link down')
        return (503, b'') if len(calls) == 2 else (200, png if '/inputs/0' in path else json.dumps(lease).encode())
    Files('http://x', 't', send=flaky, pause=0).pull(spec, tmp_path)
    assert (tmp_path / 'inputs' / '0.png').read_bytes() == png
    for send, why in ((lambda *a, **k: (500, b''), 'three times'), (lambda *a, **k: (404, b''), 'no longer allows'),
                      (lambda m, p, **k: (200, b'pixelz' if '/inputs/0' in p else json.dumps(lease).encode()), 'digest')):
        with pytest.raises(FileError, match=why):
            Files('http://x', 't', send=send, pause=0).pull(spec, tmp_path)
    with pytest.raises(FileError, match='Stopped'):
        Files('http://x', 't', send=flaky, pause=0).pull(spec, tmp_path, lambda: True)


def test_an_agent_without_permission_refuses_before_any_transfer(tmp_path):
    task = Executor(tmp_path, lambda d: 'x').start({'id': 'w1', 'fence': 1, 'template': 'image-batch', 'module': 'pact.platform.workloads.image_batch', 'params': {}})
    assert task.state == 'failed' and 'not enabled private file jobs' in task.message and task.process is None


def test_expiry_deletes_pixels_but_keeps_the_digest_record(world):
    made = upload(world.owner, world.project).json()
    with session(write=True) as db:
        assert inputs.expire(db, security.ORG_ID, made['expires_at'] + 1) >= 1
        s = db.get(InputSet, made['id'])
        assert s.state == 'expired' and s.digest == made['digest']
        assert all(f.content is None for f in db.scalars(select(InputFile).where(InputFile.set_id == s.id)))
    r = world.owner.post(f'/api/v2/inputs/{made["id"]}/submit', json={'machines': ['x'], 'consent': True})
    assert r.status_code == 409 and 'Upload them again' in r.json()['detail']


def test_shares_cover_every_row_once():
    for total in range(1, 33):
        for n in range(1, min(3, total) + 1):
            parts = inputs.shares(total, list(range(n)))
            assert [r for _, a, b in parts for r in range(a, b)] == list(range(total)) and all(b > a for _, a, b in parts)
