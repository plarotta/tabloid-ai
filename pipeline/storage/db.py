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
import re
from dataclasses import dataclass, field
from datetime import datetime
from importlib import resources
from typing import Any
from urllib.parse import urlsplit

import httpx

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
	# The code that made it: the latest invocation's, since a `--from script`
	# re-run under newer code rewrites what the episode is (D55).
	plans = [e for e in raw_events if e.get("event") == "plan"]
	version = plans[-1] if plans else {}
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
		"pipeline_version": version.get("pipeline_version"),
		"git_commit": version.get("git_commit"),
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
#
# Two transports with one interface (`batch`, `query`, `close`):
#
#   - `PsycopgDB`, the Postgres wire protocol. Used everywhere it can connect:
#     a laptop, GitHub Actions.
#   - `NeonHttpDB`, Neon's SQL-over-HTTPS endpoint (what its serverless driver
#     uses). The Claude Code cloud environment only lets HTTPS out through a
#     proxy, so port 5432 is unreachable there; this is how runs made in it
#     still reach the catalogue. Picked automatically for a Neon host that the
#     wire protocol cannot reach, or forced with TABLOID_DB_TRANSPORT=http.
#
# Statements are written with `%s` placeholders; the HTTP transport renumbers
# them to `$n`. Every write is one batch, run as one transaction.

Statement = tuple[str, tuple]


def _pg_array(values: list) -> str:
	"""A Python list as a Postgres array literal, for the HTTP transport,
	which sends every parameter as JSON text."""
	out = []
	for v in values:
		if v is None:
			out.append("NULL")
		else:
			s = str(v).replace("\\", "\\\\").replace('"', '\\"')
			out.append(f'"{s}"')
	return "{" + ",".join(out) + "}"


def _json_param(v: Any) -> Any:
	if isinstance(v, datetime):
		return v.isoformat()
	if isinstance(v, list | tuple):
		return _pg_array(list(v))
	if isinstance(v, bool):
		return "true" if v else "false"
	if v is None or isinstance(v, str):
		return v
	# Numbers as text too: the endpoint takes every parameter as a string.
	return str(v)


def _dollar(sql: str) -> str:
	n = 0

	def sub(_):
		nonlocal n
		n += 1
		return f"${n}"

	return re.sub(r"%s", sub, sql)


class PsycopgDB:
	kind = "postgres"

	def __init__(self, conn) -> None:
		self.conn = conn

	def batch(self, statements: list[Statement]) -> None:
		with self.conn.transaction():
			for sql, params in statements:
				self.conn.execute(sql, params or None)

	def query(self, sql: str, params: tuple = ()) -> list[tuple]:
		return [tuple(r) for r in self.conn.execute(sql, params or None).fetchall()]

	def close(self) -> None:
		self.conn.close()


class NeonHttpDB:
	kind = "neon-http"

	def __init__(self, url: str, endpoint: str | None = None, client=None) -> None:
		host = urlsplit(url).hostname or ""
		self.url = url
		self.endpoint = endpoint or os.environ.get("NEON_HTTP_ENDPOINT") or f"https://{host}/sql"
		# httpx honours HTTPS_PROXY and the proxy's CA bundle via SSL_CERT_FILE.
		self.client = client or httpx.Client(timeout=60)

	def _post(self, body: dict, batch: bool) -> dict:
		headers = {
			"Neon-Connection-String": self.url,
			"Neon-Raw-Text-Output": "true",
			"Neon-Array-Mode": "true",
		}
		if batch:
			headers["Neon-Batch-Isolation-Level"] = "ReadCommitted"
		resp = self.client.post(self.endpoint, json=body, headers=headers)
		if resp.status_code >= 400:
			try:
				msg = resp.json().get("message", resp.text)
			except ValueError:
				msg = resp.text
			raise RuntimeError(f"Neon HTTP {resp.status_code}: {msg[:300]}")
		return resp.json()

	@staticmethod
	def _q(sql: str, params: tuple) -> dict:
		return {"query": _dollar(sql), "params": [_json_param(p) for p in params]}

	def batch(self, statements: list[Statement]) -> None:
		if statements:
			self._post({"queries": [self._q(s, p) for s, p in statements]}, batch=True)

	def query(self, sql: str, params: tuple = ()) -> list[tuple]:
		out = self._post(self._q(sql, params), batch=False)
		return [tuple(r) for r in out.get("rows", [])]

	def close(self) -> None:
		self.client.close()


def connect(url: str | None = None):
	url = url or os.environ.get("DATABASE_URL")
	if not url:
		raise StorageNotConfigured("the run database needs DATABASE_URL")
	transport = os.environ.get("TABLOID_DB_TRANSPORT", "auto")
	is_neon = ".neon.tech" in url
	if transport == "http":
		return NeonHttpDB(url)
	try:
		import psycopg
	except ImportError as e:
		if is_neon and transport == "auto":
			return NeonHttpDB(url)
		raise StorageNotConfigured(
			"the run database needs psycopg: uv pip install -e '.[storage]'"
		) from e
	try:
		# Neon wakes a scaled-to-zero compute on connect, which takes a second
		# or two; the timeout is for a host that is not there at all.
		conn = psycopg.connect(
			url, connect_timeout=20, application_name="tabloid-pipeline", autocommit=True
		)
	except psycopg.OperationalError:
		if is_neon and transport == "auto":
			return NeonHttpDB(url)
		raise
	return PsycopgDB(conn)


def schema_statements() -> list[Statement]:
	sql = resources.files("pipeline.storage").joinpath("schema.sql").read_text(encoding="utf-8")
	# Drop comments, then split on the `;` that ends a line. The schema has no
	# function bodies, so that is every statement boundary. One statement per
	# query because the HTTP endpoint runs each as a prepared statement.
	lines = [ln for ln in sql.splitlines() if not ln.lstrip().startswith("--")]
	parts = "\n".join(lines).split(";\n")
	return [(p.strip().rstrip(";"), ()) for p in parts if p.strip()]


def migrate(db) -> None:
	db.batch(schema_statements())


def _insert(table: str, rows: list[dict], key: tuple[str, ...]) -> list[Statement]:
	"""One multi-row upsert per table (chunked under Postgres's parameter cap)."""
	if not rows:
		return []
	cols = list(rows[0])
	updates = [c for c in cols if c not in key]
	conflict = (
		"DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in updates)
		if updates
		else "DO NOTHING"
	)
	row_sql = "(" + ", ".join("%s" for _ in cols) + ")"
	per = max(1, 20_000 // len(cols))
	out = []
	for i in range(0, len(rows), per):
		chunk = rows[i : i + per]
		sql = (
			f"INSERT INTO {table} ({', '.join(cols)}) VALUES "
			+ ", ".join(row_sql for _ in chunk)
			+ f" ON CONFLICT ({', '.join(key)}) {conflict}"
		)
		out.append((sql, tuple(r[c] for r in chunk for c in cols)))
	return out


def write(db, rows: RunRows) -> None:
	"""Replace one run's rows. One transaction: a reader never sees half."""
	run_id = rows.run["run_id"]
	run = dict(rows.run)
	cols = list(run)
	# A database-only sync passes no archive fields; COALESCE keeps what the
	# last archive push recorded rather than blanking it.
	keep = {"archive_uri", "archived_bytes", "pipeline_version", "git_commit"}
	sets = ", ".join(
		f"{c} = COALESCE(EXCLUDED.{c}, runs.{c})" if c in keep else f"{c} = EXCLUDED.{c}"
		for c in cols
		if c != "run_id"
	)
	stmts: list[Statement] = [
		(
			f"INSERT INTO runs ({', '.join(cols)}, updated_at) "
			f"VALUES ({', '.join('%s' for _ in cols)}, now()) "
			f"ON CONFLICT (run_id) DO UPDATE SET {sets}, updated_at = now()",
			tuple(run[c] for c in cols),
		)
	]
	tables = ["run_stages", "calls", "run_papers", "stage_events"]
	if rows.artifacts is not None:
		tables.append("artifacts")
	stmts += [(f"DELETE FROM {t} WHERE run_id = %s", (run_id,)) for t in tables]
	stmts += _insert("papers", rows.papers, ("arxiv_id",))
	stmts += _insert("run_stages", rows.stages, ("run_id", "stage"))
	stmts += _insert("calls", rows.calls, ("run_id", "seq"))
	stmts += _insert("run_papers", rows.run_papers, ("run_id", "arxiv_id"))
	stmts += _insert("stage_events", rows.events, ("run_id", "seq"))
	if rows.artifacts is not None:
		stmts += _insert("artifacts", rows.artifacts, ("run_id", "path"))
	db.batch(stmts)
