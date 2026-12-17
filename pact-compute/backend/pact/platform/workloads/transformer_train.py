"""Transformer training: an encoder fine-tuned for classification (BERT-style) or a decoder with LoRA adapters.

Pure PyTorch, no external model download. The task is learnable (sequence classification by token parity
pattern, or next-token prediction on a synthetic grammar), so the loss falls as on a real fine-tune.
"""
import math
import os
import time

from . import sdk


def build(torch, p, vocab, device):
    nn = torch.nn
    hidden, layers, heads = int(p.get('hidden', 512)), int(p.get('layers', 6)), max(1, int(p.get('hidden', 512)) // 64)
    seq = int(p.get('seq_len', 256))
    causal = bool(p.get('causal'))

    class LoRALinear(nn.Module):
        def __init__(self, base, rank):
            super().__init__()
            self.base = base
            self.base.weight.requires_grad_(False)
            self.a = nn.Parameter(torch.randn(rank, base.in_features) * 0.01)
            self.b = nn.Parameter(torch.zeros(base.out_features, rank))

        def forward(self, x):
            return self.base(x) + (x @ self.a.t()) @ self.b.t()

    class Model(nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = nn.Embedding(vocab, hidden)
            self.pos = nn.Parameter(torch.zeros(1, seq, hidden))
            layer = nn.TransformerEncoderLayer(hidden, heads, hidden * 4, dropout=0.1, batch_first=True, norm_first=True)
            self.blocks = nn.TransformerEncoder(layer, layers)
            self.head = nn.Linear(hidden, vocab if causal else 2)

        def forward(self, x):
            h = self.embed(x) + self.pos[:, :x.shape[1]]
            mask = nn.Transformer.generate_square_subsequent_mask(x.shape[1], device=x.device) if causal else None
            h = self.blocks(h, mask=mask, is_causal=causal)
            return self.head(h if causal else h.mean(1))

    model = Model().to(device)
    rank = int(p.get('lora_rank', 0))
    if rank:
        for param in model.parameters():
            param.requires_grad_(False)
        for block in model.blocks.layers:
            block.linear1 = LoRALinear(block.linear1, rank).to(device)
            block.linear2 = LoRALinear(block.linear2, rank).to(device)
        model.head.weight.requires_grad_(True)
    return model, causal, seq


def batch(torch, p, vocab, seq, causal, gen, device):
    n = int(p.get('batch_size', 32))
    x = torch.randint(4, vocab, (n, seq), generator=gen)
    if causal:  # synthetic grammar: each token is (previous * 7 + 3) mod vocab with noise
        for i in range(1, seq):
            keep = torch.rand(n, generator=gen) < 0.8
            x[:, i] = torch.where(keep, (x[:, i - 1] * 7 + 3) % vocab, x[:, i])
        return x.to(device), None
    y = ((x[:, :8] % 2).sum(1) > 4).long()
    return x.to(device), y.to(device)


def main():
    import torch
    p = sdk.params()
    dev = sdk.device()
    torch.manual_seed(sdk.seed(p))
    if dev.type == 'cpu':
        p = {**p, 'hidden': min(int(p.get('hidden', 512)), 128), 'layers': min(int(p.get('layers', 6)), 2), 'seq_len': 64, 'batch_size': 8}
    vocab = int(p.get('vocab', 8192))
    model, causal, seq = build(torch, p, vocab, dev)
    trainable = [q for q in model.parameters() if q.requires_grad]
    opt = torch.optim.AdamW(trainable, lr=float(p.get('lr', 3e-4)), weight_decay=0.01)
    total = int(p.get('steps', 3000))
    scaler = torch.amp.GradScaler('cuda', enabled=dev.type == 'cuda')
    ckpt = os.path.join(sdk.workdir(), 'transformer.pt')
    step = 0
    gen = torch.Generator().manual_seed(99)
    if sdk.resume_from():
        state = torch.load(sdk.resume_from(), map_location=dev)
        model.load_state_dict(state['model'])
        opt.load_state_dict(state['opt'])
        if state.get('scaler'):
            scaler.load_state_dict(state['scaler'])
        step = state['step']
        sdk.restore_random(torch, state, gen)
    params_total = sum(q.numel() for q in model.parameters())
    print(f'model {params_total / 1e6:.1f}M parameters, {sum(q.numel() for q in trainable) / 1e6:.2f}M trainable, on {dev}', flush=True)
    deadline = sdk.deadline()
    window, tokens = time.time(), 0
    while step < total and not sdk.stop_requested() and (not deadline or time.time() < deadline):
        lr = float(p.get('lr', 3e-4)) * min(1.0, (step + 1) / 100) * 0.5 * (1 + math.cos(math.pi * step / total))
        for group in opt.param_groups:
            group['lr'] = lr
        x, y = batch(torch, p, vocab, seq, causal, gen, dev)
        with torch.autocast(dev.type, dtype=torch.float16, enabled=dev.type == 'cuda'):
            out = model(x[:, :-1] if causal else x)
            loss = torch.nn.functional.cross_entropy(out.reshape(-1, out.shape[-1]), x[:, 1:].reshape(-1)) if causal else \
                torch.nn.functional.cross_entropy(out, y)
        opt.zero_grad(set_to_none=True)
        scaler.scale(loss).backward()
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(trainable, 1.0)
        scaler.step(opt)
        scaler.update()
        step += 1
        tokens += x.numel()
        if step % 10 == 0:
            now = time.time()
            sdk.progress(step=step, total=total, samples_per_s=round(tokens / seq / max(1e-6, now - window), 2),
                         loss=round(float(loss.item()), 4), tokens_per_s=round(tokens / max(1e-6, now - window)),
                         lr=round(lr, 6), fraction=round(step / total, 4))
            window, tokens = now, 0
        if sdk.should_checkpoint() or step == total:
            sdk.save(torch, ckpt, {'model': model.state_dict(), 'opt': opt.state_dict(), 'scaler': scaler.state_dict(), 'step': step}, gen)
            sdk.checkpoint(ckpt, step=step)
    print(f'finished at step {step}/{total}', flush=True)


if __name__ == '__main__':
    main()
