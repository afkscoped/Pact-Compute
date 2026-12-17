"""GPU access for the node agent: inventory and telemetry (NVML, or nvidia-smi as a fallback), the passport
benchmark, and the timed challenge solver.

NVML is used through `nvidia-ml-py` (import name `pynvml`) when installed. Without it the agent parses
`nvidia-smi --query-gpu` output, which works on Windows and Linux with only the NVIDIA driver installed.
"""
from collections import Counter
import hashlib
import os
import platform
import shutil
import subprocess
import time

from .. import catalog, verification

WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
SMI_FIELDS = ['index', 'name', 'uuid', 'memory.total', 'memory.used', 'memory.free', 'utilization.gpu', 'utilization.memory',
              'power.draw', 'power.limit', 'temperature.gpu', 'clocks.sm', 'clocks.mem', 'pstate', 'driver_version',
              'compute_cap', 'clocks_event_reasons.active']
THROTTLE_BITS = {0x1: 'gpu_idle', 0x2: 'applications_clocks', 0x4: 'sw_power_cap', 0x8: 'hw_slowdown', 0x20: 'sw_thermal_slowdown',
                 0x40: 'hw_thermal_slowdown', 0x80: 'hw_power_brake', 0x100: 'display_clocks'}


def _num(value):
    try:
        value = value.strip()
        if value.startswith('0x'):
            return int(value, 16)
        return float(value)
    except (ValueError, AttributeError):
        return None


def fraction_capabilities():
    native_linux = platform.system() == 'Linux' and 'microsoft' not in platform.release().lower()
    return {'fraction_mode': 'memory-limit + time-slicing',
            'mps_available': bool(native_linux and shutil.which('nvidia-cuda-mps-control')),
            'mps_active': False}


class Probe:
    """Reads GPUs. `source` is 'nvml', 'nvidia-smi' or 'none'."""

    def __init__(self):
        self.nvml = None
        self.source = 'none'
        self.energy_base = {}
        self.errors = Counter()
        try:
            import pynvml
            pynvml.nvmlInit()
            self.nvml = pynvml
            self.source = 'nvml'
        except Exception:
            if self._smi(['index'], timeout=5) is not None:
                self.source = 'nvidia-smi'

    def _smi(self, fields, timeout=4):
        try:
            out = subprocess.run(['nvidia-smi', f'--query-gpu={",".join(fields)}', '--format=csv,noheader,nounits'],
                                 capture_output=True, text=True, timeout=timeout, creationflags=WINDOW, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        return [dict(zip(fields, [c.strip() for c in line.split(',')])) for line in out.strip().splitlines() if line.strip()]

    def inventory(self):
        gpus, driver = [], None
        if self.nvml:
            n = self.nvml
            driver = n.nvmlSystemGetDriverVersion()
            driver = driver.decode() if isinstance(driver, bytes) else driver
            for i in range(n.nvmlDeviceGetCount()):
                h = n.nvmlDeviceGetHandleByIndex(i)
                name = n.nvmlDeviceGetName(h)
                name = name.decode() if isinstance(name, bytes) else name
                uuid = n.nvmlDeviceGetUUID(h)
                major, minor = n.nvmlDeviceGetCudaComputeCapability(h)
                gpus.append({'index': i, 'name': name, 'uuid': uuid.decode() if isinstance(uuid, bytes) else uuid,
                             'memory_mib': n.nvmlDeviceGetMemoryInfo(h).total // 1048576, 'compute_capability': f'{major}.{minor}'})
        elif self.source == 'nvidia-smi':
            for row in self._smi(['index', 'name', 'uuid', 'memory.total', 'driver_version', 'compute_cap']) or []:
                driver = row['driver_version']
                gpus.append({'index': int(row['index']), 'name': row['name'], 'uuid': row['uuid'],
                             'memory_mib': int(_num(row['memory.total']) or 0), 'compute_capability': row['compute_cap']})
        for g in gpus:
            g['catalog_id'] = catalog.match(g['name'])
        try:
            import psutil
            ram = psutil.virtual_memory().total / 1024 ** 3
        except ImportError:
            ram = 0
        return {'os': f'{platform.system()} {platform.release()}', 'driver_version': driver, 'cuda_version': cuda_version(),
                'cpu_cores': os.cpu_count() or 0, 'ram_gb': round(ram, 1), 'gpus': gpus, 'probe': self.source,
                **fraction_capabilities()}

    def sample(self):
        """One telemetry sample per GPU with the metric names used across the platform."""
        now = time.time()
        if self.nvml:
            return [self._nvml_sample(i, now) for i in range(self.nvml.nvmlDeviceGetCount())]
        rows = self._smi(SMI_FIELDS) if self.source == 'nvidia-smi' else None
        if rows is None:
            rows = self._smi(SMI_FIELDS[:-1]) if self.source == 'nvidia-smi' else None
        out = []
        for row in rows or []:
            reasons = _num(row.get('clocks_event_reasons.active') or '')
            power = _num(row['power.draw'])
            idx = int(row['index'])
            # nvidia-smi has no energy counter: integrate power between samples so the physics check has one.
            last = self.energy_base.get(idx)
            energy = (last[1] + (power or 0) * (now - last[0]) * 1000) if last else 0.0
            self.energy_base[idx] = (now, energy)
            out.append({'index': idx, 'at': now, 'util': _num(row['utilization.gpu']), 'mem_util': _num(row['utilization.memory']),
                        'mem_used_mib': _num(row['memory.used']), 'mem_free_mib': _num(row['memory.free']), 'power_w': power,
                        'power_limit_w': _num(row['power.limit']), 'temp_c': _num(row['temperature.gpu']),
                        'sm_clock_mhz': _num(row['clocks.sm']), 'mem_clock_mhz': _num(row['clocks.mem']), 'pstate': row['pstate'],
                        'energy_mj': round(energy, 1), 'energy_source': 'integrated',
                        'throttle_available': reasons is not None,
                        'throttle': [name for bit, name in THROTTLE_BITS.items() if reasons and int(reasons) & bit and bit != 0x1]})
        return out

    def _nvml_sample(self, i, now):
        n = self.nvml
        h = n.nvmlDeviceGetHandleByIndex(i)
        sample = {'index': i, 'at': now}
        try:
            util = n.nvmlDeviceGetUtilizationRates(h)
            sample.update(util=util.gpu, mem_util=util.memory)
        except Exception:
            self.errors['nvmlDeviceGetUtilizationRates'] += 1
        try:
            mem = n.nvmlDeviceGetMemoryInfo(h)
            sample.update(mem_used_mib=mem.used / 1048576, mem_free_mib=mem.free / 1048576)
        except Exception:
            self.errors['nvmlDeviceGetMemoryInfo'] += 1
        for key, call in (('power_w', lambda: n.nvmlDeviceGetPowerUsage(h) / 1000), ('power_limit_w', lambda: n.nvmlDeviceGetEnforcedPowerLimit(h) / 1000),
                          ('fan_pct', lambda: n.nvmlDeviceGetFanSpeed(h)),
                          ('pstate', lambda: f'P{n.nvmlDeviceGetPerformanceState(h)}'),
                          ('pcie_tx_kbs', lambda: n.nvmlDeviceGetPcieThroughput(h, n.NVML_PCIE_UTIL_TX_BYTES)),
                          ('pcie_rx_kbs', lambda: n.nvmlDeviceGetPcieThroughput(h, n.NVML_PCIE_UTIL_RX_BYTES)),
                          ('temp_c', lambda: n.nvmlDeviceGetTemperature(h, n.NVML_TEMPERATURE_GPU)),
                          ('sm_clock_mhz', lambda: n.nvmlDeviceGetClockInfo(h, n.NVML_CLOCK_SM)),
                          ('mem_clock_mhz', lambda: n.nvmlDeviceGetClockInfo(h, n.NVML_CLOCK_MEM)),
                          ('energy_mj', lambda: n.nvmlDeviceGetTotalEnergyConsumption(h)),
                          ('ecc_dbe', lambda: n.nvmlDeviceGetTotalEccErrors(h, n.NVML_MEMORY_ERROR_TYPE_UNCORRECTED, n.NVML_VOLATILE_ECC))):
            try:
                sample[key] = call()
                if key == 'energy_mj':
                    sample['energy_source'] = 'nvml'
            except Exception:
                pass
        try:
            reasons = n.nvmlDeviceGetCurrentClocksEventReasons(h)
            sample['throttle'] = [name for bit, name in THROTTLE_BITS.items() if reasons & bit and bit != 0x1]
        except Exception:
            pass
        try:
            processes = {p.pid: p for p in n.nvmlDeviceGetComputeRunningProcesses(h)}
            try:
                processes.update({p.pid: p for p in n.nvmlDeviceGetGraphicsRunningProcesses(h)})
            except Exception:
                pass  # compute-process coverage remains available
            utilization = {}
            try:
                for p in n.nvmlDeviceGetProcessUtilization(h, int((now - 2) * 1e6)):
                    if now - 2 <= p.timeStamp / 1e6 <= now:
                        utilization[p.pid] = p.smUtil
            except Exception:
                pass  # independent capability: memory/PIDs can still be supported
            sample['processes'] = [
                {'pid': p.pid, 'mem_mib': p.usedGpuMemory / 1048576
                 if p.usedGpuMemory is not None and 0 <= p.usedGpuMemory < 2 ** 63 else None,
                 'sm_util': utilization.get(p.pid)} for p in processes.values()]
            sample['processes_supported'] = True
        except Exception:
            sample['processes'], sample['processes_supported'] = [], False
        return sample


def cuda_version():
    try:
        from ..cuda_shim import driver_version
        return driver_version()
    except Exception:
        return None


# ---------------------------------------------------------------- challenge solving

def torch_matrix(torch, seed_hex, n, which, device):
    """Same integer hash as verification.matrix_rows, computed with torch on the GPU (or CPU)."""
    mask = verification.MASK
    s = (verification.seed_int(seed_hex) + which * 0x632BE5AB) & mask
    x = torch.arange(n * n, dtype=torch.int64, device=device)
    x = (x * verification.K1 + s) & mask
    x = x ^ (x >> 15)
    x = (x * verification.K2) & mask
    x = x ^ (x >> 13)
    x = (x * verification.K3) & mask
    x = x ^ (x >> 16)
    return ((x % 5) - 2).reshape(n, n)


def solve_challenge(seed_hex, n, device_index=0):
    """Compute the challenge product on the GPU and return (product as float32 numpy array, merkle levels, timings).
    Falls back to numpy on the CPU when torch with CUDA is not available (that will normally miss the deadline)."""
    started = time.perf_counter()
    try:
        import torch
        if not torch.cuda.is_available():
            raise ImportError
        device = f'cuda:{device_index}'
        torch.backends.cuda.matmul.allow_tf32 = False
        a = torch_matrix(torch, seed_hex, n, 0, device).to(torch.float32)
        b = torch_matrix(torch, seed_hex, n, 1, device).to(torch.float32)
        c = a @ b
        torch.cuda.synchronize(device)
        computed = time.perf_counter()
        host = c.cpu().numpy()
        engine = 'cuda'
    except ImportError:
        host, _ = verification.solve_cpu(seed_hex, n)
        computed = time.perf_counter()
        engine = 'cpu'
    levels = verification.merkle_levels([hashlib.sha256(row.astype('<f4').tobytes()).digest() for row in host])
    done = time.perf_counter()
    return host, levels, {'engine': engine, 'compute_ms': round((computed - started) * 1000, 1), 'total_ms': round((done - started) * 1000, 1)}


def prepare_cuda(indices):
    """Initialize CUDA before polling for timed challenges or accepting workloads.

    This runs a small local challenge, outside any server challenge deadline. It
    does not change the challenge protocol or relax its timing requirements.
    """
    if not indices:
        return False
    for index in indices:
        _, _, timing = solve_challenge('0' * 32, 256, index)
        if timing['engine'] != 'cuda':
            return False
    return True


def benchmark(device_index=0, n=4096, repeats=5):
    """Passport benchmark: sustained FP32 GEMM TFLOPS and device memory bandwidth (GB/s), measured with torch."""
    try:
        import torch
        if not torch.cuda.is_available():
            return {'measured': False, 'detail': 'PyTorch with CUDA is not available on this node.'}
    except ImportError:
        return {'measured': False, 'detail': 'PyTorch is not installed on this node.'}
    device = f'cuda:{device_index}'
    torch.backends.cuda.matmul.allow_tf32 = False
    props = torch.cuda.get_device_properties(device)
    n = min(n, int((props.total_memory * 0.25 / 12) ** 0.5))
    a = torch.randn(n, n, device=device)
    b = torch.randn(n, n, device=device)
    for _ in range(2):
        a @ b
    torch.cuda.synchronize(device)
    start = time.perf_counter()
    for _ in range(repeats):
        a @ b
    torch.cuda.synchronize(device)
    gemm = (time.perf_counter() - start) / repeats
    size = min(512 * 1024 * 1024, props.total_memory // 8)
    x = torch.empty(size // 4, dtype=torch.float32, device=device)
    y = torch.empty_like(x)
    y.copy_(x)
    torch.cuda.synchronize(device)
    start = time.perf_counter()
    for _ in range(repeats):
        y.copy_(x)
    torch.cuda.synchronize(device)
    copy = (time.perf_counter() - start) / repeats
    del a, b, x, y
    torch.cuda.empty_cache()
    return {'measured': True, 'name': props.name, 'fp32_tflops': round(2 * n ** 3 / gemm / 1e12, 2),
            'mem_bandwidth_gbs': round(2 * size / copy / 1e9, 1), 'gemm_n': n, 'sm_count': props.multi_processor_count,
            'vram_mib': props.total_memory // 1048576, 'at': time.time()}
