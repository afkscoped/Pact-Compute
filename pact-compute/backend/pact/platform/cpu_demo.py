"""CPU-only classifier. Only the explicit setup command may contact the model publisher."""
import base64
from functools import lru_cache
import hashlib
import io
from pathlib import Path
import threading
import time

from . import inputs

WEIGHTS = Path.home() / '.cache/torch/hub/checkpoints/mobilenet_v2-7ebf99e0.pth'
DIGEST = '7ebf99e03e254b273379b23edca7ec0da9f48273b23a332b93c1c99d49e86e8f'
SLOT = threading.BoundedSemaphore(1)


class Unavailable(Exception):
    pass


def checked():
    try:
        data = WEIGHTS.read_bytes()
    except OSError as error:
        raise Unavailable('Model missing. Run option 8 on the host while connected.') from error
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise Unavailable('Model checksum mismatch. Inspect the host cache before retrying.')
    return data


@lru_cache(maxsize=1)
def load():
    data = checked()
    try:
        import torch
        from torchvision.models import MobileNet_V2_Weights, mobilenet_v2
        from torchvision.transforms import functional as f
    except (ImportError, RuntimeError, OSError) as error:
        raise Unavailable('CPU runtime unavailable. Run option 8 on the host.') from error
    torch.set_num_threads(min(4, torch.get_num_threads()))
    spec = MobileNet_V2_Weights.IMAGENET1K_V2
    model = mobilenet_v2(weights=None)
    model.load_state_dict(torch.load(io.BytesIO(data), map_location='cpu', weights_only=True))
    return torch, model.eval(), spec.transforms(), spec.meta['categories'], f


def predict(raw):
    from PIL import Image
    start = time.perf_counter()
    clean = inputs.normalise(raw)
    torch, model, transform, labels, f = load()
    with Image.open(io.BytesIO(clean)) as image, torch.inference_mode():
        crop = f.center_crop(f.resize(image, transform.resize_size, interpolation=transform.interpolation),
                             transform.crop_size)
        preview = io.BytesIO()
        crop.save(preview, 'PNG')
        tensor = transform(image)
        # Replace one non-overlapping patch at a time by the training-set mean (zero after normalization).
        batch = tensor.unsqueeze(0).repeat(17, 1, 1, 1)
        for i in range(16):
            y, x = divmod(i, 4)
            batch[i+1, :, 56*y:56*(y+1), 56*x:56*(x+1)] = 0
        before = time.perf_counter()
        scores = model(batch).softmax(1)
        elapsed = time.perf_counter() - before
        top = scores[0].topk(5).indices.tolist()
        return dict(device='cpu', model='MobileNetV2 / ImageNet-1K V2', weights=DIGEST,
                    crop=base64.b64encode(preview.getvalue()).decode('ascii'),
                    predictions=[dict(label=labels[i], probability=float(scores[0, i])) for i in top],
                    drops=(scores[0, top[0]] - scores[1:, top[0]]).tolist(),
                    model_ms=round(1000*elapsed, 2), server_ms=round(1000*(time.perf_counter()-start), 2))


if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['--prepare'] and not WEIGHTS.exists():
        import torch
        WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
        torch.hub.download_url_to_file('https://download.pytorch.org/models/' + WEIGHTS.name,
                                       str(WEIGHTS), hash_prefix=DIGEST)
    load()
    print('MobileNetV2 CPU ready. Verified local weights.')
