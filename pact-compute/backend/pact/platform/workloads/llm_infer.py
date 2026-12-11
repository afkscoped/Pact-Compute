"""LLM inference service: a decoder-only transformer serving batched generation with a KV cache under a Poisson
request load. Reports tokens/s and latency percentiles (p50/p95) like a real serving benchmark."""
import random
import statistics
import time

from . import sdk


def main():
    import torch
    nn = torch.nn
    p = sdk.params()
    dev = sdk.device()
    hidden, layers, heads, vocab = int(p.get('hidden', 1024)), int(p.get('layers', 12)), int(p.get('heads', 16)), int(p.get('vocab', 32000))
    if dev.type == 'cpu':
        hidden, layers, heads, vocab = 256, 2, 4, 4096
    head_dim = hidden // heads
    dtype = torch.float16 if dev.type == 'cuda' else torch.float32

    class Block(nn.Module):
        def __init__(self):
            super().__init__()
            self.norm1, self.norm2 = nn.LayerNorm(hidden), nn.LayerNorm(hidden)
            self.qkv, self.proj = nn.Linear(hidden, 3 * hidden, bias=False), nn.Linear(hidden, hidden, bias=False)
            self.mlp = nn.Sequential(nn.Linear(hidden, 4 * hidden, bias=False), nn.GELU(), nn.Linear(4 * hidden, hidden, bias=False))

        def forward(self, x, cache):
            b, t, _ = x.shape
            q, k, v = self.qkv(self.norm1(x)).view(b, t, 3, heads, head_dim).unbind(2)
            q, k, v = (z.transpose(1, 2) for z in (q, k, v))
            if cache is not None:
                k, v = torch.cat([cache[0], k], 2), torch.cat([cache[1], v], 2)
            attn = torch.nn.functional.scaled_dot_product_attention(q, k, v, is_causal=cache is None)
            x = x + self.proj(attn.transpose(1, 2).reshape(b, t, hidden))
            return x + self.mlp(self.norm2(x)), (k, v)

    class Decoder(nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = nn.Embedding(vocab, hidden)
            self.blocks = nn.ModuleList(Block() for _ in range(layers))
            self.norm, self.head = nn.LayerNorm(hidden), nn.Linear(hidden, vocab, bias=False)

        @torch.no_grad()
        def generate(self, prompt, new_tokens):
            caches = [None] * layers
            x = self.embed(prompt)
            out = []
            for _ in range(new_tokens):
                for i, block in enumerate(self.blocks):
                    x, caches[i] = block(x, caches[i])
                token = self.head(self.norm(x[:, -1:])).argmax(-1)
                out.append(token)
                x = self.embed(token)
            return torch.cat(out, 1)

    model = Decoder().to(dev, dtype).eval()
    params = sum(q.numel() for q in model.parameters())
    print(f'decoder {params / 1e6:.0f}M parameters on {dev}', flush=True)
    batch, new_tokens, rate = int(p.get('batch_size', 8)), int(p.get('new_tokens', 128)), float(p.get('request_rate', 2.0))
    end = time.time() + float(p.get('minutes', 20)) * 60
    deadline = sdk.deadline()
    if deadline:
        end = min(end, deadline)
    rng = random.Random(5)
    latencies, served, generated, window = [], 0, 0, time.time()
    queue = []
    next_arrival = time.time()
    while time.time() < end and not sdk.stop_requested():
        now = time.time()
        while next_arrival <= now:
            queue.append(next_arrival)
            next_arrival += rng.expovariate(rate)
        if not queue:
            time.sleep(min(0.05, max(0.0, next_arrival - now)))
            continue
        take, queue = queue[:batch], queue[batch:]
        prompt = torch.randint(0, vocab, (len(take), int(p.get('prompt_len', 64))), device=dev)
        model.generate(prompt, new_tokens)
        if dev.type == 'cuda':
            torch.cuda.synchronize()
        done = time.time()
        latencies += [done - t for t in take]
        served += len(take)
        generated += len(take) * new_tokens
        if done - window >= 5:
            lat = sorted(latencies[-500:])
            sdk.progress(requests=served, tokens_per_s=round(generated / (done - window), 1), p50_ms=round(statistics.median(lat) * 1000),
                         p95_ms=round(lat[int(0.95 * (len(lat) - 1))] * 1000), queue=len(queue))
            generated, window = 0, done
    print(f'served {served} requests', flush=True)


if __name__ == '__main__':
    main()
