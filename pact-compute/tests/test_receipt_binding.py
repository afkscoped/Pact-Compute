"""L5: a receipt chain is evidence only for the workload it was signed for (replay of another job's chain)."""
from pact.platform import verification


def chain(workload, steps=(1, 2, 3), fence=1):
    prev, out = '0' * 64, []
    for step in steps:
        payload = {'workload': workload, 'fence': fence, 'step': step}
        digest = verification.receipt_hash(prev, payload)
        out.append({'payload': payload, 'prev_hash': prev, 'hash': digest, 'signature': None})
        prev = digest
    return out


def test_chain_for_another_workload_is_rejected():
    assert verification.verify_receipts(chain('job-a'), workload_id='job-a')['ok']
    result = verification.verify_receipts(chain('job-a'), workload_id='job-b')
    assert not result['ok'] and 'another workload' in result['detail']


from test_platform_allocation import world  # noqa: E402,F401


def test_server_rejects_replayed_chain(world):
    from pact.db import session
    from pact.platform import allocation
    from pact.platform.models import Node
    with session(write=True) as db:
        node = db.get(Node, world['real'])
        old = allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', pool=world['rpool'])
        new = allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', pool=world['rpool'])
        allocation.store_receipts(db, node, new, chain(old.id, fence=new.fence))
        assert new.verification['receipts_ok'] is False
        allocation.store_receipts(db, node, old, chain(old.id, fence=old.fence))
        assert old.verification['receipts_ok'] is True
