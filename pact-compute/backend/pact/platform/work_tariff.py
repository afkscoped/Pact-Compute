"""Non-posting accepted-row tariff. All amounts are integer millicents."""
from dataclasses import dataclass
from hashlib import sha256
import json


@dataclass(frozen=True)
class Tariff:
    maximum: int
    price: int
    provider_bps: int = 8000
    revision: str = 'shadow-rows-v1'

    def __post_init__(self):
        if (any(type(v) is not int for v in (self.maximum, self.price, self.provider_bps))
                or not 0 < self.maximum <= 100000 or not 0 <= self.price <= 1000000
                or not 0 <= self.provider_bps <= 10000):
            raise ValueError('Invalid tariff bounds')

    @property
    def digest(self):
        return sha256(json.dumps(vars(self), sort_keys=True).encode()).hexdigest()


def replay(contract, events, refunds=()):
    """Fold an ordered scoped evidence stream. Never write the production journal."""
    seen, accepted, reversed_rows, journal, decisions = {}, set(), set(), [], []
    last_fence = last_seq = -1
    for event in events:
        fence, seq = event['fence'], event['seq']
        start, end = event['start'], event['end']
        if (any(type(v) is not int for v in (fence, seq, start, end))
                or min(seq, fence) < 0 or not 0 <= start < end <= contract.maximum):
            raise ValueError('Invalid evidence range or sequence')
        key = (fence, seq)
        if key in seen:
            if seen[key] != event:
                raise ValueError('Conflicting evidence at the same sequence')
            continue
        if fence < last_fence or (fence == last_fence and seq != last_seq + 1):
            raise ValueError('Stale fence or discontinuous sequence')
        if event['tariff'] != contract.digest:
            raise ValueError('Wrong tariff revision')
        seen[key] = event
        last_fence, last_seq = key
        if event['status'] not in ('accepted', 'deferred', 'rejected'):
            raise ValueError('Unknown disposition')
        delta = 0
        if event['status'] == 'accepted':
            before = len(accepted)
            accepted.update(range(start, end))
            delta = len(accepted) - before
        decisions.append(dict(fence=fence, seq=seq, status=event['status'], delta=delta))

    def split(count):
        amount = count * contract.price
        provider = amount * contract.provider_bps // 10000
        return [-amount, provider, amount-provider]

    def post(kind, amounts):
        if sum(amounts):
            raise ValueError('Unbalanced journal')
        journal.append(dict(kind=kind, project=amounts[0], producer=amounts[1], platform=amounts[2]))

    post('close', split(len(accepted)))
    for group in refunds:
        rows = set(group)
        if any(type(r) is not int for r in rows) or not rows <= accepted:
            raise ValueError('Refund outside accepted units')
        if rows <= reversed_rows:
            continue
        old = split(len(accepted - reversed_rows))
        reversed_rows.update(rows)
        new = split(len(accepted - reversed_rows))
        post('reversal', [a-b for a,b in zip(new, old)])
    return dict(tariff=contract.digest, posted=False, held_mc=contract.maximum*contract.price,
                released_mc=(contract.maximum-len(accepted))*contract.price, accepted=len(accepted),
                refunded=len(reversed_rows), net_mc=(len(accepted)-len(reversed_rows))*contract.price,
                journal=journal, decisions=decisions)


def example():
    tariff = Tariff(120, 10000)
    events = [dict(fence=1, seq=0, start=0, end=90, status='accepted', tariff=tariff.digest),
              dict(fence=1, seq=1, start=90, end=100, status='rejected', tariff=tariff.digest)]
    return replay(tariff, events, [range(5), range(5)])


def shadow(workload, chain, windows):
    """Only full synthetic embedding batches with signed manifests and independent agreement qualify."""
    result = workload.verification.get('result') or {}
    manifest = result.get('manifest') or {}
    params = workload.spec.get('params', {})
    rows = params.get('images')
    if workload.template != 'embeddings' or type(rows) is not int or not 0 < rows <= 100000:
        return dict(status='excluded', reason='Only bounded embedding rows have a shadow price.')
    if workload.kind == 'verification' or workload.provenance != 'real':
        return dict(status='excluded', reason='Replays and simulated work earn no work credits.')
    contract = Tariff(rows, 10000)
    if workload.status != 'succeeded' or result.get('rows') != rows or not manifest:
        reason = 'Complete signed row coverage unavailable.'
    elif chain.get('ok') is not True or workload.verification.get('receipts_ok') is not True:
        reason = 'Missing or invalid signed evidence.'
    elif not windows or set(windows) != {'verified'}:
        reason = 'Require verified meter windows without overrides.'
    elif workload.verification.get('reexecution', {}).get('status') not in ('identical','equivalent'):
        reason = 'Independent replay agreement unavailable.'
    elif workload.verification['reexecution'].get('full_output_match') is not True:
        reason = 'Independent full artifact digest match required.'
    else:
        return dict(status='candidate', reason='Both signed workers reported matching full output digests. Files have not been retrieved.',
                    **replay(contract, [dict(fence=workload.fence, seq=0, start=0, end=rows,
                                             status='accepted', tariff=contract.digest)]))
    return dict(status='deferred', reason=reason, posted=False, net_mc=0)
