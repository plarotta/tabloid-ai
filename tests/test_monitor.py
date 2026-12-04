"""Run monitoring: the progress log and the dashboard snapshot built from it."""

from __future__ import annotations

import json

from pipeline.monitor import ProgressLog, snapshot, write_rows
from pipeline.paths import STAGE_ORDER, RunPaths


def _calls(paths: RunPaths, rows: list[dict]) -> None:
	paths.root.mkdir(parents=True, exist_ok=True)
	with (paths.root / "calls.jsonl").open("w") as fh:
		for r in rows:
			fh.write(json.dumps(r) + "\n")


def _call(stage: str, cost: float, unpriced: bool = False) -> dict:
	return {
		"timestamp": "2026-12-04T10:00:00+00:00",
		"stage": stage,
		"provider": "anthropic",
		"model": "m",
		"kind": "text",
		"input_units": 10,
		"output_units": 5,
		"cost_usd": cost,
		"unpriced": unpriced,
	}


def _by_stage(snap: dict) -> dict[str, dict]:
	return {r["stage"]: r for r in snap["stages"]}


def test_empty_run_is_unknown(tmp_path):
	(tmp_path / "r1").mkdir()
	snap = snapshot("r1", runs_dir=tmp_path)
	assert snap["run"]["status"] == "unknown"
	assert [r["stage"] for r in snap["stages"]] == STAGE_ORDER
	assert all(r["status"] == "pending" for r in snap["stages"])


def test_running_stage_and_costs(tmp_path):
	paths = RunPaths("r1", tmp_path)
	log = ProgressLog(paths)
	log.plan(["fetch", "shortlist", "enrich"])
	log.start("fetch")
	log.done("fetch")
	log.start("shortlist")
	_calls(paths, [_call("shortlist", 0.25), _call("shortlist", 0.5, unpriced=True)])

	snap = snapshot("r1", runs_dir=tmp_path, stage_targets={"shortlist": 1.0}, ceiling_usd=4.0)
	run, stages = snap["run"], _by_stage(snap)
	assert run["status"] == "running"
	assert run["current_stage"] == "shortlist"
	assert run["total_usd"] == 0.75
	assert run["ceiling_usd"] == 4.0
	assert run["calls"] == 2 and run["unpriced_calls"] == 1
	assert run["stages_done"] == 1
	assert stages["fetch"]["status"] == "done"
	assert stages["shortlist"]["status"] == "running"
	assert stages["shortlist"]["cost_usd"] == 0.75
	assert stages["shortlist"]["target_usd"] == 1.0
	assert stages["enrich"]["status"] == "pending"
	# Not in the plan, so not waiting on anything.
	assert stages["upload"]["status"] == "skipped"


def test_failed_stage_carries_its_message(tmp_path):
	paths = RunPaths("r1", tmp_path)
	log = ProgressLog(paths)
	log.plan(["fetch", "shortlist"])
	log.start("fetch")
	log.failed("fetch", "arXiv returned 503")
	log.stopped("failed", "arXiv returned 503")

	snap = snapshot("r1", runs_dir=tmp_path)
	assert snap["run"]["status"] == "failed"
	assert snap["run"]["message"] == "arXiv returned 503"
	assert _by_stage(snap)["fetch"]["status"] == "failed"
	assert _by_stage(snap)["shortlist"]["status"] == "pending"


def test_budget_stop(tmp_path):
	log = ProgressLog(RunPaths("r1", tmp_path))
	log.plan(["shortlist"])
	log.start("shortlist")
	log.failed("shortlist", "over ceiling", reason="budget")
	log.stopped("budget", "over ceiling")
	snap = snapshot("r1", runs_dir=tmp_path)
	assert snap["run"]["status"] == "budget"
	assert _by_stage(snap)["shortlist"]["status"] == "budget"


def test_interrupted_invocation_then_resume(tmp_path):
	"""A Ctrl-C mid-stage, then `--from` that stage: the newer attempt wins."""
	paths = RunPaths("r1", tmp_path)
	first = ProgressLog(paths)
	first.plan(["fetch", "shortlist"])
	first.start("fetch")
	first.done("fetch")
	first.start("shortlist")
	first.stopped("interrupted", "Interrupted during shortlist")

	snap = snapshot("r1", runs_dir=tmp_path)
	assert snap["run"]["status"] == "interrupted"
	assert _by_stage(snap)["shortlist"]["status"] == "interrupted"

	second = ProgressLog(paths)
	second.plan(["shortlist"])
	second.start("shortlist")
	second.done("shortlist")
	second.finished()

	snap = snapshot("r1", runs_dir=tmp_path)
	stages = _by_stage(snap)
	assert snap["run"]["status"] == "done"
	assert snap["run"]["invocations"] == 2
	assert stages["shortlist"]["status"] == "done"
	assert stages["shortlist"]["attempts"] == 2
	# Ran in the first invocation, not planned in the second: still done.
	assert stages["fetch"]["status"] == "done"


def test_stage_dirs_from_before_the_log_count_as_cached(tmp_path):
	paths = RunPaths("r1", tmp_path)
	(paths.stage_dir("fetch") / "papers.jsonl").write_text("{}\n")
	log = ProgressLog(paths)
	log.plan(["shortlist"])
	log.start("shortlist")
	snap = snapshot("r1", runs_dir=tmp_path)
	assert _by_stage(snap)["fetch"]["status"] == "cached"
	assert snap["run"]["stages_done"] == 1


def test_torn_last_line_is_ignored(tmp_path):
	paths = RunPaths("r1", tmp_path)
	log = ProgressLog(paths)
	log.plan(["fetch"])
	log.start("fetch")
	with (paths.root / "progress.jsonl").open("a") as fh:
		fh.write('{"ts": "2026-12')
	assert snapshot("r1", runs_dir=tmp_path)["run"]["status"] == "running"


def test_write_rows_lays_out_dashboard_documents(tmp_path):
	log = ProgressLog(RunPaths("2026-12-04", tmp_path))
	log.plan(["fetch"])
	log.start("fetch")
	log.done("fetch")
	log.finished()
	out = tmp_path / "out"
	plan = write_rows(snapshot("2026-12-04", runs_dir=tmp_path), out)

	assert plan[0] == {
		"collection": "data/pipeline/runs",
		"doc_id": "2026-12-04",
		"file_path": str(out / "runs" / "2026-12-04.json"),
	}
	assert len(plan) == 1 + len(STAGE_ORDER)
	assert plan[1]["collection"] == "data/pipeline/stages"
	assert plan[1]["doc_id"] == "2026-12-04__fetch"
	assert json.loads((out / "writes.json").read_text()) == plan
	assert json.loads((out / "runs" / "2026-12-04.json").read_text())["status"] == "done"


def test_run_command_logs_progress_and_a_failure(ctx, monkeypatch):
	"""`pipeline run` itself writes the log the snapshot reads."""
	from typer.testing import CliRunner

	from pipeline import cli
	from pipeline.stage import StageError

	class Ok:
		def __init__(self, context):
			pass

		def run(self):
			pass

	class Broken(Ok):
		def run(self):
			raise StageError("no papers in window")

	monkeypatch.setattr(cli, "_build_context", lambda *a: ctx)
	monkeypatch.setattr(cli, "STAGES", {"fetch": Ok, "shortlist": Broken})
	result = CliRunner().invoke(cli.app, ["run", "--through", "shortlist"])
	assert result.exit_code == 1

	snap = snapshot(ctx.paths.run_id, runs_dir=ctx.paths.root.parent)
	stages = _by_stage(snap)
	assert snap["run"]["status"] == "failed"
	assert snap["run"]["message"] == "no papers in window"
	assert stages["fetch"]["status"] == "done"
	assert stages["shortlist"]["status"] == "failed"


def test_a_packaged_run_from_before_the_log_reads_as_done(tmp_path):
	paths = RunPaths("r1", tmp_path)
	for stage in ("fetch", "package"):
		(paths.stage_dir(stage) / "x.json").write_text("{}")
	snap = snapshot("r1", runs_dir=tmp_path)
	assert snap["run"]["status"] == "done"
	assert _by_stage(snap)["package"]["status"] == "cached"
	assert _by_stage(snap)["upload"]["status"] == "skipped"
