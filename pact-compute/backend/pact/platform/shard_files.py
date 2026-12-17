"""Only generated, opt-in embedding groups. No caller-provided path or pickle parser."""
import base64
import hashlib
import io

import numpy as np
from sqlalchemy import select

from . import verification
from .models import EmbeddingShard, Receipt


def encode(array):
    stream = io.BytesIO()
    np.save(stream, array, allow_pickle=False)
    return stream.getvalue()


def decode(raw, params, result):
    rows = params.get('images')
    if (type(rows) is not int or not 1 <= rows <= 128 or params.get('group_version') != 1
            or not verification.embedding_evidence(result, params)
            or hashlib.sha256(raw).hexdigest() != result['output_sha256']):
        raise ValueError('Invalid shard commitment')
    # Require the exact header produced by our worker. Never trust a remote shape or dtype.
    size = rows * 960 * 4
    header = encode(np.zeros((rows, 960), dtype='<f4'))[:-size]
    if len(raw) != len(header) + size or not raw.startswith(header):
        raise ValueError('Invalid shard layout')
    data = np.frombuffer(raw, dtype='<f4', offset=len(header)).reshape(rows, 960)
    if not np.isfinite(data).all():
        raise ValueError('Non-finite embedding')
    sample = data[:64].astype(np.float64)
    norms = np.linalg.norm(sample, axis=1)
    cosines = (sample[1:9] @ sample[0]) / np.maximum(norms[1:9] * norms[0], 1e-30)
    if not np.allclose(np.concatenate([norms, cosines]), result['summary'], rtol=1e-6, atol=1e-12):
        raise ValueError('Output contradicts signed summary')
    return data


def collect(db, w, encoded):
    if (not isinstance(encoded, str) or len(encoded) > 660000 or w.provenance != 'real'
            or w.template != 'embeddings' or not w.spec.get('group_digest')
            or w.verification.get('receipts_ok') is not True):
        return False
    result = w.verification.get('result')
    try:
        raw = base64.b64decode(encoded, validate=True)
        decode(raw, w.spec['params'], result)
    except (ValueError, OverflowError):
        return False
    db.flush()
    receipts = db.scalars(select(Receipt).where(Receipt.workload_id == w.id))
    if not any(r.signature and r.payload.get('fence') == w.fence and r.payload.get('result') == result
               for r in receipts):
        return False
    db.add(EmbeddingShard(workload_id=w.id, fence=w.fence, content=raw))
    return True


def assemble(db, w):
    from .groups import summary
    from .models import Workload
    if w.kind == 'verification' or w.spec.get('group_mode') != 'real' or not w.spec.get('group_digest'):
        raise ValueError('Only physical synthetic batch outputs can be downloaded.')
    report = summary(db, w)
    if not report['manifest_sha256'] or not 1 <= report['rows'] <= 128:
        raise ValueError('Batch coverage incomplete.')
    vectors = []
    for part in report['parts']:
        job = db.get(Workload, part['job'])
        replay = job.verification.get('reexecution', {})
        if (replay.get('status') not in ('identical', 'equivalent') or not replay.get('full_output_match')
                or job.disputed_cents or job.spec['params']['seed'] != w.spec['params']['seed']):
            raise ValueError('Independent output verification outstanding or disputed.')
        item = db.get(EmbeddingShard, (job.id, job.fence))
        if not item:
            raise ValueError('Missing stored output for this attempt.')
        vectors.append(decode(item.content, job.spec['params'], job.verification['result']))
    return encode(np.concatenate(vectors))
