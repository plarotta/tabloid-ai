"""The run catalogue in Postgres.

`collect()` reads a run directory into plain rows; `write()` replaces that
run's rows in one transaction. Keeping the two apart means the row-building is
tested without a database, and the database half is a dumb upsert.

A run's rows are always replaced whole rather than patched, because the run
directory is the source of truth: a `--from script` re-run rewrites half the
artifacts, and the catalogue should match what is on disk afterwards, not
accumulate both versions.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from importlib import resources
from typing import Any

from ..paths import STAGE_ORDER, RunPaths, read_json
from .blobs import Artifact, StorageNotConfigured

PROGRESS_FILE = "progress.jsonl"


def _ts(value: Any) -> datetime | None:
	if not value:
		return None
	try:
		return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
	except ValueError:
		return None


def _read(path) -> Any:
	try:
		return read_json(path) if path.exists() else None
	except (OSError, json.JSONDecodeError):
		return None


def _read_lines(path) -> list[dict]:
	if not path.exists():
		return []
	rows = []
	for line in path.read_text(encoding="utf-8").splitlines():
		line = line.strip()
		if not line:
			continue
		try:
			rows.append(json.loads(line))
		except json.JSONDecodeError:
			# A half-written last line from a killed run.
			continue
	return rows


@dataclass
class RunRows:
	run: dict[str, Any]
	stages: list[dict[str, Any]] = field(default_factory=list)
	calls: list[dict[str, Any]] = field(default_factory=list)
	papers: list[dict[str, Any]] = field(default_factory=list)
	run_papers: list[dict[str, Any]] = field(default_factory=list)
	events: list[dict[str, Any]] = field(default_factory=list)
	artifacts: list[dict[str, Any]] | None = None  # None = leave as they are


def _stage_status(paths: RunPaths, events: list[dict]) -> dict[str, dict[str, Any]]:
	"""Per-stage status from progress.jsonl, falling back to what is on disk.

	The log is written by the runner (PR #6). Runs from before it have none, and
	a stage with an output directory is then reported `cached`: it ran, but when
	and how it ended was not recorded.
	"""
	out: dict[str, dict[str, Any]] = {}
	stopped_invocations = {e.get("invocation") for e in events if e.get("event") == "stopped"}
	for e in events:
		stage = e.get("stage")
		if not stage:
			continue
		row = out.setdefault(stage, {})
		kind = e.get("event")
		if kind == "start":
			row.update(status="running", started_at=_ts(e.get("ts")), finished_at=None)
			row["_inv"] = e.get("invocation")
			row.pop("message", None)
		elif kind == "done":
			row.update(status="done", finished_at=_ts(e.get("ts")))
		elif kind == "failed":
			row.update(status="failed", finished_at=_ts(e.get("ts")), message=e.get("message"))
	for row in out.values():
		if row.get("status") == "running" and row.get("_inv") in stopped_invocations:
			row["status"] = "interrupted"
		row.pop("_inv", None)
	for stage in STAGE_ORDER:
		if stage in out:
			continue
		d = paths.output_dir if stage in ("package", "upload") else paths.root / stage
		if stage == "upload":
			present = paths.upload_json.exists()
		else:
			present = d.is_dir() and any(d.iterdir())
		out[stage] = {"status": "cached" if present else "pending"}
	return out


def collect(
	paths: RunPaths,
	*,
	status: str | None = None,
	message: str | None = None,
	last_stage: str | None = None,
	stage_targets: dict[str, float] | None = None,
	ceiling_usd: float | None = None,
	archive_uri: str | None = None,
	artifacts: list[Artifact] | None = None,
) -> RunRows:
	"""Everything the catalogue holds for one run, read from its directory."""
	root = paths.root
	run_id = paths.run_id
	stage_targets = stage_targets or {}

	# --- calls -------------------------------------------------------------
	calls = []
	for i, c in enumerate(_read_lines(root / "calls.jsonl")):
		try:
			calls.append(
				{
					"run_id": run_id,
					"seq": i,
					"ts": _ts(c["timestamp"]),
					"stage": c["stage"],
					"provider": c["provider"],
					"model": c["model"],
					"kind": c.get("kind", "text"),
					"input_units": int(c.get("input_units", 0)),
					"output_units": int(c.get("output_units", 0)),
					"cost_usd": float(c.get("cost_usd", 0.0)),
					"unpriced": bool(c.get("unpriced", False)),
				}
			)
		except (KeyError, TypeError, ValueError):
			continue

	# --- stages ------------------------------------------------------------
	raw_events = _read_lines(root / PROGRESS_FILE)
	events = [
		{
			"run_id": run_id,
			"seq": i,
			"ts": _ts(e.get("ts")),
			"invocation": e.get("invocation"),
			"event": e.get("event", ""),
			"stage": e.get("stage"),
			"payload": json.dumps(
				{k: v for k, v in e.items() if k not in ("ts", "invocation", "event", "stage")},
				default=str,
			),
		}
		for i, e in enumerate(raw_events)
		if _ts(e.get("ts")) is not None
	]
	by_stage = _stage_status(paths, raw_events)
	stages = []
	for pos, stage in enumerate(STAGE_ORDER):
		mine = [c for c in calls if c["stage"] == stage]
		row = by_stage[stage]
		stages.append(
			{
				"run_id": run_id,
				"stage": stage,
				"position": pos,
				"status": row["status"],
				"started_at": row.get("started_at"),
				"finished_at": row.get("finished_at"),
				"calls": len(mine),
				"cost_usd": round(sum(c["cost_usd"] for c in mine), 6),
				"target_usd": stage_targets.get(stage),
				"message": row.get("message"),
			}
		)

	# --- papers ------------------------------------------------------------
	papers: dict[str, dict] = {}
	run_papers: dict[str, dict] = {}
	shortlist = _read(root / "shortlist" / "shortlist.json") or {}
	for entry in shortlist.get("shortlist", []):
		p, s = entry.get("paper", {}), entry.get("score", {})
		aid = p.get("arxiv_id")
		if not aid:
			continue
		papers[aid] = {
			"arxiv_id": aid,
			"title": p.get("title", ""),
			"authors": p.get("authors", []),
			"categories": p.get("categories", []),
			"primary_category": p.get("primary_category"),
			"submitted": _ts(p.get("submitted")),
			"abstract": p.get("abstract"),
			"pdf_url": p.get("pdf_url"),
		}
		nov, intr, vis = (s.get(k) for k in ("novelty", "interest", "visual_potential"))
		overall = 0.4 * nov + 0.4 * intr + 0.2 * vis if None not in (nov, intr, vis) else None
		run_papers[aid] = {
			"run_id": run_id,
			"arxiv_id": aid,
			"role": "shortlisted",
			"shortlist_score": round(overall, 2) if overall is not None else None,
			"novelty": nov,
			"interest": intr,
			"visual_potential": vis,
			"rationale": s.get("rationale"),
			"rank": None,
			"segment_order": None,
		}
	rank = _read(root / "rank" / "rank.json") or {}
	for role, key in (("substitute", "substitutes"), ("finalist", "finalists")):
		for r in rank.get(key, []):
			rp = run_papers.get(r.get("arxiv_id"))
			if rp is not None:
				rp.update(role=role, rank=r.get("rank"))
	script = _read(root / "script" / "script.json") or {}
	for i, seg in enumerate(script.get("segments", []), start=1):
		rp = run_papers.get(seg.get("arxiv_id"))
		if rp is not None:
			rp.update(role="featured", segment_order=i)

	# --- run ---------------------------------------------------------------
	window = _read(paths.root / "fetch" / "window.json") or {}
	meta = _read(paths.root / "output" / "metadata.json") or {}
	upload = _read(paths.root / "output" / "upload.json") or {}
	live_upload = upload if upload and not upload.get("dry_run", True) else {}
	starts = [e["ts"] for e in events if e["event"] == "plan"]
	ends = [e["ts"] for e in events if e["event"] in ("finished", "stopped")]
	if status is None:
		status = _status_from_log(raw_events) or ("succeeded" if meta else "partial")
	if last_stage is None:
		ran = [s["stage"] for s in stages if s["status"] not in ("pending",)]
		last_stage = ran[-1] if ran else None
	total = round(sum(c["cost_usd"] for c in calls), 4)
	run = {
		"run_id": run_id,
		"status": status,
		"last_stage": last_stage,
		"message": message,
		"window_start": _ts(window.get("start")),
		"window_end": _ts(window.get("end")),
		"papers_fetched": window.get("papers"),
		"total_usd": total,
		"ceiling_usd": ceiling_usd,
		"unpriced_calls": sum(1 for c in calls if c["unpriced"]),
		"episode_number": meta.get("episode_number"),
		"title": meta.get("title") or (script.get("episode") or {}).get("title") or None,
		"duration_seconds": meta.get("duration_seconds"),
		"video_id": live_upload.get("video_id"),
		"video_url": live_upload.get("video_url"),
		"publish_at": _ts(live_upload.get("publish_at")),
		"archive_uri": archive_uri,
		"archived_bytes": sum(a.bytes for a in artifacts) if artifacts is not None else None,
		"started_at": min(starts) if starts else None,
		"finished_at": max(ends) if ends and status != "running" else None,
	}
	art_rows = None
	if artifacts is not None:
		art_rows = [
			{
				"run_id": run_id,
				"path": a.path,
				"key": a.key,
				"bytes": a.bytes,
				"md5": a.md5,
				"content_type": a.content_type,
				"uploaded_at": a.uploaded_at,
			}
			for a in artifacts
		]
	return RunRows(
		run=run,
		stages=stages,
		calls=calls,
		papers=list(papers.values()),
		run_papers=list(run_papers.values()),
		events=events,
		artifacts=art_rows,
	)


def _status_from_log(events: list[dict]) -> str | None:
	"""The latest invocation's outcome, from progress.jsonl."""
	for e in reversed(events):
		kind = e.get("event")
		if kind == "finished":
			return "succeeded"
		if kind == "stopped":
			reason = e.get("reason") or "failed"
			return reason if reason in ("budget", "interrupted") else "failed"
		if kind == "plan":
			return "running"
	return None


# --- database --------------------------------------------------------------


def connect(url: str | None = None):
	url = url or os.environ.get("DATABASE_URL")
	if not url:
		raise StorageNotConfigured("the run database needs DATABASE_URL")
	try:
		import psycopg
	except ImportError as e:
		raise StorageNotConfigured(
			"the run database needs psycopg: uv pip install -e '.[storage]'"
		) from e
	# Neon wakes a scaled-to-zero compute on connect, which takes a second or
	# two; the timeout is for a host that is not there at all.
	return psycopg.connect(
		url, connect_timeout=20, application_name="tabloid-pipeline", autocommit=True
	)


def migrate(conn) -> None:
	sql = resources.files("pipeline.storage").joinpath("schema.sql").read_text(encoding="utf-8")
	with conn.transaction():
		conn.execute(sql)


def _upsert(conn, table: str, rows: list[dict], key: tuple[str, ...]) -> None:
	if not rows:
		return
	cols = list(rows[0])
	updates = [c for c in cols if c not in key]
	set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in updates) or None
	sql = (
		f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)}) "
		f"ON CONFLICT ({', '.join(key)}) "
		+ (f"DO UPDATE SET {set_clause}" if set_clause else "DO NOTHING")
	)
	with conn.cursor() as cur:
		cur.executemany(sql, [tuple(r[c] for c in cols) for r in rows])


def write(conn, rows: RunRows) -> None:
	"""Replace one run's rows. One transaction: a reader never sees half."""
	run_id = rows.run["run_id"]
	run = dict(rows.run)
	with conn.transaction():
		existing = conn.execute(
			"SELECT archive_uri, archived_bytes FROM runs WHERE run_id = %s", (run_id,)
		).fetchone()
		# A database-only sync must not blank out what the last archive push
		# recorded.
		if existing and rows.artifacts is None:
			run["archive_uri"] = run["archive_uri"] or existing[0]
			run["archived_bytes"] = existing[1]
		cols = list(run)
		conn.execute(
			f"INSERT INTO runs ({', '.join(cols)}, updated_at) "
			f"VALUES ({', '.join('%s' for _ in cols)}, now()) "
			f"ON CONFLICT (run_id) DO UPDATE SET "
			+ ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "run_id")
			+ ", updated_at = now()",
			tuple(run[c] for c in cols),
		)
		tables = ["run_stages", "calls", "run_papers", "stage_events"]
		if rows.artifacts is not None:
			tables.append("artifacts")
		for t in tables:
			conn.execute(f"DELETE FROM {t} WHERE run_id = %s", (run_id,))
		_upsert(conn, "papers", rows.papers, ("arxiv_id",))
		_upsert(conn, "run_stages", rows.stages, ("run_id", "stage"))
		_upsert(conn, "calls", rows.calls, ("run_id", "seq"))
		_upsert(conn, "run_papers", rows.run_papers, ("run_id", "arxiv_id"))
		_upsert(conn, "stage_events", rows.events, ("run_id", "seq"))
		if rows.artifacts is not None:
			_upsert(conn, "artifacts", rows.artifacts, ("run_id", "path"))
