"""Run files in an S3-compatible bucket (Cloudflare R2 by default).

Layout: `<prefix>/<run_id>/<path inside the run dir>`, so `runs/2026-12-04/
output/episode.mp4` on disk is `runs/2026-12-04/output/episode.mp4` in the
bucket and a pull is a plain copy back.

Pushes are incremental and stateless. One listing of the run's prefix gives
each object's size and ETag; for a single-part upload the ETag is the file's
MD5, so a file whose size and MD5 match is skipped. Uploads are kept single-
part (up to `SINGLE_PART_LIMIT`) for exactly that reason. Re-running a push
after a `--from render` re-render uploads only what changed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# S3's limit for one PUT is 5 GB. Episodes are ~15 MB; this is a ceiling that
# keeps ETags equal to MD5s, not a size anyone expects to hit.
SINGLE_PART_LIMIT = 4 * 1024**3


class StorageNotConfigured(RuntimeError):
	"""The credentials for a storage backend are not in the environment."""


@dataclass
class Artifact:
	path: str  # relative to the run dir, posix
	bytes: int
	md5: str
	content_type: str
	key: str
	uploaded_at: datetime | None = None


@dataclass
class PushResult:
	uploaded: list[Artifact] = field(default_factory=list)
	skipped: list[Artifact] = field(default_factory=list)

	@property
	def artifacts(self) -> list[Artifact]:
		return self.uploaded + self.skipped

	@property
	def uploaded_bytes(self) -> int:
		return sum(a.bytes for a in self.uploaded)


def _md5(path: Path) -> str:
	h = hashlib.md5(usedforsecurity=False)
	with path.open("rb") as fh:
		for chunk in iter(lambda: fh.read(1 << 20), b""):
			h.update(chunk)
	return h.hexdigest()


def content_type(path: str) -> str:
	guess, _ = mimetypes.guess_type(path)
	if guess:
		return guess
	if path.endswith((".jsonl", ".md")):
		return "text/plain; charset=utf-8"
	return "application/octet-stream"


def iter_run_files(root: Path, exclude: list[str]) -> Iterator[tuple[str, Path]]:
	"""(run-relative posix path, absolute path) for every file worth archiving."""
	for p in sorted(root.rglob("*")):
		if not p.is_file():
			continue
		rel = p.relative_to(root).as_posix()
		if any(fnmatch(rel, pat) for pat in exclude):
			continue
		yield rel, p


FIGURE_EXTS = ("png", "jpg", "jpeg", "webp", "gif")


def losing_figure_excludes(root: Path) -> list[str]:
	"""Exclude patterns for the figures of papers that lost in ranking.

	Kept: every finalist and substitute in rank/rank.json (a substitute can
	still be promoted at extract) and every paper the script features. Without
	a rank.json nobody has lost yet, so nothing is excluded.
	"""
	rank_file = root / "rank" / "rank.json"
	if not rank_file.exists():
		return []
	try:
		rank = json.loads(rank_file.read_text(encoding="utf-8"))
	except (OSError, json.JSONDecodeError):
		return []
	keep = {
		r.get("arxiv_id")
		for key in ("finalists", "substitutes")
		for r in rank.get(key, [])
		if isinstance(r, dict)
	}
	script_file = root / "script" / "script.json"
	if script_file.exists():
		try:
			script = json.loads(script_file.read_text(encoding="utf-8"))
			keep |= {s.get("arxiv_id") for s in script.get("segments", []) if isinstance(s, dict)}
		except (OSError, json.JSONDecodeError):
			pass
	enrich = root / "enrich"
	if not enrich.is_dir():
		return []
	# Images only: captions.json stays, it is small and says what was there.
	return [
		f"enrich/{d.name}/figures/*.{ext}"
		for d in sorted(enrich.iterdir())
		if d.is_dir() and d.name not in keep and (d / "figures").is_dir()
		for ext in FIGURE_EXTS
	]


def s3_client_from_env() -> tuple[Any, str]:
	"""(boto3 client, bucket) from R2_* / S3_* variables, or raise."""
	# R2_* names only, never the AWS_* defaults: a machine with AWS credentials
	# for something else must not start archiving episodes into it.
	bucket = os.environ.get("R2_BUCKET")
	key_id = os.environ.get("R2_ACCESS_KEY_ID")
	secret = os.environ.get("R2_SECRET_ACCESS_KEY")
	endpoint = os.environ.get("S3_ENDPOINT_URL")
	account = os.environ.get("R2_ACCOUNT_ID")
	if not endpoint and account:
		endpoint = f"https://{account}.r2.cloudflarestorage.com"
	missing = [
		name
		for name, value in (
			("R2_BUCKET", bucket),
			("R2_ACCESS_KEY_ID", key_id),
			("R2_SECRET_ACCESS_KEY", secret),
			("R2_ACCOUNT_ID", endpoint),
		)
		if not value
	]
	if missing:
		raise StorageNotConfigured(f"object storage needs {', '.join(missing)}")
	try:
		import boto3
		from botocore.config import Config as BotoConfig
	except ImportError as e:
		raise StorageNotConfigured(
			"object storage needs boto3: uv pip install -e '.[storage]'"
		) from e
	client = boto3.client(
		"s3",
		endpoint_url=endpoint,
		aws_access_key_id=key_id,
		aws_secret_access_key=secret,
		# R2 ignores the region but boto3 insists on one; "auto" is what
		# Cloudflare documents.
		region_name=os.environ.get("S3_REGION", "auto"),
		config=BotoConfig(retries={"max_attempts": 5, "mode": "standard"}),
	)
	return client, bucket


class BlobStore:
	def __init__(self, client: Any, bucket: str, prefix: str = "runs") -> None:
		self.client = client
		self.bucket = bucket
		self.prefix = prefix.strip("/")

	@classmethod
	def from_env(cls, prefix: str = "runs") -> BlobStore:
		client, bucket = s3_client_from_env()
		return cls(client, bucket, prefix)

	def key(self, run_id: str, rel: str) -> str:
		return f"{self.prefix}/{run_id}/{rel}" if self.prefix else f"{run_id}/{rel}"

	def remote_index(self, run_id: str) -> dict[str, tuple[int, str]]:
		"""{run-relative path: (size, etag)} for everything under the run."""
		base = self.key(run_id, "")
		out: dict[str, tuple[int, str]] = {}
		pager = self.client.get_paginator("list_objects_v2")
		for page in pager.paginate(Bucket=self.bucket, Prefix=base):
			for obj in page.get("Contents", []):
				out[obj["Key"][len(base) :]] = (obj["Size"], obj["ETag"].strip('"'))
		return out

	def push(self, run_id: str, root: Path, exclude: list[str]) -> PushResult:
		remote = self.remote_index(run_id)
		result = PushResult()
		for rel, path in iter_run_files(root, exclude):
			size = path.stat().st_size
			digest = _md5(path)
			art = Artifact(
				path=rel,
				bytes=size,
				md5=digest,
				content_type=content_type(rel),
				key=self.key(run_id, rel),
			)
			if remote.get(rel) == (size, digest):
				result.skipped.append(art)
				continue
			if size > SINGLE_PART_LIMIT:
				log.warning("Skipping %s: %d bytes is over the single-part limit", rel, size)
				continue
			with path.open("rb") as fh:
				self.client.put_object(
					Bucket=self.bucket,
					Key=art.key,
					Body=fh,
					ContentType=art.content_type,
					ContentLength=size,
				)
			art.uploaded_at = datetime.now(UTC)
			result.uploaded.append(art)
		return result

	def pull(self, run_id: str, root: Path, only: list[str] | None = None) -> int:
		"""Copy a run back into `root`. `only` limits it to path prefixes
		(e.g. ["output/", "script/"]). Files already present with the same size
		and MD5 are left alone. Returns how many files were written."""
		written = 0
		for rel, (size, etag) in self.remote_index(run_id).items():
			if only and not any(rel.startswith(p) for p in only):
				continue
			dest = root / rel
			if dest.exists() and dest.stat().st_size == size and _md5(dest) == etag:
				continue
			dest.parent.mkdir(parents=True, exist_ok=True)
			tmp = dest.with_suffix(dest.suffix + ".tmp")
			self.client.download_file(self.bucket, self.key(run_id, rel), str(tmp))
			tmp.replace(dest)
			written += 1
		return written

	def check(self) -> None:
		"""Raise if the bucket cannot be listed with these credentials."""
		self.client.list_objects_v2(Bucket=self.bucket, Prefix=self.prefix + "/", MaxKeys=1)
