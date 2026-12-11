"""GEMM burn-in: sustained matrix multiplication, reporting achieved TFLOPS (python -m pact.platform.workloads.gemm_burn)."""
import time

from . import sdk


def main():
    import torch
    p = sdk.params()
    dev = sdk.device()
    size = int(p.get('size', 4096))
    dtype = {'float16': torch.float16, 'bfloat16': torch.bfloat16, 'float32': torch.float32}[p.get('dtype', 'float16')]
    if dev.type == 'cpu':
        size, dtype = min(size, 1024), torch.float32
    a = torch.randn(size, size, device=dev, dtype=dtype)
    b = torch.randn(size, size, device=dev, dtype=dtype)
    end = time.time() + float(p.get('minutes', 10)) * 60
    total_end = sdk.deadline()
    if total_end:
        end = min(end, total_end)
    start, iterations, window_start, window_iters = time.time(), 0, time.time(), 0
    print(f'GEMM {size}x{size} {dtype} on {dev}', flush=True)
    while time.time() < end and not sdk.stop_requested():
        for _ in range(20):
            c = a @ b
        if dev.type == 'cuda':
            torch.cuda.synchronize()
        iterations += 20
        window_iters += 20
        now = time.time()
        if now - window_start >= 2:
            tflops = 2 * size ** 3 * window_iters / (now - window_start) / 1e12
            sdk.progress(step=iterations, tflops=round(tflops, 2), fraction=round(min(1.0, (now - start) / max(1, end - start)), 4),
                         checksum=float(c[0, 0].float().item()))
            window_start, window_iters = now, 0
    print(f'done: {iterations} multiplications in {time.time() - start:.0f} s', flush=True)


if __name__ == '__main__':
    main()
