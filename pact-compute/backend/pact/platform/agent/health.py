"""Read-only NVML health windows; missing capabilities never imply healthy hardware."""
import platform
from collections import deque
import threading


def checks(index, rows):
    out=[]
    def emit(service, code, detail):
        label=('OK','WARNING','CRITICAL','UNKNOWN')[code]
        out.append({'service':f'gpu{index}_{service}','exit_code':code,
                    'output':f'{service.upper()} {label} - {detail}'})
    thermal=[r['thermal'] for r in rows if r.get('thermal') is not None]
    ratio=sum(thermal)/len(thermal) if thermal else None
    emit('thermal',3 if ratio is None else 2 if ratio>.5 else 1 if ratio else 0,
         'thermal counters unsupported' if ratio is None else f'slowdown in {sum(thermal)}/{len(thermal)} samples')
    ecc=[r for r in rows if r.get('ecc_corrected') is not None and r.get('ecc_uncorrected') is not None]
    code=3 if not ecc else 2 if any(r['ecc_uncorrected']>0 for r in ecc) else 1 if ecc[-1]['ecc_corrected']>ecc[0]['ecc_corrected'] else 0
    emit('ecc',code,'ECC not supported on this GPU' if not ecc else
         f'volatile corrected={ecc[-1]["ecc_corrected"]}, uncorrected={ecc[-1]["ecc_uncorrected"]}')
    utils=[r for r in rows if r.get('util') is not None]
    busy=[r for r in utils if r['util']>50]
    links=[r for r in busy if r.get('pcie_width') is not None and r.get('pcie_max_width') is not None]
    code=3 if not utils else 0 if not busy else 3 if not links else 1 if any(r['pcie_width']<r['pcie_max_width'] for r in links) else 0
    emit('pcie',code,'idle, not judged' if utils and not busy else 'PCIe counters unsupported' if not links else
         f'under load width={links[-1]["pcie_width"]}/{links[-1]["pcie_max_width"]}')
    supported=[r for r in rows if r.get('xid') is not None]
    errors=sorted({x for r in supported for x in r['xid']})
    code=3 if not supported else 2 if any(x not in (13,31,43) for x in errors) else 1 if errors else 0
    emit('xid',code,'XID events unsupported on this OS/driver' if not supported else f'XID events in window: {errors or "none"}')
    return out


class HealthProbe:
    def __init__(self, nvml):
        self.n=nvml
        self.windows={}
        self.events={}
        self.lock=threading.Lock()

    def _read(self, fn):
        try:
            return fn()
        except Exception:
            return None

    def observe(self, samples):
        n=self.n
        for sample in samples:
            i=sample['index']
            h=self._read(lambda:n.nvmlDeviceGetHandleByIndex(i))
            reasons=self._read(lambda:n.nvmlDeviceGetCurrentClocksEventReasons(h))
            if reasons is None:
                reasons=self._read(lambda:n.nvmlDeviceGetCurrentClocksThrottleReasons(h))
            row={'util':sample.get('util'),'thermal':bool(reasons & (0x8|0x20|0x40|0x80)) if reasons is not None else None,
                 'ecc_corrected':self._read(lambda:n.nvmlDeviceGetTotalEccErrors(h,n.NVML_MEMORY_ERROR_TYPE_CORRECTED,n.NVML_VOLATILE_ECC)),
                 'ecc_uncorrected':self._read(lambda:n.nvmlDeviceGetTotalEccErrors(h,n.NVML_MEMORY_ERROR_TYPE_UNCORRECTED,n.NVML_VOLATILE_ECC)),
                 'pcie_width':self._read(lambda:n.nvmlDeviceGetCurrPcieLinkWidth(h)),
                 'pcie_max_width':self._read(lambda:n.nvmlDeviceGetMaxPcieLinkWidth(h)), 'xid':None}
            if n and platform.system()=='Linux':
                if i not in self.events:
                    event=self._read(lambda:n.nvmlEventSetCreate())
                    try:
                        n.nvmlDeviceRegisterEvents(h,n.nvmlEventTypeXidCriticalError,event)
                        self.events[i]=event
                    except Exception:
                        if event is not None:
                            self._read(lambda:n.nvmlEventSetFree(event))
                        self.events[i]=None
                if self.events[i] is not None:
                    try:
                        event=n.nvmlEventSetWait(self.events[i],1)
                        row['xid']=[int(event.eventData)]
                    except Exception as error:
                        if isinstance(error,getattr(n,'NVMLError_Timeout',type(None))):
                            row['xid']=[]
            with self.lock:
                self.windows.setdefault(i,deque(maxlen=60)).append(row)

    def results(self):
        with self.lock:
            return [check for i,rows in self.windows.items() for check in checks(i,list(rows))]

    def close(self):
        for event in self.events.values():
            if event is not None:
                self._read(lambda:self.n.nvmlEventSetFree(event))
