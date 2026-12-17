import runpy
import sqlite3
from pathlib import Path

import pytest

inspect = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/check_presenters.py'))['inspect']


def test_read_only_three_presenter_check():
    db = sqlite3.connect(':memory:')
    db.executescript("""
        create table p_projects(id,org_id,slug);
        insert into p_projects values ('p','org','rtx-lab');
        create table p_queues(project_id,org_id,kind,pool,active,gpu_quota,gpu_limit);
        insert into p_queues values('p','org','project','campus',1,1,2);
        create table wallets(org_id,owner_key,balance,held);
        insert into wallets values('org','org:project:p',1000,250);
        create table members(id,org_id,username,role);
        create table p_user_profiles(member_id,status,locked_until);
        create table p_project_members(project_id,member_id,role);
        create table p_nodes(id,lifecycle,reclaimed,last_seen,labels,org_id,pool,provenance);
        create table p_gpus(id,node_id,model,health);
        insert into p_nodes values('n','ready',0,99,'{}','org','campus','real');
        insert into p_gpus values('g','n','RTX 4050','ok');
    """)
    names = ['one','two','three']
    for name in names:
        db.execute("insert into members values(?,'org',?,'researcher')",(name,name))
        db.execute("insert into p_user_profiles values(?,'active',null)",(name,))
        db.execute("insert into p_project_members values('p',?,'member')",(name,))
    db.execute('pragma query_only=on')
    report = inspect(db,'rtx-lab',names,100)
    assert report['equal_memberships'] and report['available_cents']==750 and not report['warnings']
    with pytest.raises(ValueError):
        inspect(db,'rtx-lab',['one']*3,100)
    db.execute('pragma query_only=off')
    db.executescript("""
        update members set org_id='foreign' where id='one';
        update p_user_profiles set locked_until=200 where member_id='two';
        update p_project_members set role='viewer' where member_id='three';
        update p_gpus set model='GTX 1650';
    """)
    report = inspect(db,'rtx-lab',names,150)
    assert not report['equal_memberships'] and all(u['issues'] for u in report['presenters'])
    assert report['nodes'][0]['monitor_only'] and not report['nodes'][0]['fresh']
    assert len(report['warnings'])==2
    db.close()


def test_controlled_reclaim_preserves_other_inputs():
    run = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/paired_reclaim.py'))['run']
    report = run()
    assert report == run()
    off, on = report['runs']
    assert len(off['waiting']) == 3 and not off['admitted'] and not off['displaced']
    assert on['displaced'] == ['loan'] and on['admitted'] == ['entitled']
    assert set(on['waiting']) == {'half','quarter'}
