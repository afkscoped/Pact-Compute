"""Local host operator check. Never logs in, reads credentials or changes an account."""
import argparse
import json
from pathlib import Path
import sqlite3
import time


def inspect(db, slug, names, now):
    if len(names) != 3 or len(set(names)) != 3:
        raise ValueError('Choose three distinct usernames.')
    projects = db.execute("SELECT id,org_id FROM p_projects WHERE slug=?", (slug,)).fetchall()
    if len(projects) != 1:
        raise ValueError('Expected exactly one matching project. Check the database and slug.')
    pid, org = projects[0]
    queue = db.execute("SELECT pool,active,gpu_quota,gpu_limit FROM p_queues "
                       "WHERE project_id=? AND org_id=? AND kind='project'", (pid, org)).fetchall()
    if len(queue) != 1:
        raise ValueError('A unique project queue is required.')
    pool, active, quota, limit = queue[0]
    users = []
    for name in names:
        row = db.execute("""SELECT m.role,u.status,u.locked_until,pm.role
          FROM members m LEFT JOIN p_user_profiles u ON u.member_id=m.id
          LEFT JOIN p_project_members pm ON pm.member_id=m.id AND pm.project_id=?
          WHERE m.username=? AND m.org_id=?""", (pid, name, org)).fetchone()
        role, status, until, membership = row or (None, None, None, None)
        issues = []
        if not row:
            issues.append('missing in project organization')
        else:
            if role != 'researcher':
                issues.append('expected researcher')
            if status != 'active' or (until and until > now):
                issues.append('profile inactive, missing or locked')
            if membership != 'member':
                issues.append('expected project member')
        users.append(dict(username=name, role=role, membership=membership, issues=issues))
    wallet = db.execute('SELECT balance-held FROM wallets WHERE org_id=? AND owner_key=?',
                        (org, f'{org}:project:{pid}')).fetchone()
    nodes = []
    for node, state, reclaimed, seen, labels, model, health in db.execute("""
        SELECT n.id,n.lifecycle,n.reclaimed,n.last_seen,n.labels,g.model,g.health
        FROM p_nodes n JOIN p_gpus g ON g.node_id=n.id
        WHERE n.org_id=? AND n.pool=? AND n.provenance='real' ORDER BY n.id,g.id""", (org, pool)):
        age = round(now-seen, 1) if seen else None
        nodes.append(dict(node=node, model=model, heartbeat_age_s=age, state=state, reclaimed=bool(reclaimed),
                          health=health, private_opt_in=bool((json.loads(labels or '{}') or {}).get('private_files')),
                          monitor_only='1650' in (model or ''), fresh=age is not None and 0 <= age <= 30))
    warnings = []
    if not active or pool != 'campus' or limit == 0:
        warnings.append('Check active campus queue and hard limit.')
    if not wallet or wallet[0] <= 0:
        warnings.append('No spendable project balance.')
    if any(n['monitor_only'] and not n['reclaimed'] for n in nodes):
        warnings.append('GTX 1650 is not reclaimed. Keep it out of scheduling and challenges.')
    if not any(n['fresh'] and not n['reclaimed'] and n['state']=='ready' and n['health']=='ok'
               and not n['monitor_only'] for n in nodes):
        warnings.append('No fresh ready non-1650 board. Check the agent and owner approval.')
    return dict(project=slug, pool=pool, quota=quota, limit=limit, available_cents=wallet[0] if wallet else None,
                presenters=users, equal_memberships=all(not u['issues'] for u in users), nodes=nodes,
                warnings=warnings, scope='Configuration only. Verify individual sign-in, estimate, owner consent and receipts separately.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--project', default='rtx-lab')
    parser.add_argument('--users', nargs=3, default=['sohan','sashank','nithesh'])
    args = parser.parse_args()
    connection = sqlite3.connect(args.db.resolve(strict=True).as_uri()+'?mode=ro', uri=True, timeout=3)
    try:
        connection.execute('PRAGMA query_only=ON')
        connection.execute('BEGIN')
        result = inspect(connection, args.project, args.users, time.time())
        print(json.dumps(result, indent=2))
        raise SystemExit(0 if result['equal_memberships'] and not result['warnings'] else 2)
    finally:
        connection.close()
