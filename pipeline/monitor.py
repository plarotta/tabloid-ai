"""Run monitoring: a progress log while a run works, and a snapshot of it after.

Two halves, kept apart on purpose:

  - `ProgressLog` appends one line per stage event to `runs/<id>/progress.jsonl`
    as the runner moves (planned, started, done, failed, stopped). Append-only
    for the same reason as `calls.jsonl`: a run that dies mid-stage still leaves
    an accurate trail up to the moment it died. Writing it must never stop a
    run, so every write swallows its own I/O errors.

  - `snapshot()` reads that log, `calls.jsonl` and the config's cost targets and
    returns one run row and one row per stage - the shape the run dashboard
    stores. `pipeline monitor` prints it or writes it as one JSON file per row,
    which is how a run's state reaches the dashboard: whoever drives the run
    publishes those files after each stage or at the end.

Status is read from the log, never guessed from timestamps alone. A stage whose
last event is `start` in an invocation that later logged `stopped` is reported
`interrupted`; one with no end at all is `running`, and the dashboard flags it
stale when nothing has been heard for a while, since a killed process cannot
say it died.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .paths import STAGE_ORDER, RunPaths, write_json

PROGRESS_FILE = "progress.jsonl"


def _now() -> str:
	return datetime.now(UTC).isoformat()


class ProgressLog:
	"""Appends stage events for one `pipeline run` invocation."""

	def __init__(self, paths: RunPaths) -> None:
		self.path = paths.root / PROGRESS_FILE
		self.invocation = uuid.uuid4().hex[:12]

	def _write(self, event: str, **fields: Any) -> None:
		row = {"ts": _now(), "invocation": self.invocation, "event": event, **fields}
		try:
			self.path.parent.mkdir(parents=True, exist_ok=True)
			with self.path.open("a", encoding="utf-8") as fh:
				fh.write(json.dumps(row, default=str) + "\n")
		except OSError:
			# Monitoring is a convenience. A full disk or a read-only mount must
			# not be what fails an episode.
			pass

	def plan(self, stages: list[str], paper: str | None = None) -> None:
		from .version import pipeline_version

		v = pipeline_version()
		self._write(
			"plan",
			stages=stages,
			paper=paper,
			pid=os.getpid(),
			pipeline_version=v["version"],
			git_commit=v["commit"],
		)

	def start(self, stage: str) -> None:
		self._write("start", stage=stage)

	def done(self, stage: str) -> None:
		self._write("done", stage=stage)

	def failed(self, stage: str, message: str, reason: str = "error") -> None:
		self._write("failed", stage=stage, message=message[:500], reason=reason)

	def finished(self) -> None:
		self._write("finished")

	def stopped(self, reason: str, message: str = "") -> None:
		self._write("stopped", reason=reason, message=message[:500])


def _read_lines(path: Path) -> list[dict]:
	if not path.exists():
		return []
	rows = []
	for line in path.read_text(encoding="utf-8").splitlines():
		line = line.strip()
		if not line:
			continue
		try:
			row = json.loads(line)
		except json.JSONDecodeError:
			# A half-written last line from a killed process; the rest stands.
			continue
		if isinstance(row, dict):
			rows.append(row)
	return rows


def _seconds(start: str | None, end: str | None) -> float | None:
	if not start or not end:
		return None
	try:
		return round(
			(datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 1
		)
	except ValueError:
		return None


def _has_artifacts(paths: RunPaths, stage: str) -> bool:
	"""A stage directory with files in it, for runs older than the progress log."""
	d = paths.root / stage
	return d.is_dir() and any(d.iterdir())


def snapshot(
	run_id: str,
	runs_dir: Path | None = None,
	stage_targets: dict[str, float] | None = None,
	ceiling_usd: float | None = None,
) -> dict[str, Any]:
	"""One run row and its stage rows, as the dashboard stores them."""
	paths = RunPaths(run_id, runs_dir)
	events = _read_lines(paths.root / PROGRESS_FILE)
	calls = _read_lines(paths.root / "calls.jsonl")
	targets = stage_targets or {}

	ended_invocations = {
		e["invocation"]: e for e in events if e.get("event") in ("finished", "stopped")
	}
	plans = [e for e in events if e.get("event") == "plan"]
	latest_plan = plans[-1] if plans else None
	latest_planned = set(latest_plan.get("stages", [])) if latest_plan else set()

	cost: dict[str, float] = {}
	ncalls: dict[str, int] = {}
	unpriced = 0
	for c in calls:
		s = str(c.get("stage", ""))
		cost[s] = cost.get(s, 0.0) + float(c.get("cost_usd") or 0.0)
		ncalls[s] = ncalls.get(s, 0) + 1
		unpriced += 1 if c.get("unpriced") else 0

	stage_rows = []
	current = None
	for order, stage in enumerate(STAGE_ORDER, start=1):
		mine = [e for e in events if e.get("stage") == stage]
		starts = [e for e in mine if e.get("event") == "start"]
		last = mine[-1] if mine else None
		row: dict[str, Any] = {
			"run_id": run_id,
			"stage": stage,
			"order": order,
			"status": "pending",
			"started_at": None,
			"finished_at": None,
			"seconds": None,
			"attempts": len(starts),
			"cost_usd": round(cost.get(stage, 0.0), 4),
			"target_usd": targets.get(stage),
			"calls": ncalls.get(stage, 0),
			"message": "",
		}
		if last is not None:
			row["started_at"] = starts[-1]["ts"] if starts else None
			kind = last.get("event")
			if kind == "done":
				row["status"] = "done"
				row["finished_at"] = last["ts"]
			elif kind == "failed":
				row["status"] = "budget" if last.get("reason") == "budget" else "failed"
				row["finished_at"] = last["ts"]
				row["message"] = last.get("message", "")
			elif kind == "start":
				end = ended_invocations.get(last.get("invocation"))
				if end is not None:
					row["status"] = "interrupted"
					row["finished_at"] = end["ts"]
					row["message"] = end.get("message", "") or end.get("reason", "")
				else:
					row["status"] = "running"
					current = stage
			row["seconds"] = _seconds(row["started_at"], row["finished_at"] or _now())
		elif _has_artifacts(paths, stage) and stage not in latest_planned:
			# Produced by an earlier invocation that predates the log.
			row["status"] = "cached"
		elif latest_plan is not None and stage not in latest_planned:
			row["status"] = "skipped"
		stage_rows.append(row)

	# Calls billed to a name outside STAGE_ORDER (a demo, a helper) still count.
	total = round(sum(cost.values()), 4)
	stamps = [e["ts"] for e in events if e.get("ts")] + [
		str(c["timestamp"]) for c in calls if c.get("timestamp")
	]
	last_end = next(
		(e for e in reversed(events) if e.get("event") in ("finished", "stopped", "plan")), None
	)
	if current is not None:
		status = "running"
	elif not events:
		# A run older than the progress log. Its packaged output is the only
		# evidence it finished; anything it never produced was not run.
		packaged = any(r["stage"] == "package" and r["status"] == "cached" for r in stage_rows)
		status = "done" if packaged else "unknown"
		if packaged:
			for r in stage_rows:
				if r["status"] == "pending":
					r["status"] = "skipped"
	elif last_end is None or last_end.get("event") == "plan":
		# A plan with nothing after it: the process is between stages or died
		# before its first one.
		status = "running"
	elif last_end.get("event") == "finished":
		status = "done"
	elif last_end.get("reason") in ("budget", "interrupted"):
		status = last_end["reason"]
	else:
		status = "failed"

	failed = next((r for r in stage_rows if r["status"] in ("failed", "budget")), None)
	run_row = {
		"run_id": run_id,
		"status": status,
		"current_stage": current or "",
		"started_at": events[0]["ts"] if events else (min(stamps) if stamps else None),
		"updated_at": max(stamps) if stamps else None,
		"total_usd": total,
		"ceiling_usd": ceiling_usd,
		"calls": len(calls),
		"unpriced_calls": unpriced,
		"stages_done": sum(1 for r in stage_rows if r["status"] in ("done", "cached")),
		"stages_total": len(STAGE_ORDER),
		"invocations": len(plans),
		"message": (
			(failed or {}).get("message", "") or (last_end or {}).get("message", "")
			if status in ("failed", "budget", "interrupted")
			else ""
		),
	}
	return {"run": run_row, "stages": stage_rows}


def write_rows(snap: dict[str, Any], out_dir: Path) -> list[dict[str, str]]:
	"""Write each row as its own JSON file, laid out by dashboard collection.

	Returns the list of `{collection, doc_id, file_path}` a publisher writes in
	one batch: `data/pipeline/runs/<run_id>` and `data/pipeline/stages/<run_id>__<stage>`.
	"""
	run = snap["run"]
	plan = []
	path = out_dir / "runs" / f"{run['run_id']}.json"
	write_json(path, run)
	plan.append(
		{"collection": "data/pipeline/runs", "doc_id": run["run_id"], "file_path": str(path)}
	)
	for row in snap["stages"]:
		doc_id = f"{row['run_id']}__{row['stage']}"
		path = out_dir / "stages" / f"{doc_id}.json"
		write_json(path, row)
		plan.append(
			{"collection": "data/pipeline/stages", "doc_id": doc_id, "file_path": str(path)}
		)
	write_json(out_dir / "writes.json", plan)
	return plan
