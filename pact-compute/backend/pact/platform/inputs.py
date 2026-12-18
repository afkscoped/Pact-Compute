"""Private input files for v2 workloads: validate, consent, hand to one named machine, check the output, forget.

Flow: ``create`` decodes and normalises every image before anything is stored or held, ``submit`` records consent for
named machines and creates one pinned workload per machine, the agent reads its rows with its node token while its
attempt (fence) is current, the worker signs a result manifest, ``accept_output`` checks the returned file against the
input manifest and ``completed`` refuses a finished job whose output does not match what was signed.

Privacy: the original bytes are never stored, only re-encoded pixels without metadata. File names stay in the
submitter's own view. Pixels are deleted when the set expires or is withdrawn; redacted metadata and digests remain.
"""
import base64
import binascii
import hashlib
import io
import json
import math
import re
import time

from sqlalchemy import delete, select

from ..db import uid
from .models import FileOutput, Gpu, InputFile, InputSet, Node, Workload

TEMPLATE = 'image-batch'
TASKS = {'classify': 'Five most likely ImageNet labels per image', 'embed': 'A 960-number feature vector per image, for similarity search'}
MODEL = 'MobileNetV3-Large IMAGENET1K_V2'
PREPROCESSING = 'fit-256-rgb-png-v1'
MAX_FILES, MAX_BYTES, MAX_PIXELS, MAX_OUTPUT = 32, 1_000_000, 4_000_000, 4_000_000
MAX_TOTAL = 16_000_000  # base64 of this still fits the API's 24 MB request limit
RETENTION_H = 24
CLASSES, DIMENSION = 1000, 960
CONSENT = ('I allow the named machines to receive these images. The owner of a machine could look at them while the job runs. '
           'PACT deletes the pixels after the retention time or when I withdraw them.')


class InputError(Exception):
    def __init__(self, message, code='input', status=400):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- upload

def normalise(raw):
    """Decode one untrusted image in a bounded parser; return clean PNG bytes without metadata."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    if not raw or len(raw) > MAX_BYTES:
        raise InputError(f'Each image must be between 1 byte and {MAX_BYTES // 1000} kB.', 'too_large', 413)
    try:
        with Image.open(io.BytesIO(raw), formats=['PNG', 'JPEG', 'WEBP']) as image:
            if image.width * image.height > MAX_PIXELS:  # checked before the pixels are decoded
                raise InputError('An image has more than four megapixels.', 'too_many_pixels', 413)
            if getattr(image, 'n_frames', 1) != 1:
                raise InputError('Animated images are not supported.', 'animated')
            clean = ImageOps.fit(ImageOps.exif_transpose(image).convert('RGB'), (256, 256))
    except InputError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as error:
        raise InputError('One file is not a readable PNG, JPEG or WebP image.', 'unreadable') from error
    out = io.BytesIO()
    Image.frombytes('RGB', clean.size, clean.tobytes()).save(out, format='PNG')  # a fresh image carries no metadata
    return out.getvalue()


def create(db, actor, project, files, task='classify', hours=RETENTION_H, request_id=None, now=None):
    """files: [(name, bytes)]. Every file is checked before any row is written."""
    now = now or time.time()
    if task not in TASKS:
        raise InputError('Choose classify or embed.', 'task')
    if not 1 <= len(files) <= MAX_FILES:
        raise InputError(f'Choose between 1 and {MAX_FILES} images.', 'count')
    if not 1 <= hours <= 168:
        raise InputError('Keep the images for 1 to 168 hours.', 'retention')
    if request_id:
        again = db.scalar(select(InputSet).where(InputSet.member_id == actor.id, InputSet.request_id == request_id))
        if again:
            return again
    if sum(len(raw) for _, raw in files) > MAX_TOTAL:
        raise InputError(f'All images together must stay under {MAX_TOTAL // 1_000_000} MB.', 'too_large', 413)
    clean = [(re.sub(r'[^\w. -]', '_', name or '')[-100:] or f'image-{i + 1}', sha(raw), normalise(raw)) for i, (name, raw) in enumerate(files)]
    rows = [{'row': i, 'sha256': sha(png), 'bytes': len(png)} for i, (_, _, png) in enumerate(clean)]
    manifest = {'version': 1, 'task': task, 'model': MODEL, 'preprocessing': PREPROCESSING, 'rows': rows}
    s = InputSet(id=uid(), org_id=project.org_id, project_id=project.id, member_id=actor.id, request_id=request_id, state='ready', task=task,
                 manifest=manifest, digest=sha(canonical(manifest)), created_at=now, expires_at=now + hours * 3600)
    db.add(s)
    db.flush()
    db.add_all(InputFile(set_id=s.id, row=i, name=name, source_sha256=source, content=png) for i, (name, source, png) in enumerate(clean))
    db.flush()
    return s


def decode_uploads(items):
    """[{name, content(base64)}] from the JSON body, bounded before decoding."""
    out = []
    for item in items:
        if len(item.content) > MAX_BYTES * 4 // 3 + 8:
            raise InputError(f'{item.name[:60]} is larger than {MAX_BYTES // 1000} kB.', 'too_large', 413)
        try:
            out.append((item.name, base64.b64decode(item.content, validate=True)))
        except (binascii.Error, ValueError) as error:
            raise InputError('One file was damaged in transit.', 'encoding') from error
    return out


def samples():
    """Four drawings made here, so a demo never needs somebody's photo. Two of them are identical on purpose."""
    from PIL import Image, ImageDraw
    out = []
    for name, colour, shape in (('circle.png', (214, 64, 52), 'ellipse'), ('stripes.png', (40, 90, 170), 'stripes'),
                                ('circle-copy.png', (214, 64, 52), 'ellipse'), ('square.png', (30, 150, 90), 'rectangle')):
        canvas = Image.new('RGB', (320, 240), (236, 236, 230))
        draw = ImageDraw.Draw(canvas)
        if shape == 'stripes':
            for x in range(0, 320, 40):
                draw.rectangle((x, 0, x + 18, 240), fill=colour)
        else:
            getattr(draw, shape)((90, 50, 230, 190), fill=colour)
        raw = io.BytesIO()
        canvas.save(raw, format='PNG')
        out.append((name, raw.getvalue()))
    return out


def get(db, actor, set_id, lock=False):
    """Only the person who uploaded the files can open the set, administrators included in that rule."""
    stmt = select(InputSet).where(InputSet.id == set_id, InputSet.org_id == actor.org_id, InputSet.member_id == actor.id)
    s = db.scalar(stmt.with_for_update() if lock else stmt)
    if not s:
        raise InputError('Input set not found.', 'not_found', 404)
    return s


def picture(db, actor, set_id, row):
    """One stored image (the clean 256 x 256 PNG the machines received), for its uploader only, while it is kept."""
    s = get(db, actor, set_id)
    item = db.get(InputFile, (s.id, row))
    if item is None:
        raise InputError('No such image.', 'not_found', 404)
    if item.content is None:
        raise InputError('This image is no longer stored.', 'gone', 410)
    return item.content


# ---------------------------------------------------------------- choosing machines

def machines(db, org_id, pool=None, now=None):
    """Every physical machine with the reason it can or cannot take private files right now."""
    from .workloads import TEMPLATES
    now, out = now or time.time(), []
    need = TEMPLATES[TEMPLATE]['min_vram_mib']
    stmt = select(Node).where(Node.org_id == org_id, Node.kind != 'simulated', Node.lifecycle != 'retired')
    for node in db.scalars(stmt.where(Node.pool == pool) if pool else stmt):
        gpu = db.scalar(select(Gpu).where(Gpu.node_id == node.id).order_by(Gpu.index).limit(1))
        free = (gpu.last_metrics or {}).get('mem_free_mib') if gpu else None
        fresh = bool(gpu and now - (gpu.last_metrics or {}).get('at', 0) < 30)
        reason = ('It has no GPU on record.' if not gpu else 'The owner has not switched on private file jobs.' if not (node.labels or {}).get('private_files')
                  else 'Its owner is using it.' if node.reclaimed else f'It is {node.lifecycle}.' if node.lifecycle != 'ready'
                  else 'It has not reported in the last 30 seconds.' if now - (node.last_seen or 0) > 30
                  else 'Its free memory is unknown.' if not fresh or free is None
                  else f'It has {free} MiB free and the model needs {need} MiB.' if free < need else None)
        out.append({'id': node.id, 'name': node.name, 'pool': node.pool, 'gpu': gpu.model if gpu else None, 'free_mib': free if fresh else None,
                    'needs_mib': need, 'rtt_ms': node.rtt_ms, 'eligible': reason is None, 'reason': reason or 'Ready for private files.'})
    # Simulated (KWOK-style) machines are listed too, never eligible: they have no GPU to read real pictures on, so any
    # labels would be invented. Their capacity is used through Request a GPU, Cluster and slicing and offers instead.
    sims = select(Node).where(Node.org_id == org_id, Node.kind == 'simulated', Node.lifecycle != 'retired')
    for node in db.scalars(sims.where(Node.pool == pool) if pool else sims):
        gpu = db.scalar(select(Gpu).where(Gpu.node_id == node.id).order_by(Gpu.index).limit(1))
        out.append({'id': node.id, 'name': node.name, 'pool': node.pool, 'gpu': gpu.model if gpu else None, 'free_mib': None, 'needs_mib': need,
                    'rtt_ms': None, 'eligible': False, 'simulated': True,
                    'reason': 'Simulated (KWOK) GPU: it cannot read real pictures, so results would be invented. Use it on Request a GPU or Cluster and slicing.'})
    return sorted(out, key=lambda m: (not m['eligible'], m.get('simulated', False), m['name']))


def estimate(s, machine):
    """Transfer size is exact. Time is a lower bound from round trips, because link speed is not measured."""
    size = sum(r['bytes'] for r in s.manifest['rows'])
    rtt = machine.get('rtt_ms')
    return {'bytes': size, 'round_trips': len(s.manifest['rows']) + 1,
            'at_least_s': round((len(s.manifest['rows']) + 1) * rtt / 1000, 2) if rtt is not None else None}


def shares(total, nodes):
    """Contiguous row ranges, as equal as possible, in the order the machines were chosen."""
    base, extra, start, out = total // len(nodes), total % len(nodes), 0, []
    for i, node in enumerate(nodes):
        size = base + (i < extra)
        out.append((node, start, start + size))
        start += size
    return out


def submit(db, actor, set_id, nodes, consent, replay_on=None, cpu_reference=False, now=None):
    """One pinned workload per consented machine. There is no automatic replacement machine: that needs new consent."""
    from . import allocation
    now = now or time.time()
    s = get(db, actor, set_id, lock=True)
    if s.state != 'ready' or s.expires_at <= now:
        raise InputError('These images have expired or were withdrawn. Upload them again.', 'expired', 409)
    if consent is not True:
        raise InputError('Confirm that the named machines may receive the images.', 'consent')
    rows = s.manifest['rows']
    if not nodes or len(set(nodes)) != len(nodes) or len(nodes) > len(rows) or replay_on in nodes:
        raise InputError('Choose different machines, and no more machines than images.', 'machines')
    if s.batch_id:
        return jobs(db, s)  # a repeated click returns the same jobs
    ready = {m['id']: m for m in machines(db, s.org_id, now=now)}
    for node in [*nodes, *([replay_on] if replay_on else [])]:
        if not ready.get(node, {}).get('eligible'):
            raise InputError(f'{ready.get(node, {}).get("name", "That machine")} cannot take this job. {ready.get(node, {}).get("reason", "It is not registered here.")}',
                             'machine', 409)
    s.batch_id = uid()
    s.consent = {'version': 1, 'text_sha256': sha(CONSENT.encode()), 'by': actor.id, 'at': now, 'machines': [*nodes, *([replay_on] if replay_on else [])]}
    out = []
    for i, (node, start, end) in enumerate(shares(len(rows), nodes)):
        w = allocation.submit(db, actor, s.project_id, TEMPLATE, f'images-{s.batch_id[:6]}-{i}', 'whole', 1, db.get(Node, node).pool, None, 600,
                              {'input_set': s.id, 'inputs_sha256': s.digest, 'task': s.task, 'row_start': start, 'rows': end - start, 'batch_id': s.batch_id,
                               **({'cpu_reference': True} if cpu_reference else {})}, node_id=node, private_files=True)
        if replay_on:
            w.spec = {**w.spec, 'verify_on': replay_on}
        out.append(w)
    db.flush()
    return out


def jobs(db, s):
    if not s.batch_id:
        return []
    found = [w for w in db.scalars(select(Workload).where(Workload.org_id == s.org_id, Workload.project_id == s.project_id, Workload.template == TEMPLATE))
             if w.spec['params'].get('input_set') == s.id]
    return sorted((w for w in found if w.kind != 'verification'), key=lambda w: w.spec['params']['row_start'])


# ---------------------------------------------------------------- the machine's side

def lease(db, node, workload_id, fence, now=None):
    """The input set this machine may read right now, or an error that does not say which condition failed."""
    from .inventory import ACTIVE
    w = db.get(Workload, workload_id)
    s = db.get(InputSet, (w.spec.get('params') or {}).get('input_set', '')) if w and w.template == TEMPLATE else None
    ok = (w and s and w.org_id == node.org_id == s.org_id and w.project_id == s.project_id and w.member_id == s.member_id and w.fence == fence and w.status in ACTIVE
          and any(p['node_id'] == node.id for p in w.placement or []) and s.state == 'ready' and s.expires_at > (now or time.time())
          and node.id in (s.consent or {}).get('machines', []) and s.digest == w.spec['params'].get('inputs_sha256') and not node.reclaimed)
    if not ok:
        raise InputError('No current file lease for this attempt.', 'lease', 404)
    return w, s


def _mine(w, s):
    start = w.spec['params']['row_start']
    return s.manifest['rows'][start:start + w.spec['params']['rows']]


def lease_manifest(db, node, workload_id, fence):
    w, s = lease(db, node, workload_id, fence)
    return {'digest': s.digest, 'task': s.task, 'model': MODEL, 'preprocessing': PREPROCESSING, 'rows': _mine(w, s)}


def lease_row(db, node, workload_id, fence, row):
    w, s = lease(db, node, workload_id, fence)
    if row not in {r['row'] for r in _mine(w, s)}:
        raise InputError('No current file lease for this attempt.', 'lease', 404)
    item = db.get(InputFile, (s.id, row))
    if item is None or item.content is None:
        raise InputError('These images are no longer stored.', 'lease', 404)
    return item.content


def check_output(raw, w, s):
    """Validate the returned file against the input manifest; returns the parsed document."""
    if len(raw) > MAX_OUTPUT:
        raise InputError('The output file is too large.', 'output')
    try:
        doc = json.loads(raw, parse_constant=lambda _v: (_ for _ in ()).throw(ValueError('non-finite')))
        items, want = doc['items'], _mine(w, s)
        if doc['version'] != 1 or doc['task'] != s.task or doc['inputs_sha256'] != s.digest or len(items) != len(want):
            raise ValueError('manifest')
        for item, row in zip(items, want, strict=True):
            if item['row'] != row['row'] or item['sha256'] != row['sha256']:
                raise ValueError('row order')
            if item.get('error'):
                if set(item) - {'row', 'sha256', 'error'}:
                    raise ValueError('rejected row with output')
            elif s.task == 'classify':
                scores, labels = [p['probability'] for p in item['predictions']], [p['class_index'] for p in item['predictions']]
                if (len(scores) != 5 or len(set(labels)) != 5 or any(type(c) is not int or not 0 <= c < CLASSES for c in labels)
                        or any(not math.isfinite(v) or not 0 <= v <= 1 for v in scores) or scores != sorted(scores, reverse=True) or sum(scores) > 1.0001
                        or any(not isinstance(p['label'], str) or len(p['label']) > 100 for p in item['predictions'])):
                    raise ValueError('predictions')
            else:
                vector = item['embedding']
                if len(vector) != DIMENSION or any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in vector):
                    raise ValueError('vector')
                if abs(math.sqrt(sum(v * v for v in vector)) - 1) > 1e-3:
                    raise ValueError('vector length')
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise InputError('The output does not match the input manifest.', 'output') from error
    return doc


def accept_output(db, node, workload_id, fence, raw, digest):
    w, s = lease(db, node, workload_id, fence)
    if sha(raw) != digest:
        raise InputError('The output was damaged in transit.', 'checksum')
    check_output(raw, w, s)
    old = db.get(FileOutput, (w.id, fence))
    if old:
        if old.sha256 != digest:
            raise InputError('A different output already exists for this attempt.', 'conflict', 409)
        return old
    row = FileOutput(workload_id=w.id, fence=fence, sha256=digest, content=raw, created_at=time.time())
    db.add(row)
    db.flush()
    return row


def completed(db, w):
    """Reason to refuse a finished job, or None when the stored file is exactly the one the machine signed."""
    s = db.get(InputSet, w.spec['params'].get('input_set', ''))
    out = db.get(FileOutput, (w.id, w.fence))
    result = w.verification.get('result') or {}
    manifest = result.get('manifest') or {}
    if not s or not out:
        return 'The machine finished without returning a valid output file.'
    if w.verification.get('receipts_ok') is not True or result.get('output_sha256') != out.sha256:
        return 'The returned file is not the one the machine signed.'
    doc = json.loads(out.content)
    rejected = [i for i, item in enumerate(doc['items']) if item.get('error')]
    if manifest.get('inputs') != s.digest or manifest.get('row_start') != w.spec['params']['row_start'] or result.get('rows') != len(doc['items']) \
            or (result.get('rejected_rows') or []) != rejected or not re.fullmatch(r'[0-9a-f]{64}', str(manifest.get('weights'))):
        return 'The signed manifest does not cover these inputs.'
    if (result.get('runtime') or {}).get('device') != 'cuda' and not w.spec['params'].get('cpu_reference'):
        return 'The machine used its processor instead of the GPU. That is not allowed for this job.'
    return None


def compare(db, a, b, tolerance=1e-3):
    """Row-by-row comparison of two accepted outputs. Labels must agree; scores may differ by rounding on another card."""
    docs = []
    for w in (a, b):
        out = db.get(FileOutput, (w.id, w.fence))
        if not out:
            return {'status': 'incomplete', 'reason': 'One output file is missing.'}
        docs.append(json.loads(out.content))
    if a.verification['result']['manifest'] != b.verification['result']['manifest']:
        return {'status': 'incomplete', 'reason': 'The two runs used a different model, precision or set of inputs.'}
    wrong, worst = [], 0.0
    for x, y in zip(docs[0]['items'], docs[1]['items'], strict=True):
        if x.get('error') or y.get('error'):
            ok = x.get('error') == y.get('error')
        elif docs[0]['task'] == 'classify':
            p, q = ({r['class_index']: r['probability'] for r in item['predictions']} for item in (x, y))
            gap = max(abs(p[c] - q[c]) if c in p and c in q else max(0.0, (p.get(c) or q.get(c)) - min((q if c in p else p).values())) for c in p | q)
            worst = max(worst, gap)
            ok = gap <= tolerance
        else:
            gap = 1 - sum(i * j for i, j in zip(x['embedding'], y['embedding'], strict=True))
            worst = max(worst, gap)
            ok = gap <= tolerance
        if not ok:
            wrong.append(x['row'])
    same = docs[0] == docs[1]
    return {'status': 'mismatch' if wrong else 'identical' if same else 'equivalent', 'rows_compared': len(docs[0]['items']), 'rows_different': wrong,
            'abs_diff': round(worst, 8), 'abs_tol': tolerance, 'full_output_match': not wrong}


# ---------------------------------------------------------------- results and retention

def result(db, actor, set_id):
    """Rows in upload order with the machine, digest and timings of each. Missing shards stay visible as missing."""
    s = get(db, actor, set_id)
    files = {f.row: f for f in db.scalars(select(InputFile).where(InputFile.set_id == s.id))}
    rows, parts = {}, []
    for w in jobs(db, s):
        out = db.get(FileOutput, (w.id, w.fence)) if w.status == 'succeeded' else None
        signed = w.verification.get('result') or {}
        node = db.get(Node, w.spec['node_id'])
        start = w.spec['params']['row_start']
        parts.append({'job': w.id, 'machine': node.name if node else None, 'status': w.status, 'message': w.message, 'start': start, 'end': start + w.spec['params']['rows'],
                      'output_sha256': out.sha256 if out else None, 'manifest': signed.get('manifest'), 'runtime': signed.get('runtime'), 'timings': signed.get('timings'),
                      'replay': w.verification.get('reexecution', {}).get('status', 'not_sampled'), 'charged_cents': w.charged_cents, 'held_cents': w.hold_cents})
        for item in json.loads(out.content)['items'] if out else []:
            rows[item['row']] = {**item, 'job': w.id, 'machine': parts[-1]['machine']}
    want = len(s.manifest['rows'])
    return {**view(s), 'complete': len(rows) == want, 'covered': len(rows), 'parts': parts,
            'rows': [{'row': i, 'name': files[i].name if i in files else None, 'sha256': s.manifest['rows'][i]['sha256'],
                      'duplicate_of': next((j for j in range(i) if s.manifest['rows'][j]['sha256'] == s.manifest['rows'][i]['sha256']), None),
                      **({k: v for k, v in rows[i].items() if k not in ('row', 'sha256')} if i in rows else {'missing': True})} for i in range(want)]}


def view(s):
    return {'id': s.id, 'state': s.state, 'task': s.task, 'project_id': s.project_id, 'digest': s.digest, 'count': len(s.manifest['rows']),
            'bytes': sum(r['bytes'] for r in s.manifest['rows']), 'model': MODEL, 'preprocessing': PREPROCESSING, 'created_at': s.created_at,
            'expires_at': s.expires_at, 'batch_id': s.batch_id, 'consent': {k: s.consent[k] for k in ('version', 'at', 'machines')} if s.consent else None}


def purge(db, s, state):
    for f in db.scalars(select(InputFile).where(InputFile.set_id == s.id)):
        f.content = None
    s.state = state


def withdraw(db, actor, set_id, forget_output=False):
    """Stop unfinished jobs, release their holds and delete the pixels now."""
    from . import allocation
    s = get(db, actor, set_id, lock=True)
    for w in jobs(db, s):
        if w.status not in allocation.FINAL:
            allocation.cancel(db, actor, w.id)
        if forget_output:
            db.execute(delete(FileOutput).where(FileOutput.workload_id == w.id))
    if s.state == 'ready':
        purge(db, s, 'withdrawn')
    return s


def expire(db, org_id, now):
    gone = list(db.scalars(select(InputSet).where(InputSet.org_id == org_id, InputSet.state == 'ready', InputSet.expires_at <= now)))
    for s in gone:
        purge(db, s, 'expired')
    return len(gone)
