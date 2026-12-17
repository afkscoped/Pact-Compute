import contextlib,json,torch,torchvision,pynvml,time
from pact.platform.workloads.resnet_train import synthetic_batch
pynvml.nvmlInit()
gpu=pynvml.nvmlDeviceGetHandleByIndex(0)
def temp():return pynvml.nvmlDeviceGetTemperature(gpu,0)
for dtype,cudnn,layout in [('float16',True,'channels_last'),('float32',True,'channels_last'),('float16',False,'channels_last'),('float16',True,'contiguous_format')]:
    while temp()>77:time.sleep(2)
    torch.manual_seed(42)
    torch.backends.cudnn.enabled=cudnn
    model=torchvision.models.resnet50(num_classes=100).cuda().to(memory_format=getattr(torch,layout)).train()
    generator=torch.Generator().manual_seed(1234)
    x,y=synthetic_batch(torch,8,96,100,generator,torch.device('cuda'))
    x=x.to(memory_format=getattr(torch,layout))
    bad=[]
    def hook(name):
        def record(mod,args,out):
            if not bad and not torch.isfinite(out).all().item():bad.append(name)
        return record
    for name,module in model.named_modules():
        if not list(module.children()):module.register_forward_hook(hook(name))
    opt=torch.optim.SGD(model.parameters(),lr=.05,momentum=.9,weight_decay=5e-5)
    sched=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.05,total_steps=100)
    scaler=torch.amp.GradScaler('cuda',enabled=dtype=='float16')
    losses=[]
    for i in range(10):
        if temp()>=84:break
        with torch.autocast('cuda',dtype=torch.float16,enabled=dtype=='float16'):
            logits=model(x)
            loss=torch.nn.functional.cross_entropy(logits,y)
        if not torch.isfinite(loss).item():break
        losses.append(round(loss.item(),4))
        opt.zero_grad(set_to_none=True)
        scaler.scale(loss).backward();scaler.step(opt);scaler.update();sched.step()
        x,y=synthetic_batch(torch,8,96,100,generator,torch.device('cuda'))
        x=x.to(memory_format=getattr(torch,layout))
    print(json.dumps(dict(dtype=dtype,cudnn=cudnn,layout=layout,first_bad=bad,finite_steps=len(losses),losses=losses,temp=temp())),flush=True)
    del model,opt,sched,scaler,x,y,logits,loss
    torch.cuda.empty_cache()
