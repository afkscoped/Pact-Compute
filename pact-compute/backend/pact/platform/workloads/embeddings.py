"""Image embedding batch with MobileNetV3: embeds N images and writes a checksummed .npy artefact."""
import hashlib
import os
import time

from . import sdk


def main():
    import numpy as np
    import torch
    import torchvision
    p = sdk.params()
    dev = sdk.device()
    n, batch = int(p.get('images', 20000)), int(p.get('batch_size', 128))
    if dev.type == 'cpu':
        n, batch = min(n, 512), 32
    seed = sdk.seed(p)
    torch.manual_seed(seed)
    model = torchvision.models.mobilenet_v3_large(num_classes=1000)
    model.classifier = torch.nn.Identity()
    model = model.to(dev).eval()
    gen = torch.Generator().manual_seed(seed)
    out_path = os.path.join(sdk.workdir(), 'embeddings.npy')
    rows, done, window, window_count = [], 0, time.time(), 0
    with torch.no_grad(), torch.autocast(dev.type, dtype=torch.float16, enabled=dev.type == 'cuda'):
        while done < n and not sdk.stop_requested():
            size = min(batch, n - done)
            images = torch.rand(size, 3, 224, 224, generator=gen).to(dev)
            rows.append(model(images).float().cpu().numpy())
            done += size
            window_count += size
            if time.time() - window >= 2:
                sdk.progress(images=done, total=n, images_per_s=round(window_count / (time.time() - window), 1), fraction=round(done / n, 4))
                window, window_count = time.time(), 0
    array = np.concatenate(rows) if rows else np.zeros((0, 960), dtype=np.float32)
    np.save(out_path, array)
    digest = hashlib.sha256(open(out_path, 'rb').read()).hexdigest()
    sdk.emit('artifact', path=out_path, sha256=digest, rows=int(array.shape[0]))
    if done == n and not sdk.stop_requested():
        fixed = array[:64].astype(np.float64)
        norms = np.linalg.norm(fixed, axis=1)
        cosines = (fixed[1:9] @ fixed[0]) / np.maximum(norms[1:9] * norms[0], 1e-30)
        summary = np.concatenate([norms, cosines]).tolist()
        sdk.result(sdk.summary_digest(summary), summary, seed=seed, rows=done)
    print(f'wrote {array.shape} embeddings sha256={digest[:16]}', flush=True)


if __name__ == '__main__':
    main()
