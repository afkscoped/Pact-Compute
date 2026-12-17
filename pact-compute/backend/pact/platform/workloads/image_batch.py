"""Classify or embed the images a person uploaded, with pinned MobileNetV3 weights.

The agent has already fetched the rows into <workdir>/inputs and checked their digests. This program never opens a
network connection. It writes output.json, and its signed result commits to the inputs, the weights and that file.
There is no silent processor fallback: without CUDA it stops, unless the job is an explicit processor reference run."""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from . import sdk, thermal


def main():
    import torch
    from PIL import Image

    from pact.gpu_task import MODEL, load_weights
    p, folder, clock = sdk.params(), Path(sdk.workdir()), {}
    began = time.perf_counter()

    def lap(name):
        nonlocal began
        clock[name] = round(time.perf_counter() - began, 4)
        began = time.perf_counter()

    lease = json.loads((folder / 'inputs' / 'manifest.json').read_text())
    dev = sdk.device()
    reference = p.get('cpu_reference') is True and os.getenv('PACT_CPU_REFERENCE') == '1'
    if dev.type != 'cuda' and not reference:
        print('No CUDA GPU is available and this job does not allow a processor reference run.', file=sys.stderr)
        return 3
    if reference:
        dev = torch.device('cpu')
        torch.set_num_threads(2)
    classify, size = p['task'] == 'classify', int(p.get('batch_size', 8))
    if size not in (1, 2, 4, 8):
        raise ValueError('batch_size must be 1, 2, 4 or 8')
    model, weights, digest = load_weights(torch)
    prepare = weights.transforms()
    lap('load_s')
    tensors, items, kept = [], [], []
    for row in lease['rows']:
        item = {'row': row['row'], 'sha256': row['sha256']}
        items.append(item)
        try:
            data = (folder / 'inputs' / f'{row["row"]}.png').read_bytes()
            if hashlib.sha256(data).hexdigest() != row['sha256']:
                raise ValueError('digest')
            with Image.open(folder / 'inputs' / f'{row["row"]}.png', formats=['PNG']) as image:
                tensors.append(prepare(image.convert('RGB')))
            kept.append(item)
        except (OSError, ValueError, SyntaxError):
            item['error'] = 'This image could not be read on the machine.'
    lap('decode_s')
    model = model.to(dev)

    def run(batch):
        pooled = model.avgpool(model.features(batch.to(dev))).flatten(1)
        out = model.classifier(pooled).softmax(1) if classify else torch.nn.functional.normalize(pooled, dim=1)
        return out.cpu()
    values = []
    with torch.inference_mode():
        if tensors:
            run(torch.stack(tensors[:1]))  # warm-up, timed apart from the batch
        lap('warmup_s')
        pacing, i = {}, 0
        while i < len(tensors):
            if sdk.stop_requested():
                print('Stopped before the batch was complete.', file=sys.stderr)
                return 4
            free = round(torch.cuda.mem_get_info()[0] / 1048576) if dev.type == 'cuda' else None

            def show(step):
                pacing.update(step)
                sdk.progress(images=len(values), total=len(items), fraction=round(len(values) / max(1, len(items)), 4),
                             thermal_state=step['state'], temp_c=step['temp_c'], limit_c=step['limit_c'],
                             batch_size=step['batch'], pause_s=step['pause_s'], pacing=step['why'])
            step = thermal.next_batch(size, free, show) if dev.type == 'cuda' else {'batch': size}
            values.extend(run(torch.stack(tensors[i:i + step['batch']])))
            i += step['batch']
            sdk.progress(images=len(values), total=len(items), fraction=round(len(values) / max(1, len(items)), 4),
                         **({'thermal_state': pacing['state'], 'temp_c': pacing['temp_c'], 'limit_c': pacing['limit_c'],
                             'batch_size': pacing['batch'], 'pause_s': pacing['pause_s'], 'pacing': pacing['why']} if pacing else {}))
    lap('model_s')
    summary = []
    for item, row in zip(kept, values, strict=True):
        if not torch.isfinite(row).all():
            item['error'] = 'The model returned a value that is not a number.'
            continue
        if classify:
            scores, labels = row.topk(5)
            item['predictions'] = [{'class_index': c, 'label': weights.meta['categories'][c], 'probability': round(s, 6)}
                                   for s, c in zip(scores.tolist(), labels.tolist(), strict=True)]
            summary.append(item['predictions'][0]['probability'])
        else:
            item['embedding'] = [round(v, 7) for v in row.tolist()]
            summary.append(round(float(row.norm()), 6))
    raw = json.dumps({'version': 1, 'task': p['task'], 'inputs_sha256': p['inputs_sha256'], 'items': items}, separators=(',', ':'), allow_nan=False).encode()
    (folder / 'output.json').write_bytes(raw)
    lap('publish_s')
    rejected = [i for i, item in enumerate(items) if item.get('error')]
    cuda = dev.type == 'cuda'
    sdk.result(sdk.summary_digest(summary or [0.0]), summary or [0.0], rows=len(items), rejected_rows=rejected,
               output_sha256=hashlib.sha256(raw).hexdigest(), timings=clock,
               manifest={'version': 1, 'template': 'image-batch', 'task': p['task'], 'inputs': p['inputs_sha256'], 'row_start': p['row_start'],
                         'model': MODEL, 'weights': digest, 'preprocessing': lease['preprocessing'], 'precision': 'fp32', 'batch': size},
               runtime={'device': 'cuda' if cuda else 'cpu', 'name': torch.cuda.get_device_name(0) if cuda else 'processor reference run',
                        'torch': torch.__version__, 'peak_mib': round(torch.cuda.max_memory_allocated() / 1048576, 1) if cuda else None})
    print(f'{len(items) - len(rejected)} of {len(items)} images done on {dev.type}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
