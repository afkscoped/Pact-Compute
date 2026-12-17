"""Bounded classroom probes. Neither mode starts a server or accepts code."""
import os
import time

from . import sdk, probe_duration


def main():
    import torch
    params = sdk.params()
    seconds = probe_duration(params, int(os.environ.get('PACT_MAX_SECONDS', 60)))
    device = sdk.device()
    stream = params['mode'] == 'stream'
    x = torch.ones(16 * 1024 * 1024, device=device)
    y = torch.empty_like(x)
    start = time.monotonic()
    copies = 0
    next_report = start + 1
    while time.monotonic() - start < seconds and not sdk.stop_requested():
        if stream:
            y.copy_(x)
            if device.type == 'cuda':
                torch.cuda.synchronize()
            copies += 1
        else:
            time.sleep(0.1)
        now = time.monotonic()
        if now >= next_report:
            sdk.progress(step=copies, bandwidth_gbs=2 * copies * x.numel() * x.element_size() / (now-start) / 1e9,
                         fraction=min(1, (now-start)/seconds))
            next_report += 1


if __name__ == '__main__':
    main()
