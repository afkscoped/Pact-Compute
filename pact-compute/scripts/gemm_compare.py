import time,json,itertools
import torch,pynvml
torch.backends.cuda.matmul.allow_tf32=False
pynvml.nvmlInit()
gpu=pynvml.nvmlDeviceGetHandleByIndex(0)
def temp():return pynvml.nvmlDeviceGetTemperature(gpu,0)
for n,dtype,sync in itertools.product([2048,4096],['float32','float16'],['end','per-result']):
    while temp()>72:time.sleep(2)
    gen=torch.Generator().manual_seed(42)
    a=torch.randint(-2,3,(n,n),generator=gen).to('cuda',getattr(torch,dtype))
    b=torch.randint(-2,3,(n,n),generator=gen).to('cuda',getattr(torch,dtype))
    c=a@b; torch.cuda.synchronize()
    start=time.perf_counter()
    for _ in range(5):
        c=a@b
        if sync=='per-result':float(c[0,0].item())
    torch.cuda.synchronize()
    elapsed=time.perf_counter()-start
    print(json.dumps(dict(n=n,dtype=dtype,synchronization=sync,repeats=5,seconds=elapsed,tflops=2*n**3*5/elapsed/1e12,temp_c=temp())),flush=True)
    del a,b,c
