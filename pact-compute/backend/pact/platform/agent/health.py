"""Read-only NVML health windows (G2); missing capabilities never imply healthy hardware.

Each GPU keeps its last 60 one-second observations. `checks` turns a window into four Nagios-style passive results
(`gpu<i>_thermal`, `gpu<i>_ecc`, `gpu<i>_pcie`, `gpu<i>_xid`; exit codes 0 OK, 1 WARNING, 2 CRITICAL, 3 UNKNOWN)
that the server's `monitoring.passive` turns into SOFT/HARD states. Unsupported counters are UNKNOWN, never CRITICAL.
"""
import platform
import threading
from collections import deque

LABELS = ('OK', 'WARNING', 'CRITICAL', 'UNKNOWN')
# nvmlClocksEventReason bits: HW slowdown, SW thermal, HW thermal, HW power brake.
THERMAL_BITS = 0x8 | 0x20 | 0x40 | 0x80
APP_XIDS = (13, 31, 43)  # application faults (bad kernel, MMU fault, stopped channel): the job, not the board
BUSY_UTIL = 50  # PCIe width is judged only under load; GPUs narrow the link at idle to save power
WINDOW = 60


def checks(index, rows):
    out = []

    def emit(service, code, detail):
        out.append({'service': f'gpu{index}_{service}', 'exit_code': code, 'output': f'{service.upper()} {LABELS[code]} - {detail}'})

    thermal = [r['thermal'] for r in rows if r.get('thermal') is not None]
    ratio = sum(thermal) / len(thermal) if thermal else None
    code = 3 if ratio is None else 2 if ratio > .5 else 1 if ratio else 0
    emit('thermal', code, 'thermal counters unsupported' if ratio is None else f'slowdown in {sum(thermal)}/{len(thermal)} samples')

    ecc = [r for r in rows if r.get('ecc_corrected') is not None and r.get('ecc_uncorrected') is not None]
    if not ecc:
        code = 3
    elif any(r['ecc_uncorrected'] > 0 for r in ecc):
        code = 2
    else:
        code = 1 if ecc[-1]['ecc_corrected'] > ecc[0]['ecc_corrected'] else 0  # corrected errors rising
    emit('ecc', code, 'ECC not supported on this GPU' if not ecc else
         f'volatile corrected={ecc[-1]["ecc_corrected"]}, uncorrected={ecc[-1]["ecc_uncorrected"]}')

    utils = [r for r in rows if r.get('util') is not None]
    busy = [r for r in utils if r['util'] > BUSY_UTIL]
    links = [r for r in busy if r.get('pcie_width') is not None and r.get('pcie_max_width') is not None]
    if not utils:
        code = 3
    elif not busy:
        code = 0
    elif not links:
        code = 3
    else:
        code = 1 if any(r['pcie_width'] < r['pcie_max_width'] for r in links) else 0
    emit('pcie', code, 'idle, not judged' if utils and not busy else 'PCIe counters unsupported' if not links else
         f'under load width={links[-1]["pcie_width"]}/{links[-1]["pcie_max_width"]}')

    supported = [r for r in rows if r.get('xid') is not None]
    errors = sorted({x for r in supported for x in r['xid']})
    code = 3 if not supported else 2 if any(x not in APP_XIDS for x in errors) else 1 if errors else 0
    emit('xid', code, 'XID events unsupported on this OS/driver' if not supported else f'XID events in window: {errors or "none"}')
    return out


class HealthProbe:
    def __init__(self, nvml):
        self.n = nvml
        self.windows = {}
        self.events = {}
        self.lock = threading.Lock()

    def _read(self, fn):
        try:
            return fn()
        except Exception:
            return None

    def observe(self, samples):
        n = self.n
        for sample in samples:
            i = sample['index']
            h = self._read(lambda: n.nvmlDeviceGetHandleByIndex(i))
            reasons = self._read(lambda: n.nvmlDeviceGetCurrentClocksEventReasons(h))
            if reasons is None:
                reasons = self._read(lambda: n.nvmlDeviceGetCurrentClocksThrottleReasons(h))  # older driver name
            row = {'util': sample.get('util'),
                   'thermal': bool(reasons & THERMAL_BITS) if reasons is not None else None,
                   'ecc_corrected': self._read(lambda: n.nvmlDeviceGetTotalEccErrors(h, n.NVML_MEMORY_ERROR_TYPE_CORRECTED, n.NVML_VOLATILE_ECC)),
                   'ecc_uncorrected': self._read(lambda: n.nvmlDeviceGetTotalEccErrors(h, n.NVML_MEMORY_ERROR_TYPE_UNCORRECTED, n.NVML_VOLATILE_ECC)),
                   'pcie_width': self._read(lambda: n.nvmlDeviceGetCurrPcieLinkWidth(h)),
                   'pcie_max_width': self._read(lambda: n.nvmlDeviceGetMaxPcieLinkWidth(h)),
                   'xid': None}
            if n and platform.system() == 'Linux':  # NVML XID events are not delivered on Windows
                if i not in self.events:
                    event = self._read(lambda: n.nvmlEventSetCreate())
                    try:
                        n.nvmlDeviceRegisterEvents(h, n.nvmlEventTypeXidCriticalError, event)
                        self.events[i] = event
                    except Exception:
                        if event is not None:
                            self._read(lambda: n.nvmlEventSetFree(event))
                        self.events[i] = None
                if self.events[i] is not None:
                    try:
                        event = n.nvmlEventSetWait(self.events[i], 1)
                        row['xid'] = [int(event.eventData)]
                    except Exception as error:
                        if isinstance(error, getattr(n, 'NVMLError_Timeout', type(None))):
                            row['xid'] = []  # supported, and nothing happened
            if row['xid'] is not None:
                sample['xid'] = next(iter(row['xid']), 0)
            with self.lock:
                self.windows.setdefault(i, deque(maxlen=WINDOW)).append(row)

    def results(self):
        with self.lock:
            return [check for i, rows in self.windows.items() for check in checks(i, list(rows))]

    def close(self):
        for event in self.events.values():
            if event is not None:
                self._read(lambda: self.n.nvmlEventSetFree(event))
