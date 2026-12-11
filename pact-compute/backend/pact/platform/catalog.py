"""GPU specifications, MIG profiles and the units used for quota and credits.

Specifications come from the campus catalogue (vendor datasheets, see its notes). MIG profiles follow NVIDIA's MIG
user guide for A100 and H100: a MIG-capable GPU has 7 compute slices and 8 memory slices, and each profile may only
start at fixed positions. This module keeps a simplified version of those placement rules (start positions and spans
for compute and memory), which is enough to reproduce fragmentation: for example two 3g profiles fit, but a 4g and a
4g do not.
"""
import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1] / 'campus' / 'data' / 'gpu_catalog.json'
REFERENCE_GPU = 'rtx-3060-laptop'  # one credit = one hour of this GPU's throughput


@lru_cache(maxsize=1)
def gpus():
    data = json.loads(CATALOGUE.read_text(encoding='utf-8'))
    return {g['id']: g for g in data['gpus']}


def match(name):
    """Map a device name reported by NVML (e.g. 'NVIDIA GeForce RTX 4050 Laptop GPU') to a catalogue id."""
    clean = re.sub(r'\b(nvidia|gpu|graphics)\b', ' ', name.lower())
    clean = re.sub(r'[^a-z0-9]+', ' ', clean).split()
    best, score = None, 0
    for gid, spec in gpus().items():
        words = re.sub(r'[^a-z0-9]+', ' ', spec['name'].lower()).split()
        if not words or not all(w in clean for w in words):
            continue
        hit = len(words) + (2 if ('laptop' in clean) == ('laptop' in words) else -5)
        memory = re.search(r'(\d+)\s*gb', ' '.join(clean))
        if memory and str(spec['vram_gb']) == memory.group(1):
            hit += 1
        if hit > score:
            best, score = gid, hit
    return best


def estimated_perf_factor(catalog_id):
    """Throughput relative to the reference GPU before a passport is measured: geometric mean of the FP32 and the
    dense FP16 tensor ratios (FP32 alone where a GPU has no tensor cores). Labelled 'estimated' wherever shown."""
    spec, ref = gpus().get(catalog_id), gpus()[REFERENCE_GPU]
    if not spec:
        return 1.0
    ratios = [spec['fp32_tflops'] / ref['fp32_tflops']]
    if spec.get('tensor_fp16_tflops') and ref.get('tensor_fp16_tflops'):
        ratios.append(spec['tensor_fp16_tflops'] / ref['tensor_fp16_tflops'])
    return round(math.prod(ratios) ** (1 / len(ratios)), 3)


@dataclass(frozen=True)
class MigProfile:
    name: str  # e.g. 3g.40gb
    compute: int  # compute slices of 7
    memory: int  # memory slices of 8
    starts: tuple  # allowed start positions
    max_count: int

    @property
    def units(self):
        """Share of the GPU this profile takes for quota and credits: the larger of its compute and memory share."""
        return round(max(self.compute / 7, self.memory / 8), 4)


def _profiles(memory_gb_per_slice):
    m = memory_gb_per_slice
    def gb(slices):
        return f'{slices * m}gb'
    return {p.name: p for p in (
        MigProfile(f'1g.{gb(1)}', 1, 1, (0, 1, 2, 3, 4, 5, 6), 7),
        MigProfile(f'1g.{gb(2)}', 1, 2, (0, 2, 4, 6), 4),
        MigProfile(f'2g.{gb(2)}', 2, 2, (0, 2, 4), 3),
        MigProfile(f'3g.{gb(4)}', 3, 4, (0, 4), 2),
        MigProfile(f'4g.{gb(4)}', 4, 4, (0,), 1),
        MigProfile(f'7g.{gb(8)}', 7, 8, (0,), 1),
    )}


MIG = {
    'a100-40-pcie': _profiles(5),
    'a100-80-pcie': _profiles(10),
    'h100-sxm': _profiles(10),
}


def mig_capable(catalog_id):
    return catalog_id in MIG


def place_mig(catalog_id, layout, profile):
    """Return the start position for `profile` on a GPU already holding `layout` ([(name, start), ...]),
    or None if it does not fit. First fit over the allowed start positions."""
    table = MIG[catalog_id]
    want = table[profile]
    if sum(1 for name, _ in layout if name == profile) >= want.max_count:
        return None
    used_c, used_m = set(), set()
    for name, start in layout:
        p = table[name]
        used_c |= set(range(start, start + p.compute))
        used_m |= set(range(start, start + p.memory))
    for start in want.starts:
        c = set(range(start, start + want.compute))
        m = set(range(start, start + want.memory))
        if max(c) <= 6 and max(m) <= 7 and not (c & used_c) and not (m & used_m):
            return start
    return None


def mig_free_units(catalog_id, layout):
    table = MIG[catalog_id]
    used = set()
    for name, start in layout:
        used |= set(range(start, start + table[name].compute))
    return (7 - len(used)) / 7


def profile_units(catalog_id, profile):
    """GPU units of a request profile: 'whole' = 1, 'fraction-0.5' = 0.5, 'mig-3g.40gb' = that profile's share."""
    if profile == 'whole':
        return 1.0
    if profile.startswith('fraction-'):
        value = float(profile.split('-', 1)[1])
        if not 0 < value < 1:
            raise ValueError('A GPU fraction must be between 0 and 1.')
        return value
    if profile.startswith('mig-'):
        name = profile[4:]
        for table in MIG.values():
            if name in table:
                return table[name].units
        raise ValueError(f'Unknown MIG profile {name}.')
    raise ValueError(f'Unknown profile {profile}.')


def validate_profile(profile):
    profile_units(None, profile)
    return profile


def spec_view(catalog_id):
    spec = gpus().get(catalog_id)
    if not spec:
        return None
    return {**spec, 'mig_profiles': sorted(MIG.get(catalog_id, {})), 'perf_factor_estimate': estimated_perf_factor(catalog_id)}
