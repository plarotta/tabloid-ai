"""Run storage: the R2 archive and the Postgres catalogue (D53).

The archive half runs against moto's in-memory S3. The database half needs a
real Postgres and skips without one: set TABLOID_TEST_DATABASE_URL (CI starts
a service container for it).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pipeline.config import Config
from pipeline.paths import RunPaths, write_json
from pipeline.storage import RunStorage, db
from pipeline.storage.blobs import BlobStore, iter_run_files

RUN_ID = "2026-12-04"
EXCLUDE = ["render/_work/*", "render/*.mp4", "enrich/*/_work/*", "*.tmp"]


def _paper(aid: str, title: str) -> dict:
	return {
		"arxiv_id": aid,
		"title": title,
		"abstract": "An abstract.",
		"authors": ["A. Author"],
		"categories": ["cs.LG"],
		"primary_category": "cs.LG",
		"submitted": "2026-12-01T18:31:19Z",
		"updated": "2026-12-01T18:31:19Z",
		"pdf_url": f"https://arxiv.org/pdf/{aid}",
	}


def _score(aid: str, n: float) -> dict:
	return {"arxiv_id": aid, "novelty": n, "interest": n, "visual_potential": n, "rationale": "r"}


@pytest.fixture
def run(tmp_path: Path) -> RunPaths:
	"""A small run directory with the files the catalogue reads."""
	paths = RunPaths(RUN_ID, runs_dir=tmp_path / "runs")
	r = paths.root
	ids = ["2612.00001", "2612.00002", "2612.00003", "2612.00004"]
	write_json(
		r / "fetch" / "window.json",
		{"start": "2026-11-30T18:28:01+00:00", "end": "2026-12-03T18:59:57+00:00", "papers": 2186},
	)
	(r / "fetch" / "papers.jsonl").write_text("{}\n")
	write_json(
		r / "shortlist" / "shortlist.json",
		{
			"generated_at": "2026-12-04T18:38:40Z",
			"total_candidates": 2186,
			"shortlist": [
				{"paper": _paper(a, f"Paper {i}"), "score": _score(a, 9 - i)}
				for i, a in enumerate(ids)
			],
			"all_scores": [],
		},
	)
	write_json(
		r / "rank" / "rank.json",
		{
			"generated_at": "2026-12-04T18:40:00Z",
			"finalists": [
				{"arxiv_id": ids[0], "rank": 1, "justification": "j"},
				{"arxiv_id": ids[1], "rank": 2, "justification": "j"},
			],
			"substitutes": [{"arxiv_id": ids[2], "rank": 3, "justification": "j"}],
		},
	)
	write_json(
		r / "script" / "script.json",
		{"segments": [{"arxiv_id": ids[1]}, {"arxiv_id": ids[0]}], "episode": {"title": "Ep"}},
	)
	calls = [
		{
			"timestamp": "2026-12-04T18:30:00+00:00",
			"stage": stage,
			"provider": "anthropic",
			"model": "m",
			"kind": "text",
			"input_units": 1000,
			"output_units": 100,
			"cost_usd": cost,
			"unpriced": False,
		}
		for stage, cost in [("shortlist", 0.5), ("shortlist", 0.25), ("script", 1.0)]
	]
	(r / "calls.jsonl").write_text("\n".join(json.dumps(c) for c in calls) + "\n{trunc")
	events = [
		{
			"ts": "2026-12-04T18:28:00+00:00",
			"invocation": "a",
			"event": "plan",
			"stages": [],
			"pipeline_version": "v1.0.0-2-gabc1234",
			"git_commit": "abc1234def",
		},
		{"ts": "2026-12-04T18:28:01+00:00", "invocation": "a", "event": "start", "stage": "fetch"},
		{"ts": "2026-12-04T18:29:00+00:00", "invocation": "a", "event": "done", "stage": "fetch"},
		{"ts": "2026-12-04T18:29:01+00:00", "invocation": "a", "event": "start", "stage": "voice"},
		{
			"ts": "2026-12-04T18:31:00+00:00",
			"invocation": "a",
			"event": "failed",
			"stage": "voice",
			"message": "boom",
		},
		{"ts": "2026-12-04T18:31:01+00:00", "invocation": "a", "event": "stopped"},
	]
	(r / "progress.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
	write_json(
		r / "output" / "metadata.json",
		{"episode_number": 7, "title": "Episode seven", "duration_seconds": 272.5},
	)
	write_json(r / "output" / "upload.json", {"dry_run": True, "video_id": None})
	(r / "output" / "episode.mp4").write_bytes(b"\x00" * 4096)
	(r / "render").mkdir(parents=True, exist_ok=True)
	(r / "render" / "episode.mp4").write_bytes(b"\x00" * 4096)
	(r / "render" / "render.json").write_text("{}")
	(r / "render" / "_work").mkdir()
	(r / "render" / "_work" / "slide.png").write_bytes(b"png")
	return paths


# --- collect -----------------------------------------------------------------


def test_collect_reads_roles_costs_and_stage_status(run: RunPaths):
	rows = db.collect(run, stage_targets={"shortlist": 1.0}, ceiling_usd=4.0)

	assert rows.run["status"] == "failed"  # the log's last word was `stopped`
	assert rows.run["total_usd"] == 1.75
	assert rows.run["papers_fetched"] == 2186
	assert rows.run["episode_number"] == 7
	assert rows.run["video_id"] is None  # a dry-run upload is not a video
	assert len(rows.calls) == 3  # the truncated last line is dropped

	roles = {r["arxiv_id"]: (r["role"], r["rank"], r["segment_order"]) for r in rows.run_papers}
	assert roles == {
		"2612.00001": ("featured", 1, 2),
		"2612.00002": ("featured", 2, 1),
		"2612.00003": ("substitute", 3, None),
		"2612.00004": ("shortlisted", None, None),
	}

	stages = {s["stage"]: s for s in rows.stages}
	assert stages["fetch"]["status"] == "done"
	assert stages["voice"]["status"] == "failed"
	assert stages["voice"]["message"] == "boom"
	assert stages["shortlist"]["status"] == "cached"  # dir exists, no event
	assert stages["shortlist"]["cost_usd"] == 0.75
	assert stages["shortlist"]["target_usd"] == 1.0
	assert stages["extract"]["status"] == "pending"
	assert stages["upload"]["status"] == "cached"


def test_collect_marks_an_unfinished_stage_interrupted_only_when_stopped(run: RunPaths):
	log = run.root / "progress.jsonl"
	lines = log.read_text().splitlines()
	# Drop `failed` and `stopped`: the process is still going.
	log.write_text("\n".join(lines[:4]) + "\n")
	rows = db.collect(run)
	assert rows.run["status"] == "running"
	assert {s["stage"]: s["status"] for s in rows.stages}["voice"] == "running"

	log.write_text("\n".join([*lines[:4], lines[5]]) + "\n")
	rows = db.collect(run)
	assert {s["stage"]: s["status"] for s in rows.stages}["voice"] == "interrupted"


def test_collect_without_a_progress_log_falls_back_to_the_bundle(run: RunPaths):
	(run.root / "progress.jsonl").unlink()
	rows = db.collect(run)
	assert rows.run["status"] == "succeeded"  # output/metadata.json exists
	assert rows.events == []


# --- archive -----------------------------------------------------------------


@pytest.fixture
def bucket():
	moto = pytest.importorskip("moto")
	import boto3

	with moto.mock_aws():
		client = boto3.client(
			"s3",
			region_name="us-east-1",
			aws_access_key_id="test",
			aws_secret_access_key="test",
		)
		client.create_bucket(Bucket="tabloid-runs")
		yield BlobStore(client, "tabloid-runs", "runs")


def test_exclusions_drop_render_scratch_and_duplicate_mp4s(run: RunPaths):
	files = {rel for rel, _ in iter_run_files(run.root, EXCLUDE)}
	assert "output/episode.mp4" in files
	assert "render/render.json" in files
	assert "render/episode.mp4" not in files
	assert "render/_work/slide.png" not in files


def test_push_is_incremental_and_pull_restores_the_run(run: RunPaths, bucket, tmp_path):
	first = bucket.push(RUN_ID, run.root, EXCLUDE)
	assert first.uploaded and not first.skipped
	keys = set(bucket.remote_index(RUN_ID))
	assert "output/episode.mp4" in keys
	assert "render/_work/slide.png" not in keys

	second = bucket.push(RUN_ID, run.root, EXCLUDE)
	assert not second.uploaded
	assert len(second.skipped) == len(first.uploaded)

	(run.root / "output" / "metadata.json").write_text('{"episode_number": 8}')
	third = bucket.push(RUN_ID, run.root, EXCLUDE)
	assert [a.path for a in third.uploaded] == ["output/metadata.json"]

	dest = tmp_path / "restored"
	assert bucket.pull(RUN_ID, dest) == len(keys)
	assert (dest / "output" / "episode.mp4").read_bytes() == b"\x00" * 4096
	assert bucket.pull(RUN_ID, dest) == 0  # already identical
	assert bucket.pull(RUN_ID, tmp_path / "partial", ["output/"]) == 3


def _figures(run: RunPaths, aid: str) -> None:
	d = run.root / "enrich" / aid / "figures"
	d.mkdir(parents=True, exist_ok=True)
	(d / "fig01.png").write_bytes(b"png")
	(d / "fig02.jpg").write_bytes(b"jpg")
	(d / "captions.json").write_text("[]")


def test_losing_papers_figures_stay_out_of_the_archive(run: RunPaths):
	from pipeline.storage.blobs import losing_figure_excludes

	for aid in ("2612.00001", "2612.00002", "2612.00003", "2612.00004"):
		_figures(run, aid)
	files = {rel for rel, _ in iter_run_files(run.root, EXCLUDE + losing_figure_excludes(run.root))}
	# Finalists and the substitute keep their figures; the loser keeps only captions.
	for aid in ("2612.00001", "2612.00002", "2612.00003"):
		assert f"enrich/{aid}/figures/fig01.png" in files
		assert f"enrich/{aid}/figures/fig02.jpg" in files
	assert "enrich/2612.00004/figures/fig01.png" not in files
	assert "enrich/2612.00004/figures/fig02.jpg" not in files
	assert "enrich/2612.00004/figures/captions.json" in files


def test_before_rank_every_figure_is_archived(run: RunPaths):
	from pipeline.storage.blobs import losing_figure_excludes

	_figures(run, "2612.00004")
	(run.root / "rank" / "rank.json").unlink()
	assert losing_figure_excludes(run.root) == []


def test_run_storage_push_drops_losing_figures_unless_asked(run: RunPaths, bucket, config: Config):
	_figures(run, "2612.00001")
	_figures(run, "2612.00004")
	rs = RunStorage(config, run, blobs=bucket, database=False)
	rs.push()
	keys = set(bucket.remote_index(RUN_ID))
	assert "enrich/2612.00001/figures/fig01.png" in keys
	assert "enrich/2612.00004/figures/fig01.png" not in keys

	config.storage.archive_losing_figures = True
	RunStorage(config, run, blobs=bucket, database=False).push()
	assert "enrich/2612.00004/figures/fig01.png" in set(bucket.remote_index(RUN_ID))


def test_collect_records_the_code_version_from_the_plan_event(run: RunPaths):
	r = db.collect(run).run
	assert r["pipeline_version"] == "v1.0.0-2-gabc1234"
	assert r["git_commit"] == "abc1234def"


# --- RunStorage ----------------------------------------------------------------


def test_storage_without_credentials_is_a_quiet_no_op(run: RunPaths, config: Config, caplog):
	storage = RunStorage(config, run, archive=True, database=True)
	rep = storage.sync(status="succeeded")
	assert (rep.archive, rep.database) == ("skipped", "skipped")
	# A second call in the same invocation does not warn again.
	n = len(caplog.records)
	storage.record(status="running")
	assert len(caplog.records) == n


def test_storage_switched_off_touches_nothing(run: RunPaths, config: Config):
	storage = RunStorage(config, run, archive=False, database=False)
	rep = storage.sync()
	assert (rep.archive, rep.database) == ("off", "off")


def test_a_broken_bucket_does_not_raise(run: RunPaths, config: Config):
	class Broken:
		bucket = "b"

		def key(self, run_id, rel):
			return rel

		def push(self, *a, **k):
			raise ConnectionError("no route")

	storage = RunStorage(config, run, archive=True, database=False, blobs=Broken())
	assert storage.sync().archive == "error"


# --- database ----------------------------------------------------------------

PG_URL = os.environ.get("TABLOID_TEST_DATABASE_URL")
needs_pg = pytest.mark.skipif(not PG_URL, reason="set TABLOID_TEST_DATABASE_URL")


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
	db.migrate(c)  # idempotent
	yield c
	c.close()


@needs_pg
def test_write_replaces_a_run_rather_than_appending(run: RunPaths, conn):
	db.write(conn, db.collect(run, ceiling_usd=4.0))
	db.write(conn, db.collect(run, ceiling_usd=4.0))
	count = lambda t: conn.query(f"SELECT count(*) FROM {t}")[0][0]  # noqa: E731
	assert count("runs") == 1
	assert count("calls") == 3
	assert count("run_stages") == 10
	assert count("run_papers") == 4
	assert count("stage_events") == 6

	row = conn.query(
		"SELECT status, total_usd, featured_titles FROM run_summary WHERE run_id = %s",
		(RUN_ID,),
	)[0]
	assert row[0] == "failed"
	assert float(row[1]) == 1.75
	assert row[2] == ["Paper 1", "Paper 0"]  # play order, not rank order


@needs_pg
def test_archive_then_database_only_sync_keeps_the_file_list(run: RunPaths, bucket, conn, config):
	storage = RunStorage(config, run, archive=True, database=True, blobs=bucket, conn=conn)
	rep = storage.sync(status="succeeded")
	assert (rep.archive, rep.database) == ("ok", "ok")
	uri, size = conn.query("SELECT archive_uri, archived_bytes FROM runs")[0]
	assert uri == f"s3://tabloid-runs/runs/{RUN_ID}/"
	n = conn.query("SELECT count(*) FROM artifacts")[0][0]
	assert n > 0 and size > 0

	# A per-stage record during the next run must not wipe the archive's rows.
	assert storage.record(status="running", last_stage="script") == "ok"
	assert conn.query("SELECT count(*) FROM artifacts")[0][0] == n
	assert conn.query("SELECT archive_uri FROM runs")[0][0] == uri
	assert conn.query("SELECT status, last_stage FROM runs")[0] == ("running", "script")


# --- Neon over HTTPS -----------------------------------------------------------


def test_neon_http_sends_one_batch_with_numbered_params_and_text_values(run: RunPaths):
	import httpx

	seen = []

	def handler(request: httpx.Request) -> httpx.Response:
		seen.append(request)
		return httpx.Response(200, json={"results": []})

	client = httpx.Client(transport=httpx.MockTransport(handler))
	url = "postgresql://u:p@ep-x-1.c-2.us-east-1.aws.neon.tech/neondb?sslmode=require"
	conn = db.NeonHttpDB(url, client=client)
	db.write(conn, db.collect(run))

	assert len(seen) == 1  # the whole run in one transaction
	req = seen[0]
	assert str(req.url) == "https://ep-x-1.c-2.us-east-1.aws.neon.tech/sql"
	assert req.headers["Neon-Connection-String"] == url
	assert req.headers["Neon-Batch-Isolation-Level"]
	body = json.loads(req.content)
	first = body["queries"][0]
	assert "%s" not in first["query"] and "$1" in first["query"]
	assert first["params"][0] == RUN_ID
	papers = next(q for q in body["queries"] if q["query"].startswith("INSERT INTO papers"))
	assert '{"A. Author"}' in papers["params"]  # text[] as an array literal
	assert all(p is None or isinstance(p, str) for q in body["queries"] for p in q["params"])


def test_schema_splits_into_single_statements():
	stmts = [s for s, _ in db.schema_statements()]
	assert len(stmts) >= 10
	assert all(";" not in s.rstrip(";") or "CREATE" in s for s in stmts)
	assert any(s.startswith("CREATE OR REPLACE VIEW run_summary") for s in stmts)


def test_an_unreachable_neon_host_falls_back_to_https(monkeypatch):
	pytest.importorskip("psycopg")
	monkeypatch.delenv("TABLOID_DB_TRANSPORT", raising=False)
	url = "postgresql://u:p@ep-nowhere.invalid.neon.tech/db?connect_timeout=1"
	conn = db.connect(url)
	assert conn.kind == "neon-http"
	conn.close()


def test_live_records_at_start_and_on_a_heartbeat_then_stops(run: RunPaths, config: Config):
	import time

	seen: list[tuple[str | None, str | None]] = []

	class Spy(RunStorage):
		def conn(self):
			return object()

		def _record(self, *, status, message, last_stage, push):
			seen.append((status, last_stage))
			return "ok"

	config = config.model_copy(
		update={"storage": config.storage.model_copy(update={"live_interval_s": 0.05})}
	)
	storage = Spy(config, run, archive=False, database=True)
	with storage.live("render"):
		time.sleep(0.18)
	after = len(seen)
	time.sleep(0.12)
	assert seen[0] == ("running", "render")
	assert after >= 3  # the start, then at least two beats
	assert len(seen) == after  # the heartbeat ended with the stage


def test_live_is_a_no_op_without_a_database(run: RunPaths, config: Config):
	storage = RunStorage(config, run, archive=False, database=False)
	with storage.live("render"):
		pass
