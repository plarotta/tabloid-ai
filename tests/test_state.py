"""Shared cross-run state (D55): the file backend, the database backend, and
moving history from one to the other."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

import pytest

from pipeline import state
from pipeline.state import DatabaseState, FileState, StateUnavailable, merge_into
from pipeline.storage import db

PG_URL = os.environ.get("TABLOID_TEST_DATABASE_URL")
needs_pg = pytest.mark.skipif(not PG_URL, reason="set TABLOID_TEST_DATABASE_URL")

T1 = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
T2 = datetime(2026, 12, 3, 18, 59, 57, tzinfo=UTC)


def test_auto_picks_the_database_only_when_one_is_configured(monkeypatch):
	monkeypatch.delenv("TABLOID_STATE", raising=False)
	assert state.backend_kind() == "file"
	monkeypatch.setenv("DATABASE_URL", "postgresql://x@localhost/x")
	assert state.backend_kind() == "database"
	monkeypatch.setenv("TABLOID_STATE", "file")
	assert state.backend_kind() == "file"


def test_an_explicit_path_is_always_the_file(monkeypatch, tmp_path):
	monkeypatch.setenv("DATABASE_URL", "postgresql://x@localhost/x")
	assert isinstance(state.open_state(tmp_path / "s.json"), FileState)


def test_an_unreachable_database_fails_loudly_rather_than_using_a_stale_file(monkeypatch, tmp_path):
	"""Falling back to whatever state.json this machine has is the bug: it is how
	a cloud run numbered itself episode 1."""
	(tmp_path / "state.json").write_text(json.dumps({"episode_number": 5}))
	monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
	monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/none")
	monkeypatch.setenv("TABLOID_DB_TRANSPORT", "postgres")
	with pytest.raises(StateUnavailable, match="TABLOID_STATE=file"):
		state.episode_number()


def test_merge_never_moves_state_backwards(tmp_path):
	f = FileState(tmp_path / "s.json")
	assert merge_into(f, window=T2, next_episode=4, covered=["a", "b"])
	assert merge_into(f, window=T1, next_episode=2, covered=["b"]) == {}
	assert f.last_successful_run() == T2
	assert f.episode_number() == 4
	assert f.covered_papers() == {"a", "b"}


# --- database ------------------------------------------------------------------


@pytest.fixture
def conn():
	c = db.connect(PG_URL)
	c.batch(
		[
			("DROP VIEW IF EXISTS run_summary, spend_by_month", ()),
			(
				"DROP TABLE IF EXISTS artifacts, stage_events, run_papers, papers, calls, "
				"run_stages, runs, pipeline_state, covered_papers CASCADE",
				(),
			),
		]
	)
	db.migrate(c)
	yield c
	c.close()


@needs_pg
def test_database_state_matches_the_file_contract(conn):
	s = DatabaseState(conn)
	assert s.last_successful_run() is None
	assert s.episode_number() is None
	assert s.advance_episode_number() == 1, "unset counts as one"
	assert s.episode_number() == 2
	assert s.advance_episode_number() == 2
	s.set_episode_number(9)
	assert s.advance_episode_number() == 9
	s.mark_successful_run(T2)
	assert s.last_successful_run() == T2
	assert s.mark_covered(["x", "y", "x"], "2026-12-04", 400) == {"x", "y"}
	assert s.mark_covered(["y", "z"], "2026-12-11", 400) == {"x", "y", "z"}
	rows = dict(conn.query("SELECT arxiv_id, run_id FROM covered_papers"))
	assert rows["y"] == "2026-12-04", "the run that covered it first is kept"


@needs_pg
def test_module_api_uses_the_database_when_configured(conn, monkeypatch, tmp_path):
	monkeypatch.setenv("DATABASE_URL", PG_URL)
	monkeypatch.setattr(state, "STATE_PATH", tmp_path / "never.json")
	state.mark_successful_run(T1)
	assert state.advance_episode_number() == 1
	state.mark_covered(["p1"], run_id="r")
	assert state.last_successful_run() == T1
	assert state.episode_number() == 2
	assert state.covered_papers() == {"p1"}
	assert not (tmp_path / "never.json").exists()


@needs_pg
def test_import_folds_a_state_file_and_the_catalogue_into_the_database(conn, tmp_path):
	sf = tmp_path / "state.json"
	sf.write_text(
		json.dumps(
			{"last_successful_run": T1.isoformat(), "episode_number": 3, "covered_papers": ["a"]}
		)
	)
	conn.batch(
		[
			(
				"INSERT INTO runs (run_id, status, window_end, episode_number) "
				"VALUES ('2026-12-04', 'succeeded', %s, 4), ('2026-12-05', 'partial', NULL, NULL)",
				(T2,),
			),
			(
				"INSERT INTO papers (arxiv_id, title) VALUES ('b', 'B'), ('c', 'C')",
				(),
			),
			(
				"INSERT INTO run_papers (run_id, arxiv_id, role) VALUES "
				"('2026-12-04', 'b', 'featured'), ('2026-12-04', 'c', 'shortlisted')",
				(),
			),
		]
	)
	s = DatabaseState(conn)
	h = state.history_from_file(sf)
	merge_into(s, window=h["window"], next_episode=h["next_episode"], covered=h["covered"])
	h = state.history_from_catalogue(conn)
	merge_into(s, window=h["window"], next_episode=h["next_episode"], covered=h["covered"])
	assert s.last_successful_run() == T2
	assert s.episode_number() == 5, "one past the highest episode stamped"
	assert s.covered_papers() == {"a", "b"}
