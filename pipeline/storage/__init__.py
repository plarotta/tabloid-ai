"""Run storage beyond the local disk (D53).

`runs/<id>/` is still where every stage works. `RunStorage` copies a run out
to two places, each behind its own switch in `storage:` in config.yaml:

  - **archive**: the run's files to an S3-compatible bucket (Cloudflare R2);
  - **database**: runs, stages, calls, papers and the archive's file list to
    Postgres (Neon or Supabase), where they can be queried across runs.

Neither may fail a run. A backend without credentials is skipped with one
warning; a backend that errors is logged and skipped for the rest of the
invocation. `pipeline sync --run <id>` replays both from the run directory.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Iterator
from dataclasses import dataclass

from ..config import Config
from ..paths import RunPaths
from .blobs import BlobStore, PushResult, StorageNotConfigured, losing_figure_excludes

log = logging.getLogger(__name__)

__all__ = ["BlobStore", "RunStorage", "StorageNotConfigured", "SyncReport"]


@dataclass
class SyncReport:
	database: str = "off"  # off | skipped | ok | error
	archive: str = "off"
	uploaded: int = 0
	skipped: int = 0
	uploaded_bytes: int = 0
	detail: str = ""


class RunStorage:
	def __init__(
		self,
		config: Config,
		paths: RunPaths,
		*,
		archive: bool | None = None,
		database: bool | None = None,
		blobs: BlobStore | None = None,
		conn=None,
	) -> None:
		self.config = config
		self.paths = paths
		self.want_archive = config.storage.archive if archive is None else archive
		self.want_database = config.storage.database if database is None else database
		self._blobs = blobs
		self._conn = conn
		# Set once a backend is found missing or broken, so a ten-stage run
		# warns once rather than ten times.
		self._disabled: dict[str, str] = {}
		# record() runs on the stage's heartbeat thread as well as the main one,
		# and neither database transport is safe to share without it.
		self._lock = threading.Lock()

	# --- backends ------------------------------------------------------------

	def blobs(self) -> BlobStore | None:
		if not self.want_archive or "archive" in self._disabled:
			return None
		if self._blobs is None:
			try:
				self._blobs = BlobStore.from_env(self.config.storage.prefix)
			except StorageNotConfigured as e:
				self._disable("archive", f"Run archive off: {e}.")
				return None
		return self._blobs

	def conn(self):
		if not self.want_database or "database" in self._disabled:
			return None
		if self._conn is None:
			from . import db

			try:
				self._conn = db.connect()
				db.migrate(self._conn)
			except StorageNotConfigured as e:
				self._disable("database", f"Run database off: {e}.")
				return None
			except Exception as e:
				self._disable("database", f"Run database unreachable ({e}); skipping it.")
				return None
		return self._conn

	def _disable(self, which: str, msg: str) -> None:
		self._disabled[which] = msg
		log.warning(msg)

	def archive_uri(self) -> str | None:
		b = self._blobs
		return f"s3://{b.bucket}/{b.key(self.paths.run_id, '')}" if b else None

	# --- operations ----------------------------------------------------------

	def record(
		self,
		*,
		status: str | None = None,
		message: str | None = None,
		last_stage: str | None = None,
		push: PushResult | None = None,
	) -> str:
		"""Write this run's rows to the database. Returns off|skipped|ok|error."""
		if not self.want_database:
			return "off"
		with self._lock:
			return self._record(status=status, message=message, last_stage=last_stage, push=push)

	def _record(self, *, status, message, last_stage, push) -> str:
		conn = self.conn()
		if conn is None:
			return "skipped"
		from . import db

		try:
			rows = db.collect(
				self.paths,
				status=status,
				message=message,
				last_stage=last_stage,
				stage_targets=self.config.budget.stage_targets_usd,
				ceiling_usd=self.config.budget.ceiling_usd,
				archive_uri=self.archive_uri() if push else None,
				artifacts=push.artifacts if push else None,
			)
			db.write(conn, rows)
			return "ok"
		except Exception as e:
			log.warning("Run database write failed (%s). `pipeline sync` will retry.", e)
			return "error"

	@contextlib.contextmanager
	def live(self, stage: str) -> Iterator[None]:
		"""Keep the catalogue current while one stage runs.

		Records the run as the stage starts, then again every
		`storage.live_interval_s` seconds from a background thread, so the run
		dashboard sees calls and spend mid-stage (render alone takes ~20 min).
		Off when the database is, or when the interval is 0. Never raises.
		"""
		interval = self.config.storage.live_interval_s
		if not self.want_database or self.conn() is None:
			yield
			return
		self.record(status="running", last_stage=stage)
		if interval <= 0:
			yield
			return
		stop = threading.Event()

		def beat() -> None:
			while not stop.wait(interval):
				self.record(status="running", last_stage=stage)

		thread = threading.Thread(target=beat, name=f"live-{stage}", daemon=True)
		thread.start()
		try:
			yield
		finally:
			stop.set()
			thread.join(timeout=30)

	def push(self) -> tuple[str, PushResult | None]:
		if not self.want_archive:
			return "off", None
		blobs = self.blobs()
		if blobs is None:
			return "skipped", None
		exclude = list(self.config.storage.exclude)
		if not self.config.storage.archive_losing_figures:
			exclude += losing_figure_excludes(self.paths.root)
		try:
			result = blobs.push(self.paths.run_id, self.paths.root, exclude)
			return "ok", result
		except Exception as e:
			log.warning("Run archive upload failed (%s). `pipeline sync` will retry.", e)
			return "error", None

	def sync(
		self,
		*,
		status: str | None = None,
		message: str | None = None,
		last_stage: str | None = None,
	) -> SyncReport:
		"""Archive the files, then record the run (with the file list)."""
		report = SyncReport()
		report.archive, result = self.push()
		if result is not None:
			report.uploaded = len(result.uploaded)
			report.skipped = len(result.skipped)
			report.uploaded_bytes = result.uploaded_bytes
		report.database = self.record(
			status=status, message=message, last_stage=last_stage, push=result
		)
		report.detail = " ".join(self._disabled.values())
		return report

	def close(self) -> None:
		if self._conn is not None:
			with contextlib.suppress(Exception):
				self._conn.close()
			self._conn = None
