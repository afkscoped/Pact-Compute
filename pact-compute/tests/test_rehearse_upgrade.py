"""Upgrade rehearsal on a copy: new tables are added, old rows stay, the live file is untouched."""
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from pact.db import Base
import pact.platform.models  # noqa: F401

spec = importlib.util.spec_from_file_location('rehearse_upgrade', Path(__file__).resolve().parents[1] / 'scripts/rehearse_upgrade.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
ADDED = ['p_board_windows', 'p_input_sets', 'p_work_contracts']


def old_database(path):
    engine = create_engine('sqlite:///' + path.as_posix())
    Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name not in ADDED])
    engine.dispose()
    db = sqlite3.connect(path)
    db.execute('PRAGMA foreign_keys=OFF')
    db.execute("INSERT INTO organizations (id, name) VALUES ('o','Org')")
    db.commit()
    db.close()


def test_new_tables_are_added_to_the_copy_only(tmp_path):
    live, copy = tmp_path / 'live.db', tmp_path / 'copy.db'
    old_database(live)
    before = live.read_bytes()
    result = tool.rehearse(live, copy)
    assert result['ok'] and result['tables_added'] == ADDED and result['rows_kept'] == 1 and result['unfinished_workloads'] == 0
    assert live.read_bytes() == before
    with pytest.raises(SystemExit, match='already exists'):
        tool.rehearse(live, copy)


def test_a_missing_column_stops_the_upgrade(tmp_path):
    live = tmp_path / 'live.db'
    old_database(live)
    db = sqlite3.connect(live)
    db.execute('ALTER TABLE p_nodes DROP COLUMN reclaimed')
    db.commit()
    db.close()
    result = tool.rehearse(live, tmp_path / 'copy.db')
    assert not result['ok'] and result['problems'] == ['p_nodes has no column reclaimed']
