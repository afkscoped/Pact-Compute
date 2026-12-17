"""ResNet training with mixed precision, checkpoint/resume and optional torch.distributed data parallelism.

Data: CIFAR-100 or Imagenette in torchvision ImageFolder/CIFAR layout under PACT_DATA_DIR when present (never
downloaded automatically); otherwise labelled synthetic images whose class determines a colour pattern, so the
loss genuinely falls and progress is meaningful.
"""
import os
import sys
import time

from . import sdk


def use_amp(platform, device_name):
    # Conservative FP32 fallback for the Windows GTX 1650 non-finite loss regression.
    return not (platform == 'win32' and device_name == 'NVIDIA GeForce GTX 1650')


def synthetic_batch(torch, batch, size, classes, generator, device):
    labels = torch.randint(0, classes, (batch,), generator=generator)
    base = torch.rand(batch, 3, size, size, generator=generator) * 0.5
    pattern = (labels.float() / classes).view(-1, 1, 1, 1)
    base[:, 0] += pattern[:, 0]
    base[:, 1] += (1 - pattern[:, 0]) * 0.5
    return base.to(device, non_blocking=True), labels.to(device, non_blocking=True)


def real_loader(torch, p, size):
    root = os.getenv('PACT_DATA_DIR')
    if not root or p.get('dataset', 'synthetic') == 'synthetic':
        return None, 100
    import torchvision
    from torchvision import transforms
    tf = transforms.Compose([transforms.RandomResizedCrop(size), transforms.RandomHorizontalFlip(), transforms.ToTensor()])
    if p['dataset'] == 'cifar100' and os.path.isdir(os.path.join(root, 'cifar-100-python')):
        data = torchvision.datasets.CIFAR100(root, train=True, download=False, transform=tf)
        classes = 100
    elif os.path.isdir(os.path.join(root, p['dataset'], 'train')):
        data = torchvision.datasets.ImageFolder(os.path.join(root, p['dataset'], 'train'), transform=tf)
        classes = len(data.classes)
    else:
        print(f'dataset {p["dataset"]} not found under {root}; using synthetic images', flush=True)
        return None, 100
    return torch.utils.data.DataLoader(data, batch_size=int(p.get('batch_size', 64)), shuffle=True, num_workers=2, drop_last=True), classes


def main():
    import torch
    import torchvision
    p = sdk.params()
    dev = sdk.device()
    distributed = int(os.getenv('WORLD_SIZE', '1')) > 1
    if distributed:
        torch.distributed.init_process_group(p.get('backend', 'gloo'))
    rank = torch.distributed.get_rank() if distributed else 0
    size = int(p.get('image_size', 160))
    batch = int(p.get('batch_size', 64))
    if dev.type == 'cpu':
        size, batch = min(size, 64), min(batch, 8)
    loader, classes = real_loader(torch, p, size)
    model = getattr(torchvision.models, p.get('arch', 'resnet50'))(num_classes=classes).to(dev)
    amp = dev.type == 'cuda' and use_amp(sys.platform, torch.cuda.get_device_name(dev))
    if amp:
        model = model.to(memory_format=torch.channels_last)
    if distributed:
        model = torch.nn.parallel.DistributedDataParallel(model)
    opt = torch.optim.SGD(model.parameters(), lr=float(p.get('lr', 0.05)), momentum=0.9, weight_decay=5e-5)
    epochs, steps_per_epoch = int(p.get('epochs', 3)), int(p.get('steps_per_epoch', 400))
    total = epochs * steps_per_epoch
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=float(p.get('lr', 0.05)), total_steps=total)
    scaler = torch.amp.GradScaler('cuda', enabled=amp)
    step = 0
    ckpt = os.path.join(sdk.workdir(), 'resnet.pt')
    gen = torch.Generator().manual_seed(1234 + rank)
    resume = sdk.resume_from()
    if resume:
        state = torch.load(resume, map_location=dev)
        (model.module if distributed else model).load_state_dict(state['model'])
        opt.load_state_dict(state['opt'])
        sched.load_state_dict(state['sched'])
        if state.get('scaler'):
            scaler.load_state_dict(state['scaler'])
        step = state['step']
        if not distributed:  # the file holds the random state of rank 0 only
            sdk.restore_random(torch, state, gen)
        print(f'resumed from step {step}', flush=True)
    it = iter(loader) if loader else None
    deadline = sdk.deadline()
    seen, window = 0, time.time()
    model.train()
    while step < total and not sdk.stop_requested() and (not deadline or time.time() < deadline):
        if it is not None:
            try:
                x, y = next(it)
            except StopIteration:
                it = iter(loader)
                x, y = next(it)
            x, y = x.to(dev, non_blocking=True), y.to(dev, non_blocking=True)
        else:
            x, y = synthetic_batch(torch, batch, size, classes, gen, dev)
        if amp:
            x = x.to(memory_format=torch.channels_last)
        with torch.autocast(dev.type, dtype=torch.float16 if dev.type == 'cuda' else torch.bfloat16, enabled=amp):
            loss = torch.nn.functional.cross_entropy(model(x), y)
        opt.zero_grad(set_to_none=True)
        scaler.scale(loss).backward()
        scaler.step(opt)
        scaler.update()
        sched.step()
        step += 1
        seen += x.shape[0]
        if step % 10 == 0 or step == total:
            now = time.time()
            rate = seen / max(1e-6, now - window)
            seen, window = 0, now
            if rank == 0:
                sdk.progress(step=step, total=total, epoch=step // steps_per_epoch, loss=round(float(loss.item()), 4),
                             images_per_s=round(rate, 1), lr=round(sched.get_last_lr()[0], 5), fraction=round(step / total, 4))
        if rank == 0 and (sdk.should_checkpoint() or step == total):
            sdk.save(torch, ckpt, {'model': (model.module if distributed else model).state_dict(), 'opt': opt.state_dict(), 'sched': sched.state_dict(),
                                   'scaler': scaler.state_dict(), 'step': step}, gen)
            sdk.checkpoint(ckpt, step=step)
    if distributed:
        torch.distributed.destroy_process_group()
    print(f'finished at step {step}/{total}', flush=True)


if __name__ == '__main__':
    main()
