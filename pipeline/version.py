"""Which code a run was made with (D55).

Every run records `git describe --tags --always --dirty` and the commit hash in
its progress log, and from there in the run catalogue, so an episode can be
traced back to the code that made it. Tags are `vMAJOR.MINOR.PATCH`; between
tags the describe string says how far past the last one the checkout is
(`v1.0.0-3-gabc1234`) and `-dirty` marks uncommitted changes.

Without git (an installed wheel, a copied tree) it falls back to the package
version from pyproject.toml, and to GITHUB_SHA for the commit on Actions.
"""

from __future__ import annotations

import os
import subprocess
from functools import cache
from importlib import metadata

from .paths import REPO_ROOT


def _git(*args: str) -> str | None:
	try:
		out = subprocess.run(
			["git", *args],
			cwd=REPO_ROOT,
			capture_output=True,
			text=True,
			timeout=10,
			check=True,
		)
	except (OSError, subprocess.SubprocessError):
		return None
	return out.stdout.strip() or None


def package_version() -> str | None:
	try:
		return metadata.version("tabloid-ai")
	except metadata.PackageNotFoundError:
		return None


@cache
def pipeline_version() -> dict[str, str | None]:
	"""{"version": ..., "commit": ...}. Cached: it cannot change mid-process."""
	described = _git("describe", "--tags", "--always", "--dirty", "--match", "v[0-9]*")
	commit = _git("rev-parse", "HEAD") or os.environ.get("GITHUB_SHA") or None
	if described is None:
		pkg = package_version()
		described = f"v{pkg}" if pkg else None
		if described and commit:
			described = f"{described}+g{commit[:7]}"
	return {"version": described, "commit": commit}
