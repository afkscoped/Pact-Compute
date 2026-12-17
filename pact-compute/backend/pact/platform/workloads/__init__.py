"""Workload templates: realistic, checkpointing GPU jobs with a progress SDK.

Each template declares what it needs (VRAM, runtime range), how it reports progress, and which telemetry
fingerprint is expected. The same template runs as a subprocess on a bridge node (`module`) or as a container image
on Kubernetes (`image`), and is modelled in the digital twin (`model`).
"""

TEMPLATES = {
    'gemm-burn': {
        'title': 'GEMM burn-in benchmark', 'kind': 'batch', 'module': 'pact.platform.workloads.gemm_burn',
        'min_vram_mib': 1024, 'minutes': (5, 30), 'metric': 'TFLOPS',
        'params': {'size': 4096, 'dtype': 'float16', 'minutes': 10},
        'description': 'Sustained matrix multiplication: measures achieved TFLOPS and keeps the GPU fully busy. Good for burn-in and power studies.',
        'model': {'util': 0.99, 'power': 0.97, 'mem': 0.35, 'class': 'burn'},
    },
    'resnet50-train': {
        'title': 'ResNet-50 image classification training', 'kind': 'train', 'module': 'pact.platform.workloads.resnet_train',
        'min_vram_mib': 4000, 'minutes': (20, 90), 'metric': 'images/s',
        'params': {'dataset': 'synthetic', 'epochs': 3, 'batch_size': 64, 'image_size': 160, 'steps_per_epoch': 400, 'arch': 'resnet50'},
        'description': 'Trains torchvision ResNet-50 with mixed precision and checkpoints every few minutes. Uses CIFAR-100 or Imagenette when present, otherwise labelled synthetic images.',
        'model': {'util': 0.93, 'power': 0.85, 'mem': 0.75, 'class': 'training'},
    },
    'bert-finetune': {
        'title': 'Transformer encoder fine-tuning', 'kind': 'train', 'module': 'pact.platform.workloads.transformer_train',
        'min_vram_mib': 3000, 'minutes': (20, 60), 'metric': 'samples/s',
        'params': {'layers': 6, 'hidden': 512, 'seq_len': 256, 'batch_size': 32, 'steps': 3000},
        'description': 'A BERT-style encoder (DistilBERT size by default) fine-tuned on a classification task with AdamW and mixed precision.',
        'model': {'util': 0.9, 'power': 0.8, 'mem': 0.6, 'class': 'training'},
    },
    'llm-inference': {
        'title': 'LLM inference service with load generator', 'kind': 'inference', 'module': 'pact.platform.workloads.llm_infer',
        'min_vram_mib': 2500, 'minutes': (10, 240), 'metric': 'tokens/s',
        'params': {'layers': 12, 'hidden': 1024, 'heads': 16, 'vocab': 32000, 'batch_size': 8, 'new_tokens': 128, 'minutes': 20, 'request_rate': 2.0},
        'description': 'Decoder-only transformer (about 0.2B parameters by default) serving batched generation requests with a KV cache; reports tokens/s and latency percentiles.',
        'model': {'util': 0.55, 'power': 0.5, 'mem': 0.55, 'class': 'inference'},
    },
    'lora-finetune': {
        'title': 'LoRA fine-tuning of a decoder model', 'kind': 'train', 'module': 'pact.platform.workloads.transformer_train',
        'min_vram_mib': 6000, 'minutes': (30, 120), 'metric': 'tokens/s',
        'params': {'layers': 16, 'hidden': 1024, 'seq_len': 512, 'batch_size': 8, 'steps': 2000, 'lora_rank': 16, 'causal': True},
        'description': 'Low-rank adapters on a frozen decoder; only adapter weights train, which is how most teams fine-tune LLMs on small GPUs.',
        'model': {'util': 0.88, 'power': 0.8, 'mem': 0.85, 'class': 'training'},
    },
    'distributed-train': {
        'title': 'Distributed data-parallel training', 'kind': 'distributed', 'module': 'pact.platform.workloads.resnet_train',
        'min_vram_mib': 4000, 'minutes': (30, 120), 'metric': 'images/s',
        'params': {'dataset': 'synthetic', 'epochs': 2, 'batch_size': 64, 'image_size': 128, 'steps_per_epoch': 300, 'arch': 'resnet50', 'backend': 'gloo'},
        'description': 'The ResNet training job run with torch.distributed across several GPUs or machines (gloo over Tailscale between team PCs).',
        'model': {'util': 0.8, 'power': 0.75, 'mem': 0.75, 'class': 'training'},
    },
    'embeddings': {
        'title': 'Image embedding batch (MobileNetV3)', 'kind': 'batch', 'module': 'pact.platform.workloads.embeddings',
        'min_vram_mib': 1000, 'minutes': (5, 20), 'metric': 'images/s',
        'params': {'images': 20000, 'batch_size': 128},
        'description': 'The original PACT workload at production size: embeds tens of thousands of images and writes a checksummed artefact.',
        'model': {'util': 0.7, 'power': 0.6, 'mem': 0.3, 'class': 'inference'},
    },
    'image-batch': {
        'title': 'Private image batch (MobileNetV3)', 'kind': 'batch', 'module': 'pact.platform.workloads.image_batch',
        'min_vram_mib': 1000, 'minutes': (1, 10), 'metric': 'images', 'private_files': True, 'params': {'batch_size': 8},
        'description': 'Classifies or embeds images a person uploaded, on machines that person named. Start it from the Private images page.',
        'model': {'util': 0.6, 'power': 0.5, 'mem': 0.2, 'class': 'inference'},
    },
    'workspace': {
        'title': 'Interactive workspace (JupyterLab)', 'kind': 'interactive', 'module': 'pact.platform.workloads.workspace',
        'min_vram_mib': 0, 'minutes': (30, 480), 'metric': 'kernel activity',
        'params': {'idle_minutes': 30},
        'description': 'A JupyterLab session on the allocated GPU. Idle sessions are flagged and can be reclaimed.',
        'model': {'util': 0.15, 'power': 0.25, 'mem': 0.3, 'class': 'inference'},
    },
    'memory-stream': {
        'title': 'Memory bandwidth probe', 'kind': 'batch', 'module': 'pact.platform.workloads.load_probe',
        'min_vram_mib': 512, 'minutes': (1, 1), 'metric': 'GB/s', 'params': {'mode': 'stream', 'duration_s': 12, 'probe_version': 1},
        'description': 'Copy two 64 MiB buffers for 1-60 seconds (default 12) to measure device memory bandwidth.',
        'model': {'util': 0.8, 'power': 0.6, 'mem': 0.1, 'class': 'burn'},
    },
    'idle-hold': {
        'title': 'Idle allocation probe', 'kind': 'batch', 'module': 'pact.platform.workloads.load_probe',
        'min_vram_mib': 512, 'minutes': (1, 1), 'metric': 'copies', 'params': {'mode': 'idle'},
        'description': 'Hold allocated memory without computing for 1-60 seconds (default 12) to demonstrate idle detection.',
        'model': {'util': 0.0, 'power': 0.12, 'mem': 0.1, 'class': 'idle'},
    },
    'trace-job': {
        'title': 'Trace replay job (simulation only)', 'kind': 'train', 'module': None, 'simulated_only': True,
        'min_vram_mib': 0, 'minutes': (1, 10000), 'metric': 'progress', 'params': {},
        'description': 'A job from a public cluster trace (Alibaba, Helios, Philly) replayed in the digital twin.',
        'model': {'util': 0.85, 'power': 0.8, 'mem': 0.7, 'class': 'training'},
    },
}
PRIORITY = {'inference': (90, False), 'interactive': (80, False), 'train': (50, True), 'distributed': (50, True), 'batch': (20, True),
            'verification': (1, True)}


def probe_duration(params, limit=60):
    version, seconds = params.get('probe_version', 1), params.get('duration_s', 12)
    if type(version) is not int or version != 1:
        raise ValueError('Unsupported probe version.')
    if type(seconds) is not int or not 1 <= seconds <= 60:
        raise ValueError('Probe duration must be an integer from 1 to 60 seconds.')
    if limit < 1 or ('duration_s' in params and seconds > limit):
        raise ValueError('Probe duration exceeds the allocation.')
    return min(limit, seconds)


def template(name):
    if name not in TEMPLATES:
        raise KeyError(f'Unknown template {name}. Available: {", ".join(sorted(TEMPLATES))}.')
    return TEMPLATES[name]


def catalogue():
    return [{'id': key, **{k: v for k, v in value.items() if k != 'module'}} for key, value in TEMPLATES.items()]
