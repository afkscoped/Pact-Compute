"""Who may call each /api/v2 route, written from the intended policy (not copied from the code).

Shared by test_authorization_matrix (every route must be classified) and test_platform_authz (which exercises it).
Kinds: public (no login), agent (node token), webhook (secret path), authed (a signed-in user; roles None means any
signed-in user, with object-level scoping inside the handler)."""
PUBLIC, AGENT, WEBHOOK, AUTHED = 'public', 'agent', 'webhook', 'authed'
ADMIN = ('admin',)
OPS = ('admin', 'operator')
READ_ALL = ('admin', 'operator', 'auditor')
AUDIT = ('admin', 'auditor')
TWIN_READ = READ_ALL + ('researcher',)  # simulation results and the 3D replay: researchers study policy there
NOT_AUDITOR = ('admin', 'operator', 'researcher', 'consumer', 'submitter', 'producer', 'reviewer')  # then project membership decides

V2_POLICY = {
    ('POST', '/api/v2/auth/login'): (PUBLIC, None),
    ('POST', '/api/v2/auth/logout'): (PUBLIC, None),
    ('POST', '/api/v2/agent/enroll'): (AGENT, None),
    ('POST', '/api/v2/agent/sync'): (AGENT, None),
    ('POST', '/api/v2/agent/challenges/{challenge_id}/commit'): (AGENT, None),
    ('POST', '/api/v2/agent/challenges/{challenge_id}/reveal'): (AGENT, None),
    ('POST', '/api/v2/k8s/admission/{key}'): (WEBHOOK, None),
    # self service
    ('GET', '/api/v2/me'): (AUTHED, None),
    ('GET', '/api/v2/why'): (AUTHED, None),  # explanations; scoped inside (own projects unless READ_ALL, people page READ_ALL)
    ('POST', '/api/v2/me/password'): (AUTHED, None),
    ('POST', '/api/v2/me/mfa/begin'): (AUTHED, None),
    ('POST', '/api/v2/me/mfa/confirm'): (AUTHED, None),
    ('GET', '/api/v2/me/tokens'): (AUTHED, None),
    ('POST', '/api/v2/me/tokens'): (AUTHED, None),
    ('POST', '/api/v2/console'): (AUTHED, ADMIN),
    ('DELETE', '/api/v2/me/tokens/{token_id}'): (AUTHED, None),
    ('POST', '/api/v2/me/ssh-keys'): (AUTHED, None),
    # identity administration
    ('GET', '/api/v2/users'): (AUTHED, ('admin', 'auditor', 'operator')),
    ('POST', '/api/v2/users'): (AUTHED, ADMIN),
    ('POST', '/api/v2/users/import'): (AUTHED, ADMIN),
    ('GET', '/api/v2/users/{member_id}'): (AUTHED, AUDIT),
    ('POST', '/api/v2/users/{member_id}/status'): (AUTHED, ADMIN),
    ('POST', '/api/v2/users/{member_id}/role'): (AUTHED, ADMIN),
    ('POST', '/api/v2/users/{member_id}/reset-password'): (AUTHED, ADMIN),
    ('POST', '/api/v2/users/{member_id}/mfa-reset'): (AUTHED, ADMIN),
    ('POST', '/api/v2/users/{member_id}/revoke-sessions'): (AUTHED, ADMIN),
    ('DELETE', '/api/v2/users/{member_id}/tokens/{token_id}'): (AUTHED, ADMIN),
    # organisation tree (reads are scoped to the caller's projects unless they can read everything)
    ('GET', '/api/v2/org'): (AUTHED, None),
    ('GET', '/api/v2/departments'): (AUTHED, None),
    ('POST', '/api/v2/departments'): (AUTHED, ADMIN),
    ('PATCH', '/api/v2/departments/{department_id}/quota'): (AUTHED, ADMIN),
    ('GET', '/api/v2/projects'): (AUTHED, None),
    ('POST', '/api/v2/projects'): (AUTHED, ADMIN),
    ('PATCH', '/api/v2/projects/{project_id}/quota'): (AUTHED, ADMIN),
    ('POST', '/api/v2/projects/{project_id}/members'): (AUTHED, NOT_AUDITOR),  # project leads and admins (object-level)
    ('DELETE', '/api/v2/projects/{project_id}/members/{member_id}'): (AUTHED, NOT_AUDITOR),
    # grants
    ('GET', '/api/v2/grants'): (AUTHED, None),
    ('POST', '/api/v2/grants'): (AUTHED, ADMIN),
    ('POST', '/api/v2/grants/request'): (AUTHED, NOT_AUDITOR),  # project members ask; an admin approves
    ('POST', '/api/v2/grants/{grant_id}/approve'): (AUTHED, ADMIN),
    ('POST', '/api/v2/grants/{grant_id}/extend'): (AUTHED, ADMIN),
    ('POST', '/api/v2/grants/{grant_id}/revoke'): (AUTHED, ADMIN),
    # contract-grounded agreements: producers publish offers, project members propose agreements, the producer accepts
    ('GET', '/api/v2/offers'): (AUTHED, None),
    ('POST', '/api/v2/offers'): (AUTHED, ('admin', 'producer')),  # a producer may offer only a pool whose machines are all theirs
    ('POST', '/api/v2/offers/{offer_id}/price'): (AUTHED, ('admin', 'producer')),  # the offer's own producer (object-level)
    ('POST', '/api/v2/offers/{offer_id}/withdraw'): (AUTHED, ('admin', 'producer')),
    ('GET', '/api/v2/offers/pricing-audit'): (AUTHED, READ_ALL),
    ('POST', '/api/v2/agreements/compile'): (AUTHED, None),  # read-only dry run
    ('GET', '/api/v2/agreements'): (AUTHED, None),  # scoped to the caller's projects and offers
    ('POST', '/api/v2/agreements'): (AUTHED, None),  # project membership decides
    ('GET', '/api/v2/agreements/{agreement_id}'): (AUTHED, None),  # parties, project members, read-all roles
    ('GET', '/api/v2/agreements/{agreement_id}/audit'): (AUTHED, None),
    ('POST', '/api/v2/agreements/{agreement_id}/accept'): (AUTHED, ('admin', 'producer')),  # the offer's producer (object-level)
    ('POST', '/api/v2/agreements/{agreement_id}/decline'): (AUTHED, ('admin', 'producer')),
    ('POST', '/api/v2/agreements/{agreement_id}/cancel'): (AUTHED, None),  # the parties or an administrator
    # useful-work contracts (work_ledger)
    ('POST', '/api/v2/inputs/cpu'): (AUTHED, None),  # ephemeral CPU preview for browser sessions
    ('GET', '/api/v2/inputs/options'): (AUTHED, None),  # machines in the caller's pools
    ('GET', '/api/v2/inputs'): (AUTHED, None),  # own uploads only
    ('POST', '/api/v2/inputs'): (AUTHED, NOT_AUDITOR),  # project membership decides
    ('GET', '/api/v2/inputs/{set_id}'): (AUTHED, None),  # the uploader only, administrators included
    ('GET', '/api/v2/inputs/{set_id}/output'): (AUTHED, None),
    ('GET', '/api/v2/inputs/{set_id}/files/{row}'): (AUTHED, None),  # the uploader only
    ('POST', '/api/v2/inputs/{set_id}/submit'): (AUTHED, NOT_AUDITOR),
    ('POST', '/api/v2/inputs/{set_id}/withdraw'): (AUTHED, NOT_AUDITOR),
    ('GET', '/api/v2/agent/workloads/{workload_id}/inputs'): (AGENT, None),  # current attempt on a consented machine
    ('GET', '/api/v2/agent/workloads/{workload_id}/inputs/{row}'): (AGENT, None),
    ('POST', '/api/v2/agent/workloads/{workload_id}/output'): (AGENT, None),
    ('GET', '/api/v2/work/contracts'): (AUTHED, None),  # scoped to own projects and own side; reviewers see redacted parties
    ('GET', '/api/v2/work/contracts/{contract_id}'): (AUTHED, None),
    ('POST', '/api/v2/work/contracts'): (AUTHED, NOT_AUDITOR),  # project membership decides
    ('POST', '/api/v2/work/contracts/{contract_id}/sign'): (AUTHED, NOT_AUDITOR),  # only the named party
    ('POST', '/api/v2/work/contracts/{contract_id}/settle'): (AUTHED, NOT_AUDITOR),
    ('POST', '/api/v2/work/contracts/{contract_id}/evidence/{evidence_id}/review'): (AUTHED, ('admin', 'operator', 'reviewer')),  # never a party to the contract
    ('POST', '/api/v2/work/contracts/{contract_id}/refund'): (AUTHED, NOT_AUDITOR),  # provider or reviewer
    ('POST', '/api/v2/work/contracts/{contract_id}/dispute'): (AUTHED, NOT_AUDITOR),  # a party
    ('POST', '/api/v2/work/contracts/{contract_id}/resolve'): (AUTHED, ('admin', 'operator', 'reviewer')),  # never a party
    ('POST', '/api/v2/work/contracts/{contract_id}/cancel'): (AUTHED, NOT_AUDITOR),  # a party or admin
    ('POST', '/api/v2/work/sandbox/fund'): (AUTHED, ADMIN),
    ('GET', '/api/v2/work/sandbox'): (AUTHED, None),
    ('GET', '/api/v2/work/compare'): (AUTHED, None),  # archived register
    ('GET', '/api/v2/work/gate/{project_id}'): (AUTHED, READ_ALL),
    ('POST', '/api/v2/work/gate/approve'): (AUTHED, ADMIN),  # two different people
    ('POST', '/api/v2/work/recover'): (AUTHED, OPS),
    ('GET', '/api/v2/work/energy'): (AUTHED, READ_ALL),
    ('GET', '/api/v2/work/providers'): (AUTHED, None),
    # workloads (project membership decides)
    ('GET', '/api/v2/templates'): (AUTHED, None),
    ('POST', '/api/v2/batch/preview'): (AUTHED, None),
    ('POST', '/api/v2/batch/submit'): (AUTHED, NOT_AUDITOR),
    ('POST', '/api/v2/workloads'): (AUTHED, NOT_AUDITOR),
    ('POST', '/api/v2/workloads/estimate'): (AUTHED, None),  # read-only quote; project membership decides
    ('GET', '/api/v2/workloads'): (AUTHED, None),
    ('GET', '/api/v2/workloads/{workload_id}'): (AUTHED, None),
    ('POST', '/api/v2/workloads/{workload_id}/shadow'): (AUTHED, ADMIN),
    ('POST', '/api/v2/workloads/{workload_id}/cancel'): (AUTHED, NOT_AUDITOR),
    ('POST', '/api/v2/workloads/{workload_id}/resume'): (AUTHED, NOT_AUDITOR),
    ('GET', '/api/v2/workloads/{workload_id}/logs'): (AUTHED, None),
    ('GET', '/api/v2/workloads/{workload_id}/metrics'): (AUTHED, None),
    ('GET', '/api/v2/workloads/{workload_id}/batch-output'): (AUTHED, None),
    ('GET', '/api/v2/workloads/{workload_id}/verify'): (AUTHED, None),
    ('GET', '/api/v2/workloads/{workload_id}/receipts'): (AUTHED, None),
    # fleet
    ('GET', '/api/v2/catalog'): (AUTHED, None),
    ('GET', '/api/v2/fleet'): (AUTHED, None),  # node owners see their own nodes
    ('GET', '/api/v2/nodes/{node_id}'): (AUTHED, None),
    ('POST', '/api/v2/nodes/enrollments'): (AUTHED, OPS),
    ('POST', '/api/v2/nodes/simulated'): (AUTHED, OPS),
    ('POST', '/api/v2/nodes/{node_id}/challenge'): (AUTHED, READ_ALL),
    ('POST', '/api/v2/nodes/{node_id}/lifecycle'): (AUTHED, OPS),
    ('GET', '/api/v2/challenges/{challenge_id}'): (AUTHED, None),
    ('POST', '/api/v2/gpus/{gpu_id}/sharing'): (AUTHED, OPS),
    ('GET', '/api/v2/gpus/{gpu_id}/metrics'): (AUTHED, None),
    ('GET', '/api/v2/telemetry/{gpu_id}/stored'): (AUTHED, READ_ALL),
    ('GET', '/api/v2/metrics'): (AUTHED, READ_ALL),
    # monitoring
    ('GET', '/api/v2/monitoring'): (AUTHED, READ_ALL),
    ('POST', '/api/v2/monitoring/checks/{check_id}/ack'): (AUTHED, OPS),
    ('POST', '/api/v2/monitoring/downtime'): (AUTHED, OPS),
    # credits
    ('GET', '/api/v2/credits/projects/{project_id}'): (AUTHED, None),
    ('POST', '/api/v2/credits/projects/{project_id}/fund'): (AUTHED, ADMIN),
    ('GET', '/api/v2/budgets'): (AUTHED, READ_ALL),
    ('POST', '/api/v2/budgets'): (AUTHED, ADMIN),
    ('DELETE', '/api/v2/budgets/{budget_id}'): (AUTHED, ADMIN),
    ('GET', '/api/v2/usage'): (AUTHED, READ_ALL),
    ('GET', '/api/v2/disputes'): (AUTHED, READ_ALL),
    ('POST', '/api/v2/disputes/{dispute_id}'): (AUTHED, ADMIN),
    ('GET', '/api/v2/credits/reconcile'): (AUTHED, AUDIT),
    # policy shield
    ('GET', '/api/v2/rules'): (AUTHED, None),
    ('POST', '/api/v2/rules'): (AUTHED, ADMIN),
    ('POST', '/api/v2/rules/{rule_id}/status'): (AUTHED, ADMIN),
    ('POST', '/api/v2/rules/check'): (AUTHED, None),
    ('POST', '/api/v2/lab/rules/trace'): (AUTHED, None),  # pure: text and action come from the caller
    ('GET', '/api/v2/lab/rules/scenarios'): (AUTHED, None),  # fixed examples
    ('GET', '/api/v2/lab/rules/runtime'): (AUTHED, READ_ALL),
    ('GET', '/api/v2/lab/studies/{name}'): (AUTHED, None),  # fixed inputs, no organisation data
    ('GET', '/api/v2/lab/capabilities'): (AUTHED, READ_ALL),
    ('GET', '/api/v2/lab/access'): (AUTHED, READ_ALL),
    ('GET', '/api/v2/lab/workloads/{workload_id}/export.csv'): (AUTHED, None),
    ('GET', '/api/v2/lab/layers/study'): (AUTHED, None),  # modelled study
    ('GET', '/api/v2/lab/layers/{workload_id}'): (AUTHED, None),
    ('POST', '/api/v2/rules/explain'): (AUTHED, None),  # read-only: sentence -> pattern, LTLf, DFA (no data read)
    # scheduler internals and GPU reputation, explained (read-only)
    ('GET', '/api/v2/scheduler/queues'): (AUTHED, ('admin', 'operator', 'auditor', 'researcher')),
    ('GET', '/api/v2/scheduler/cycles'): (AUTHED, ('admin', 'operator', 'auditor', 'researcher')),
    ('GET', '/api/v2/scheduler/demo'): (AUTHED, None),  # simulated scenario, no tenant data
    ('GET', '/api/v2/reputation'): (AUTHED, ('admin', 'operator', 'auditor', 'researcher')),
    ('GET', '/api/v2/reputation/simulated'): (AUTHED, None),  # simulated GPUs, no tenant data
    ('GET', '/api/v2/reputation/{gpu_id}'): (AUTHED, ('admin', 'operator', 'auditor', 'researcher')),
    # administration
    ('GET', '/api/v2/audit'): (AUTHED, AUDIT),
    ('GET', '/api/v2/audit/verify'): (AUTHED, AUDIT),
    ('GET', '/api/v2/settings'): (AUTHED, READ_ALL),
    ('PUT', '/api/v2/settings/{key}'): (AUTHED, ADMIN),
    ('POST', '/api/v2/controller/tick'): (AUTHED, OPS),
    ('GET', '/api/v2/controller/status'): (AUTHED, READ_ALL),
    ('GET', '/api/v2/integrity'): (AUTHED, AUDIT),
    # live collusion watch (Lab): a simulated market per person (owner-only, 404 for anyone else); the real offers need READ_ALL
    ('POST', '/api/v2/collusion/watch'): (AUTHED, None),
    ('POST', '/api/v2/collusion/watch/{watch_id}/step'): (AUTHED, None),
    ('POST', '/api/v2/collusion/watch/{watch_id}/control'): (AUTHED, None),
    ('GET', '/api/v2/collusion/offers'): (AUTHED, READ_ALL),
    ('GET', '/api/v2/stream'): (AUTHED, None),  # live notices, scoped per role inside (platform/feed.py)
    ('GET', '/api/v2/carbon'): (AUTHED, None),  # public NESO grid data, same for every tenant
    ('GET', '/api/v2/carbon/footprint'): (AUTHED, None),  # scoped inside like the workload list
    ('GET', '/api/v2/carbon/receipts/{workload_id}'): (AUTHED, None),  # object-level: workload_or_404
    ('POST', '/api/v2/carbon/plan'): (AUTHED, None),  # what-if, writes nothing
    ('GET', '/api/v2/calibration'): (AUTHED, None),  # how the simulated GPUs were calibrated, same for every tenant
    ('GET', '/api/v2/results/replay'): (AUTHED, None),
    ('GET', '/api/v2/results/registry'): (AUTHED, None),  # committed research results, same for every tenant
    # cluster and twin
    ('POST', '/api/v2/cluster/build'): (AUTHED, OPS),  # quotas and the Kubernetes switch: admin only (inside)
    ('GET', '/api/v2/k8s/manifests'): (AUTHED, OPS),
    ('GET', '/api/v2/k8s/fake-gpu-values'): (AUTHED, OPS),
    ('GET', '/api/v2/k8s/status'): (AUTHED, READ_ALL),
    ('POST', '/api/v2/twin/runs'): (AUTHED, OPS),
    ('GET', '/api/v2/twin/runs'): (AUTHED, TWIN_READ),
    ('GET', '/api/v2/twin/runs/{run_id}'): (AUTHED, TWIN_READ),
    ('GET', '/api/v2/twin/runs/{run_id}/timeline'): (AUTHED, TWIN_READ),  # event log for the 3D replay
    ('GET', '/api/v2/twin/defaults'): (AUTHED, TWIN_READ),
}

# Valid request bodies, so role checks are reached (FastAPI validates bodies before the handler runs).
BODIES = {
    '/api/v2/inputs/cpu': {'name': 'test', 'content': 'YmFk'},
    '/api/v2/inputs': {'project_id': 'nope', 'request_id': 'b' * 32},
    '/api/v2/inputs/{set_id}/submit': {'machines': ['nope'], 'consent': True},
    '/api/v2/work/contracts': {'project_id': 'nope', 'request_id': 'c' * 32},
    '/api/v2/work/contracts/{contract_id}/sign': {'party': 'buyer', 'digest': '0' * 64},
    '/api/v2/work/contracts/{contract_id}/evidence/{evidence_id}/review': {'accept': False, 'note': 'probe'},
    '/api/v2/work/contracts/{contract_id}/refund': {'start': 0, 'end': 1, 'reason': 'probe'},
    '/api/v2/work/contracts/{contract_id}/dispute': {'start': 0, 'end': 1, 'reason': 'probe'},
    '/api/v2/work/contracts/{contract_id}/resolve': {'accept': False, 'note': 'probe'},
    '/api/v2/work/sandbox/fund': {'project_id': 'nope', 'credits': 1, 'request_id': 'd' * 32},
    '/api/v2/work/gate/approve': {'role': 'nobody'},
    '/api/v2/collusion/watch': {'cast': 'competitive', 'seed': 1},
    '/api/v2/collusion/watch/{watch_id}/step': {'hours': 1},
    '/api/v2/collusion/watch/{watch_id}/control': {'shield': True},
    '/api/v2/offers': {'pool': 'probe-pool', 'rate_credits_hour': 1, 'hours': 1},
    '/api/v2/offers/{offer_id}/price': {'rate_credits_hour': 2},
    '/api/v2/agreements/compile': {'offer_id': 'nope', 'text': 'Jobs must use 1 GPU.', 'hours': 1},
    '/api/v2/agreements': {'offer_id': 'nope', 'project_id': 'nope', 'text': 'Jobs must use 1 GPU.', 'hours': 1},
    '/api/v2/agreements/{agreement_id}/decline': {'reason': 'probe'},
    '/api/v2/agreements/{agreement_id}/cancel': {'reason': 'probe'},
    '/api/v2/me/password': {'current': 'not-my-password', 'new': 'another-long-password-1'},
    '/api/v2/me/mfa/confirm': {'code': '000000'},
    '/api/v2/me/tokens': {'name': 'probe', 'scopes': ['read']},
    '/api/v2/console': {'line': 'login'},  # refused before anything runs
    '/api/v2/me/ssh-keys': {'name': 'probe', 'public_key': 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIProbeKeyProbeKeyProbeKey probe'},
    '/api/v2/users': {'username': 'probe-user', 'role': 'consumer'},
    '/api/v2/users/import': {'csv': 'username,role\nprobe-import,consumer\n'},
    '/api/v2/users/{member_id}/status': {'status': 'suspended'},
    '/api/v2/users/{member_id}/role': {'role': 'consumer'},
    '/api/v2/departments': {'slug': 'probe-dept', 'name': 'Probe'},
    '/api/v2/departments/{department_id}/quota': {'quota': 1},
    '/api/v2/projects': {'department_id': 'nope', 'slug': 'probe-proj', 'name': 'Probe'},
    '/api/v2/projects/{project_id}/quota': {'quota': 1},
    '/api/v2/projects/{project_id}/members': {'username': 'nobody'},
    '/api/v2/grants': {'project_id': 'nope', 'pool': 'nope', 'hours': 1},
    '/api/v2/grants/request': {'project_id': 'nope', 'pool': 'nope', 'hours': 1},
    '/api/v2/grants/{grant_id}/extend': {'hours': 1},
    '/api/v2/grants/{grant_id}/revoke': {'reason': 'probe'},
    '/api/v2/batch/preview': {'project_id': 'nope', 'pool': 'twin', 'request_id': 'a' * 32},
    '/api/v2/batch/submit': {'project_id': 'nope', 'pool': 'twin', 'request_id': 'a' * 32},
    '/api/v2/workloads': {'project_id': 'nope', 'template': 'gemm-burn'},
    '/api/v2/workloads/estimate': {'project_id': 'nope', 'template': 'gemm-burn'},
    '/api/v2/nodes/enrollments': {'node_id': 'probe-node', 'name': 'Probe'},
    '/api/v2/nodes/simulated': {'node_id': 'probe-sim', 'count': 1},
    '/api/v2/nodes/{node_id}/lifecycle': {'target': 'maintenance'},
    '/api/v2/gpus/{gpu_id}/sharing': {'mode': 'whole'},
    '/api/v2/monitoring/checks/{check_id}/ack': {'comment': 'probe'},
    '/api/v2/monitoring/downtime': {'host': 'nope', 'hours': 1, 'comment': 'probe'},
    '/api/v2/credits/projects/{project_id}/fund': {'credits': 1},
    '/api/v2/budgets': {'scope_type': 'project', 'scope': 'nope', 'limit_credits': 1},
    '/api/v2/disputes/{dispute_id}': {'decision': 'waive'},
    '/api/v2/rules': {'source': 'batch workloads must finish within 4 hours'},
    '/api/v2/rules/{rule_id}/status': {'status': 'disabled'},
    '/api/v2/rules/check': {'action': {}},
    '/api/v2/lab/rules/trace': {'source': 'no new work on GPUs hotter than 85 C'},
    '/api/v2/rules/explain': {'sources': ['no new work on GPUs hotter than 85 C']},
    '/api/v2/settings/{key}': {},
    '/api/v2/cluster/build': {'node_ids': ['nope'], 'pool': 'probe'},
    '/api/v2/twin/runs': {'base': {'trace': 'synthetic', 'nodes': 1, 'hours': 0.5}},
    '/api/v2/carbon/plan': {'template': 'gemm-burn', 'runtime_hours': 1, 'finish_within_hours': 6},
}
