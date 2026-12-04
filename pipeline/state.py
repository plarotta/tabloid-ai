"""Cross-run state.

Three things live here, all of which stop an episode repeating itself:

  - **when the last run's coverage ends**, so the next fetch window starts where
    the evidence stopped (D31);
  - **which episode number comes next** (D41);
  - **which papers have already carried an episode**, so a window that overlaps a
    previous one cannot hand the same paper a second segment (D32).

The marker alone is not enough for the third job. It only holds while windows
tile perfectly; the moment one is rewound - after an index stall, a failed run, a
manual replay - it stops being a guarantee and the ledger is what remains.

Where it lives (D55). With DATABASE_URL set, in the run database
(`pipeline_state` and `covered_papers`), so a laptop run, a cloud run and a
GitHub Actions run all read and advance the same record. Without it, in a
gitignored `state.json` beside the repo, as before. `TABLOID_STATE=file` or
`=database` forces one; the default `auto` picks by DATABASE_URL.

When the database is the chosen backend and cannot be reached, this raises
rather than falling back to the local file. A stale local file is exactly the
bug the database fixes: a run that numbers itself episode 1 or re-covers last
week's papers. The first read is in `fetch`, before any money is spent.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from .paths import REPO_ROOT
from .stage import StageError

STATE_PATH = REPO_ROOT / "state.json"

# How many covered papers `state.json` keeps. The database keeps all of them.
FILE_LEDGER_KEEP = 400


class StateUnavailable(StageError):
	"""The shared state database is configured but could not be used."""


# --- backends ------------------------------------------------------------------


def _read(path: Path) -> dict:
	if not path.exists():
		return {}
	try:
		data = json.loads(path.read_text(encoding="utf-8"))
	except json.JSONDecodeError:
		return {}
	return data if isinstance(data, dict) else {}


def _write(path: Path, data: dict) -> None:
	path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _parse_ts(raw) -> datetime | None:
	if not raw:
		return None
	try:
		return datetime.fromisoformat(str(raw))
	except (ValueError, TypeError):
		return None


class FileState:
	kind = "file"

	def __init__(self, path: Path) -> None:
		self.path = path

	def describe(self) -> str:
		return str(self.path)

	def last_successful_run(self) -> datetime | None:
		return _parse_ts(_read(self.path).get("last_successful_run"))

	def mark_successful_run(self, when: datetime) -> None:
		data = _read(self.path)
		data["last_successful_run"] = when.isoformat()
		_write(self.path, data)

	def episode_number(self) -> int | None:
		raw = _read(self.path).get("episode_number")
		return raw if isinstance(raw, int) and raw > 0 else None

	def set_episode_number(self, n: int) -> None:
		data = _read(self.path)
		data["episode_number"] = n
		_write(self.path, data)

	def advance_episode_number(self) -> int:
		data = _read(self.path)
		used = data.get("episode_number")
		used = used if isinstance(used, int) and used > 0 else 1
		data["episode_number"] = used + 1
		_write(self.path, data)
		return used

	def covered_papers(self) -> set[str]:
		raw = _read(self.path).get("covered_papers")
		return {str(x) for x in raw} if isinstance(raw, list) else set()

	def mark_covered(self, arxiv_ids: list[str], run_id: str | None, keep: int) -> set[str]:
		data = _read(self.path)
		raw = data.get("covered_papers")
		existing = [str(x) for x in raw] if isinstance(raw, list) else []
		merged = existing + [a for a in arxiv_ids if a and a not in existing]
		data["covered_papers"] = merged[-keep:]
		_write(self.path, data)
		return set(data["covered_papers"])

	def close(self) -> None:
		pass


class DatabaseState:
	"""State rows in the run database. Every write is one statement, so two
	machines advancing at once cannot both take the same episode number."""

	kind = "database"

	def __init__(self, conn) -> None:
		self.conn = conn

	@classmethod
	def connect(cls) -> DatabaseState:
		from .storage import db
		from .storage.blobs import StorageNotConfigured

		try:
			conn = db.connect()
			db.migrate(conn)
		except StorageNotConfigured as e:
			raise StateUnavailable(f"shared state needs the run database: {e}") from e
		except Exception as e:
			raise StateUnavailable(
				f"the run database holds the shared fetch window and episode number, "
				f"and it could not be reached ({e}). Fix DATABASE_URL, or set "
				f"TABLOID_STATE=file to run from the local state.json on purpose."
			) from e
		return cls(conn)

	def describe(self) -> str:
		return f"run database ({getattr(self.conn, 'kind', 'postgres')})"

	def _get(self, key: str) -> str | None:
		rows = self.conn.query("SELECT value FROM pipeline_state WHERE key = %s", (key,))
		return rows[0][0] if rows else None

	def last_successful_run(self) -> datetime | None:
		return _parse_ts(self._get("last_successful_run"))

	def mark_successful_run(self, when: datetime) -> None:
		self.conn.query(
			"INSERT INTO pipeline_state (key, value) VALUES ('last_successful_run', %s) "
			"ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now() "
			"RETURNING key",
			(when.isoformat(),),
		)

	def episode_number(self) -> int | None:
		raw = self._get("episode_number")
		try:
			n = int(raw) if raw is not None else None
		except ValueError:
			return None
		return n if n and n > 0 else None

	def set_episode_number(self, n: int) -> None:
		self.conn.query(
			"INSERT INTO pipeline_state (key, value) VALUES ('episode_number', %s) "
			"ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now() "
			"RETURNING key",
			(str(n),),
		)

	def advance_episode_number(self) -> int:
		# Unset counts as 1: insert 2 and report 1 used. Set: add one and report
		# the old value. Either way one atomic statement.
		rows = self.conn.query(
			"INSERT INTO pipeline_state (key, value) VALUES ('episode_number', '2') "
			"ON CONFLICT (key) DO UPDATE "
			"SET value = (pipeline_state.value::int + 1)::text, updated_at = now() "
			"RETURNING value",
		)
		return int(rows[0][0]) - 1

	def covered_papers(self) -> set[str]:
		return {str(r[0]) for r in self.conn.query("SELECT arxiv_id FROM covered_papers")}

	def mark_covered(self, arxiv_ids: list[str], run_id: str | None, keep: int) -> set[str]:
		ids = [a for a in dict.fromkeys(arxiv_ids) if a]
		if ids:
			values = ", ".join("(%s, %s)" for _ in ids)
			params: list = []
			for a in ids:
				params += [a, run_id]
			self.conn.batch(
				[
					(
						f"INSERT INTO covered_papers (arxiv_id, run_id) VALUES {values} "
						"ON CONFLICT (arxiv_id) DO NOTHING",
						tuple(params),
					)
				]
			)
		return self.covered_papers()

	def close(self) -> None:
		self.conn.close()


def backend_kind() -> str:
	"""`database` or `file`, from TABLOID_STATE and DATABASE_URL."""
	mode = os.environ.get("TABLOID_STATE", "auto").strip().lower() or "auto"
	if mode in ("file", "database"):
		return mode
	return "database" if os.environ.get("DATABASE_URL") else "file"


def open_state(path: Path | None = None):
	"""The state backend. An explicit `path` always means that file."""
	if path is not None:
		return FileState(path)
	if backend_kind() == "database":
		return DatabaseState.connect()
	return FileState(STATE_PATH)


class _use:
	def __init__(self, path: Path | None) -> None:
		self.path = path

	def __enter__(self):
		self.s = open_state(self.path)
		return self.s

	def __exit__(self, *exc) -> None:
		self.s.close()


# --- the API the stages use ---------------------------------------------------


def last_successful_run(path: Path | None = None) -> datetime | None:
	with _use(path) as s:
		return s.last_successful_run()


def mark_successful_run(when: datetime | None = None, path: Path | None = None) -> None:
	with _use(path) as s:
		s.mark_successful_run(when or datetime.now(UTC))


def episode_number(path: Path | None = None, default: int = 1) -> int:
	"""Which episode the next packaged run is.

	Beside the window marker because it advances for the same reason and at the
	same moment: one packaged episode over one covered window. Kept here rather
	than in config so a scheduled run numbers itself.
	"""
	with _use(path) as s:
		n = s.episode_number()
	return n if n is not None else default


def advance_episode_number(path: Path | None = None) -> int:
	"""Consume the current number and record the next. Returns what was used."""
	with _use(path) as s:
		return s.advance_episode_number()


def covered_papers(path: Path | None = None) -> set[str]:
	"""arXiv IDs that have already had a segment in a packaged episode."""
	with _use(path) as s:
		return s.covered_papers()


def mark_covered(
	arxiv_ids: list[str],
	path: Path | None = None,
	keep: int = FILE_LEDGER_KEEP,
	run_id: str | None = None,
) -> set[str]:
	"""Add papers to the ledger, newest last. Returns the full set afterwards.

	The file ledger is bounded because it was a cache entry, not an archive: at
	three papers per episode, `keep` is well over a year of history. The
	database keeps every paper, with the run that covered it.
	"""
	with _use(path) as s:
		return s.mark_covered(list(arxiv_ids), run_id, keep)


# --- moving state between backends ----------------------------------------------


def merge_into(
	target,
	*,
	window: datetime | None = None,
	next_episode: int | None = None,
	covered: Iterable[str] = (),
	run_id: str | None = None,
) -> dict:
	"""Fold history into `target` without ever moving it backwards.

	The marker only moves later, the episode counter only moves up and the
	ledger only grows, so importing the same source twice, or two sources in
	either order, ends in the same place. Returns what changed.
	"""
	changed: dict = {}
	current = target.last_successful_run()
	if window is not None and (current is None or window > current):
		target.mark_successful_run(window)
		changed["last_successful_run"] = window.isoformat()
	n = target.episode_number()
	if next_episode is not None and (n is None or next_episode > n):
		target.set_episode_number(next_episode)
		changed["episode_number"] = next_episode
	before = target.covered_papers()
	new = [a for a in covered if a and a not in before]
	if new:
		target.mark_covered(new, run_id, FILE_LEDGER_KEEP)
		changed["covered_added"] = len(new)
	return changed


def history_from_file(path: Path) -> dict:
	f = FileState(path)
	return {
		"window": f.last_successful_run(),
		"next_episode": f.episode_number(),
		"covered": sorted(f.covered_papers()),
	}


def history_from_catalogue(conn) -> dict:
	"""What the run catalogue says has been packaged: the latest covered window,
	one past the highest episode number stamped, and every featured paper."""
	rows = conn.query(
		"SELECT max(window_end), max(episode_number) FROM runs WHERE episode_number IS NOT NULL"
	)
	window_end, top = rows[0] if rows else (None, None)
	if isinstance(window_end, str):  # the HTTP transport returns text
		window_end = _parse_ts(window_end)
	featured = conn.query(
		"SELECT DISTINCT rp.arxiv_id FROM run_papers rp JOIN runs r USING (run_id) "
		"WHERE rp.role = 'featured' AND r.episode_number IS NOT NULL"
	)
	return {
		"window": window_end,
		"next_episode": int(top) + 1 if top is not None else None,
		"covered": sorted(str(r[0]) for r in featured),
	}
