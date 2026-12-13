from pact.platform.agent.health import checks


def states(rows):
    return {r['service'].split('_',1)[1]:r['exit_code'] for r in checks(0,rows)}


def row(**kw):
    return dict(util=90, thermal=False, ecc_corrected=0, ecc_uncorrected=0,
                pcie_width=8, pcie_max_width=8, xid=[], **kw)


def test_missing_counters_are_unknown():
    assert set(states([{}]).values()) == {3}


def test_healthy_and_idle_pcie():
    r=row(); r.update(util=0,pcie_width=1)
    assert set(states([r]).values()) == {0}


def test_thermal_uses_the_whole_window():
    cold=row(); hot={**cold,'thermal':True}
    assert states([hot,cold])['thermal']==1
    assert states([hot,hot,cold])['thermal']==2


def test_pcie_is_only_judged_under_load():
    r=row(); r.update(pcie_width=4)
    assert states([r])['pcie']==1
    r['util']=10
    assert states([r])['pcie']==0


def test_ecc_and_xid_severity():
    assert states([row(),{**row(),'ecc_corrected':1}])['ecc']==1
    assert states([{**row(),'ecc_uncorrected':1}])['ecc']==2
    assert states([{**row(),'xid':[13,31,43]}])['xid']==1
    assert states([{**row(),'xid':[79]}])['xid']==2


def test_unsupported_nvml_does_not_crash(monkeypatch):
    from pact.platform.agent.health import HealthProbe
    monkeypatch.setattr('pact.platform.agent.health.platform.system',lambda:'Linux')
    p=HealthProbe(object())
    p.observe([{'index':0}])
    assert all(r['exit_code']==3 for r in p.results())
    p.close()


def test_cuda_preparation_requires_real_cuda_on_every_device(monkeypatch):
    from pact.platform.agent import gpu
    calls=[]
    def solve(seed,size,index):
        calls.append(index)
        return None,None,{'engine':'cuda' if index==0 else 'cpu'}
    monkeypatch.setattr(gpu,'solve_challenge',solve)
    assert gpu.prepare_cuda([0]) is True
    assert gpu.prepare_cuda([0,1]) is False
    assert calls==[0,0,1]


from test_platform_allocation import world  # noqa: E402,F401


def test_sync_passive_checks_soft_hard_recovery(world):
    from sqlalchemy import select
    from pact.db import session
    from pact.platform import allocation, inventory
    from pact.platform.models import Check
    with session(write=True) as db:
        node=inventory.node_for_token(db,world['node_token'])
        for attempt in range(3):
            allocation.agent_sync(db,node,{'checks':checks(0,[{**row(),'thermal':True}])})
            c=db.scalar(select(Check).where(Check.host==node.id,Check.service=='passive/gpu0_thermal'))
            assert c.state=='CRITICAL'
            assert c.state_type==('HARD' if attempt==2 else 'SOFT')
        allocation.agent_sync(db,node,{'checks':checks(0,[row()])})
        assert c.state=='OK' and c.state_type=='HARD'
