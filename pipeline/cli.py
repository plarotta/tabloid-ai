"""Command line entry point.

pipeline run                      # full pipeline, new run for today
pipeline run --from shortlist     # replay from a stage using cached artifacts
pipeline run --run 2026-08-07     # target an existing run directory
pipeline cost --run 2026-08-07    # print the cost report
pipeline youtube-auth             # one-time OAuth, prints a refresh token
pipeline state show               # shared window marker, episode number, ledger
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table

from .config import load_config
from .llm import MissingAPIKey
from .llm.cost import BudgetExceeded, CostTracker, Pricing
from .monitor import ProgressLog, snapshot, write_rows
from .paths import STAGE_ORDER, RunPaths, new_run_id, read_json, write_json
from .stage import StageContext, StageError
from .stages import (
	EnrichStage,
	ExtractStage,
	FetchStage,
	PackageStage,
	RankStage,
	RenderStage,
	ScriptStage,
	ShortlistStage,
	UploadStage,
	VoiceStage,
)

app = typer.Typer(add_completion=False, help="arXiv paper video pipeline")
console = Console()

STAGES = {
	"fetch": FetchStage,
	"shortlist": ShortlistStage,
	"enrich": EnrichStage,
	"rank": RankStage,
	"extract": ExtractStage,
	"script": ScriptStage,
	"voice": VoiceStage,
	"render": RenderStage,
	"package": PackageStage,
	"upload": UploadStage,
}


def _setup_logging(verbose: bool) -> None:
	logging.basicConfig(
		level=logging.DEBUG if verbose else logging.INFO,
		format="%(message)s",
		datefmt="[%X]",
		handlers=[RichHandler(console=console, rich_tracebacks=True, show_path=False)],
	)


def _build_context(run_id: str, config_path: Path | None, paper: str | None) -> StageContext:
	config = load_config(config_path)
	paths = RunPaths(run_id)
	tracker = CostTracker(
		run_id=run_id,
		calls_path=paths.calls_jsonl,
		pricing=Pricing.load(),
		ceiling_usd=config.budget.ceiling_usd,
		stage_targets=config.budget.stage_targets_usd,
	)
	return StageContext(config=config, paths=paths, tracker=tracker, paper_filter=paper)


def _print_cost(report) -> None:
	table = Table(title=f"Cost report - {report.run_id}", header_style="bold")
	table.add_column("Stage")
	table.add_column("Calls", justify="right")
	table.add_column("In", justify="right")
	table.add_column("Out", justify="right")
	table.add_column("Cost", justify="right")
	table.add_column("Target", justify="right")
	for s in report.by_stage:
		target = f"${s.target_usd:.2f}" if s.target_usd is not None else "-"
		style = "yellow" if s.over_target else None
		table.add_row(
			s.stage,
			str(s.calls),
			f"{s.input_units:,}",
			f"{s.output_units:,}",
			f"${s.cost_usd:.4f}",
			target,
			style=style,
		)
	table.add_section()
	table.add_row(
		"TOTAL", "", "", "", f"${report.total_usd:.4f}", f"${report.ceiling_usd:.2f}", style="bold"
	)
	console.print(table)
	if report.unpriced_calls:
		console.print(
			f"[yellow]{report.unpriced_calls} call(s) had no pricing.yaml entry and are "
			f"counted as $0. Total is an underestimate.[/yellow]"
		)


@app.command()
def run(
	from_stage: str = typer.Option(
		"fetch", "--from", help=f"Start from this stage. One of: {', '.join(STAGE_ORDER)}"
	),
	through: str | None = typer.Option(
		None, "--through", help="Stop after this stage (e.g. script to review before narration)"
	),
	run_id: str | None = typer.Option(None, "--run", help="Run ID (default: today, YYYY-MM-DD)"),
	paper: str | None = typer.Option(
		None, "--paper", help="Restrict per-paper stages to one arXiv ID"
	),
	config_path: Path | None = typer.Option(None, "--config", help="Path to config.yaml"),
	verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
	"""Run the pipeline, reusing cached artifacts for stages before --from."""
	_setup_logging(verbose)
	load_dotenv()

	if from_stage not in STAGE_ORDER:
		console.print(f"[red]Unknown stage {from_stage!r}. Known: {', '.join(STAGE_ORDER)}[/red]")
		raise typer.Exit(2)
	if through is not None and (
		through not in STAGE_ORDER or STAGE_ORDER.index(through) < STAGE_ORDER.index(from_stage)
	):
		console.print("[red]--through must name a stage at or after --from.[/red]")
		raise typer.Exit(2)

	run_id = run_id or new_run_id()
	ctx = _build_context(run_id, config_path, paper)
	console.print(f"[bold]Run {run_id}[/bold]  starting from [cyan]{from_stage}[/cyan]")

	start_index = STAGE_ORDER.index(from_stage)
	stop_index = STAGE_ORDER.index(through) + 1 if through else len(STAGE_ORDER)
	planned = [s for s in STAGE_ORDER[start_index:stop_index] if s in STAGES]
	if not planned:
		console.print(
			f"[yellow]No implemented stages at or after {from_stage!r}. "
			f"Implemented so far: {', '.join(STAGES)}.[/yellow]"
		)
		raise typer.Exit(1)

	storage = _storage(ctx)
	progress = ProgressLog(ctx.paths)
	progress.plan(planned, paper=paper)
	storage.record(status="running")
	name = planned[0]
	try:
		for name in planned:
			stage = STAGES[name](ctx)
			console.rule(f"[bold cyan]{name}")
			progress.start(name)
			# The catalogue follows the run live: a row as the stage starts, a
			# refresh every storage.live_interval_s while it runs (calls and cost so
			# far), and one as it ends. Files go up once, at the end.
			with storage.live(name):
				stage.run()
			progress.done(name)
			storage.record(status="running", last_stage=name)
	except BudgetExceeded as e:
		progress.failed(name, str(e), reason="budget")
		progress.stopped("budget", str(e))
		console.print(f"[red bold]Budget exceeded:[/red bold] {e}")
		ctx.tracker.write_report(ctx.paths.cost_report_json)
		_sync(storage, "budget", str(e), name)
		raise typer.Exit(3) from e
	except MissingAPIKey as e:
		# Configuration problem, not a bug - a stack trace here is just noise.
		progress.failed(name, str(e), reason="credentials")
		progress.stopped("failed", str(e))
		console.print(f"[red bold]Missing credentials:[/red bold] {e}")
		ctx.tracker.write_report(ctx.paths.cost_report_json)
		_sync(storage, "failed", str(e), name)
		raise typer.Exit(2) from e
	except StageError as e:
		progress.failed(name, str(e))
		progress.stopped("failed", str(e))
		console.print(f"[red bold]Stage failed:[/red bold] {e}")
		ctx.tracker.write_report(ctx.paths.cost_report_json)
		_sync(storage, "failed", str(e), name)
		raise typer.Exit(1) from e
	except KeyboardInterrupt:
		progress.stopped("interrupted", f"Interrupted during {name}")
		_sync(storage, "interrupted", f"Interrupted during {name}", name)
		raise
	except Exception as e:
		# A bug rather than a stage's own failure. The traceback still prints;
		# the log and the catalogue only need to stop saying the run is running.
		progress.failed(name, f"{type(e).__name__}: {e}")
		progress.stopped("failed", f"{type(e).__name__}: {e}")
		_sync(storage, "failed", f"{type(e).__name__}: {e}", name)
		raise

	progress.finished()
	report = ctx.tracker.write_report(ctx.paths.cost_report_json)
	_print_cost(report)
	console.print(f"[green]Artifacts in {ctx.paths.root}[/green]")

	# A prior package may exist on disk. A new --through script invocation has
	# not covered that fetch window, regardless of what an earlier run left.
	advanced = _advance_window(ctx, paper) if "package" in planned else None
	if advanced is not None:
		console.print(f"[green]Next run's window starts at {advanced:%Y-%m-%d %H:%M} UTC[/green]")
	_sync(storage, "succeeded", None, planned[-1])


def _storage(ctx: StageContext):
	from .storage import RunStorage

	return RunStorage(ctx.config, ctx.paths)


def _sync(storage, status: str, message: str | None, last_stage: str | None) -> None:
	"""Copy the run out at the end of an invocation. Never raises: a run that
	produced an episode has not failed because the archive was unreachable."""
	try:
		rep = storage.sync(status=status, message=message, last_stage=last_stage)
	except Exception as e:  # belt and braces - RunStorage already catches
		console.print(f"[yellow]Run storage sync failed: {e}[/yellow]")
		return
	finally:
		storage.close()
	_print_sync(rep)


def _print_sync(rep) -> None:
	parts = []
	if rep.archive == "ok":
		parts.append(
			f"archive: {rep.uploaded} uploaded ({rep.uploaded_bytes / 1e6:.1f} MB), "
			f"{rep.skipped} unchanged"
		)
	elif rep.archive != "off":
		parts.append(f"archive: {rep.archive}")
	if rep.database != "off":
		parts.append(f"database: {rep.database}")
	if parts:
		style = "green" if {rep.archive, rep.database} <= {"ok", "off"} else "yellow"
		console.print(f"[{style}]Run storage - {'; '.join(parts)}[/{style}]")


def _advance_window(ctx: StageContext, paper: str | None):
	"""Move `state.json` forward, but only after a run that earned it.

	What earns it is a **packaged episode covering a real fetch window** - not the
	stage this invocation happened to start from. That distinction cost a week:
	the 2026-08-19 episode was finished with `--from script` after an API outage,
	the marker stayed where it was, and the next window opened at fourteen days
	and three thousand papers instead of seven and two thousand (D38).

	A `--paper` rebuild is still excluded: it covers one paper, not a window.

	It moves to the newest submission the fetch actually saw, not to now and not
	to the requested window end: the minutes a run spends in the LLM stages, and
	the hours arXiv's index runs behind, would otherwise become permanent holes in
	coverage (D31).

	**Forward only.** Re-rendering an old run must not drag the marker back over
	windows that have since been covered, and re-rendering the newest one must be
	a no-op rather than a rewind.

	The same run also records the papers it used, so a later window that overlaps
	this one cannot give any of them a second segment (D32).
	"""
	from .state import (
		advance_episode_number,
		last_successful_run,
		mark_covered,
		mark_successful_run,
	)

	if paper:
		return None
	if not PackageStage(ctx).is_complete():
		return None
	end = FetchStage(ctx).window_end()
	if end is None:
		return None
	current = last_successful_run()
	if current is not None and end <= current:
		# An older or already-recorded window. Its papers are still worth adding
		# to the ledger, which is a set and cannot go backwards.
		end = None

	else:
		mark_successful_run(end)
		# Only a run that moved the marker gets a number, so re-rendering an old
		# episode cannot burn the next one's.
		console.print(f"[green]Packaged as episode {advance_episode_number()}[/green]")

	try:
		used = [m.arxiv_id for m in ScriptStage(ctx).load().segments]
	except Exception as e:  # a packaged run without a readable script is odd, not fatal
		console.print(f"[yellow]Could not record which papers this episode used ({e})[/yellow]")
		used = []
	if used:
		mark_covered(used, run_id=ctx.paths.run_id)
		console.print(f"[green]Recorded {len(used)} paper(s) as covered[/green]")
	return end


@app.command()
def sync(
	run_id: str = typer.Option(..., "--run", help="Run ID (YYYY-MM-DD)"),
	archive: bool = typer.Option(True, "--archive/--no-archive", help="Upload files"),
	database: bool = typer.Option(True, "--database/--no-database", help="Write the catalogue"),
	config_path: Path | None = typer.Option(None, "--config", help="Path to config.yaml"),
) -> None:
	"""Copy a run directory to the archive bucket and the run database.

	Safe to repeat: unchanged files are not re-uploaded and the run's database
	rows are replaced, not appended. Use it to back-fill runs from before
	storage was configured, or to retry a sync that failed at the end of a run.
	"""
	from .storage import RunStorage

	_setup_logging(False)
	load_dotenv()
	config = load_config(config_path)
	paths = RunPaths(run_id)
	if not paths.exists():
		console.print(f"[red]No run directory at {paths.root}[/red]")
		raise typer.Exit(1)
	storage = RunStorage(config, paths, archive=archive, database=database)
	try:
		rep = storage.sync()
	finally:
		storage.close()
	_print_sync(rep)
	if "error" in (rep.archive, rep.database) or "skipped" in (rep.archive, rep.database):
		raise typer.Exit(1)


@app.command()
def pull(
	run_id: str = typer.Option(..., "--run", help="Run ID (YYYY-MM-DD)"),
	only: list[str] = typer.Option(
		None, "--only", help="Path prefix inside the run, repeatable (e.g. --only output/)"
	),
	config_path: Path | None = typer.Option(None, "--config", help="Path to config.yaml"),
) -> None:
	"""Download an archived run into runs/<id>/, so `--from <stage>` can replay it."""
	from .storage import BlobStore, StorageNotConfigured

	_setup_logging(False)
	load_dotenv()
	config = load_config(config_path)
	try:
		blobs = BlobStore.from_env(config.storage.prefix)
	except StorageNotConfigured as e:
		console.print(f"[red]{e}[/red]")
		raise typer.Exit(2) from e
	paths = RunPaths(run_id)
	n = blobs.pull(run_id, paths.root, only or None)
	if n == 0 and not paths.exists():
		console.print(f"[red]Nothing archived under {blobs.key(run_id, '')}[/red]")
		raise typer.Exit(1)
	console.print(f"[green]{n} file(s) written to {paths.root}[/green]")


@app.command("storage-check")
def storage_check(
	config_path: Path | None = typer.Option(None, "--config", help="Path to config.yaml"),
) -> None:
	"""Check the archive bucket and run database credentials, and create the
	database tables. Spends nothing."""
	from .storage import BlobStore, StorageNotConfigured, db

	_setup_logging(False)
	load_dotenv()
	config = load_config(config_path)
	ok = True
	try:
		blobs = BlobStore.from_env(config.storage.prefix)
		blobs.check()
		console.print(f"[green]Archive: bucket {blobs.bucket!r} is reachable[/green]")
	except StorageNotConfigured as e:
		ok = False
		console.print(f"[yellow]Archive: not configured ({e})[/yellow]")
	except Exception as e:
		ok = False
		console.print(f"[red]Archive: {type(e).__name__}: {e}[/red]")
	try:
		conn = db.connect()
		db.migrate(conn)
		n = conn.query("SELECT count(*) FROM runs")[0][0]
		version = conn.query("SHOW server_version")[0][0]
		conn.close()
		console.print(
			f"[green]Database: Postgres {version} via {conn.kind}, tables ready, {n} run(s)[/green]"
		)
	except StorageNotConfigured as e:
		ok = False
		console.print(f"[yellow]Database: not configured ({e})[/yellow]")
	except Exception as e:
		ok = False
		console.print(f"[red]Database: {type(e).__name__}: {e}[/red]")
	if not ok:
		raise typer.Exit(1)


state_app = typer.Typer(
	add_completion=False,
	help="Show, import or correct the shared fetch window, episode number and ledger.",
)
app.add_typer(state_app, name="state")


def _print_state(st) -> None:
	last = st.last_successful_run()
	n = st.episode_number()
	covered = st.covered_papers()
	console.print(f"[bold]State[/bold] in {st.describe()}")
	start = last.isoformat() if last else "(none: fallback window)"
	console.print(f"  next window starts  {start}")
	console.print(f"  next episode        {n if n is not None else '1 (unset)'}")
	console.print(f"  papers covered      {len(covered)}")


@state_app.command("show")
def state_show() -> None:
	"""Print the state the next run will use, and where it lives."""
	from .state import StateUnavailable, open_state

	load_dotenv()
	try:
		st = open_state()
	except StateUnavailable as e:
		console.print(f"[red]{e}[/red]")
		raise typer.Exit(1) from e
	try:
		_print_state(st)
	finally:
		st.close()


@state_app.command("import")
def state_import(
	file: Path | None = typer.Option(
		None, "--file", help="A state.json to fold in (default: ./state.json if present)"
	),
	catalogue: bool = typer.Option(
		True,
		"--catalogue/--no-catalogue",
		help="Also fold in what the run catalogue shows was packaged",
	),
	dry_run: bool = typer.Option(False, "--dry-run", help="Show what would change"),
) -> None:
	"""Move existing state into the run database.

	Merges, never rewinds: the window marker only moves later, the episode
	number only up, the ledger only grows. Safe to run on every machine that
	has an old state.json, in any order.
	"""
	from .state import (
		STATE_PATH,
		DatabaseState,
		StateUnavailable,
		history_from_catalogue,
		history_from_file,
		merge_into,
	)

	load_dotenv()
	try:
		st = DatabaseState.connect()
	except StateUnavailable as e:
		console.print(f"[red]{e}[/red]")
		raise typer.Exit(1) from e
	sources: list[tuple[str, dict]] = []
	path = file or STATE_PATH
	if path.exists():
		sources.append((str(path), history_from_file(path)))
	elif file is not None:
		console.print(f"[red]{file} does not exist[/red]")
		raise typer.Exit(1)
	if catalogue:
		sources.append(("run catalogue", history_from_catalogue(st.conn)))
	try:
		for name, h in sources:
			w = h["window"]
			console.print(
				f"[bold]{name}[/bold]: window {w.isoformat() if w else '-'}, "
				f"next episode {h['next_episode'] or '-'}, {len(h['covered'])} covered"
			)
			if dry_run:
				continue
			changed = merge_into(st, window=w, next_episode=h["next_episode"], covered=h["covered"])
			console.print(f"  [green]applied: {changed or 'nothing new'}[/green]")
		_print_state(st)
	finally:
		st.close()


@state_app.command("set")
def state_set(
	episode: int | None = typer.Option(None, "--episode", help="Number the next episode gets"),
	window: str | None = typer.Option(
		None, "--window", help="Where the next fetch window starts (ISO time, UTC)"
	),
) -> None:
	"""Correct the shared state by hand. Unlike import, this can move it back."""
	from datetime import UTC, datetime

	from .state import StateUnavailable, open_state

	load_dotenv()
	if episode is None and window is None:
		console.print("[yellow]Nothing to set: pass --episode and/or --window[/yellow]")
		raise typer.Exit(1)
	try:
		st = open_state()
	except StateUnavailable as e:
		console.print(f"[red]{e}[/red]")
		raise typer.Exit(1) from e
	try:
		if episode is not None:
			if episode < 1:
				raise typer.BadParameter("--episode must be 1 or more")
			st.set_episode_number(episode)
		if window is not None:
			when = datetime.fromisoformat(window)
			st.mark_successful_run(when if when.tzinfo else when.replace(tzinfo=UTC))
		_print_state(st)
	finally:
		st.close()


@app.command()
def monitor(
	run_id: str = typer.Option(..., "--run", help="Run ID (YYYY-MM-DD)"),
	out: Path | None = typer.Option(
		None, "--out", help="Write one JSON file per dashboard row here, plus writes.json"
	),
	config_path: Path | None = typer.Option(None, "--config", help="Path to config.yaml"),
) -> None:
	"""Snapshot a run's stage progress and cost for the run dashboard.

	Prints the snapshot as JSON. With --out, also writes the rows the dashboard
	stores (data/pipeline/runs/<run>, data/pipeline/stages/<run>__<stage>) as files, and lists
	them in writes.json for whoever publishes them.
	"""
	config = load_config(config_path)
	paths = RunPaths(run_id)
	if not paths.root.exists():
		console.print(f"[red]No run directory at {paths.root}[/red]")
		raise typer.Exit(1)
	snap = snapshot(
		run_id,
		stage_targets=config.budget.stage_targets_usd,
		ceiling_usd=config.budget.ceiling_usd,
	)
	if out is not None:
		plan = write_rows(snap, out)
		console.print(f"[green]{len(plan)} row(s) written under {out}[/green]", highlight=False)
	else:
		print(json.dumps(snap, indent=2, default=str))


@app.command()
def cost(
	run_id: str | None = typer.Option(None, "--run", help="Run ID (default: today)"),
) -> None:
	"""Print the cost report for a run."""
	from .schemas import CostReport

	paths = RunPaths(run_id or new_run_id())
	if not paths.cost_report_json.exists():
		console.print(f"[red]No cost report at {paths.cost_report_json}[/red]")
		raise typer.Exit(1)
	_print_cost(CostReport.model_validate(read_json(paths.cost_report_json)))


@app.command()
def review(
	run_id: str | None = typer.Option(None, "--run", help="Run ID (default: today)"),
	config_path: Path | None = typer.Option(None, "--config", help="Path to config.yaml"),
) -> None:
	"""Inspect story beats and pacing, without making any API calls."""
	from .editorial import pacing_report
	from .schemas import ScriptResult, VoiceResult

	paths = RunPaths(run_id or new_run_id())
	script_path = paths.stage_dir("script") / "script.json"
	if not script_path.exists():
		console.print("[red]No script found. Run through the script stage first.[/red]")
		raise typer.Exit(1)
	script = ScriptResult.model_validate(read_json(script_path))
	voice_path = paths.stage_dir("voice") / "voice.json"
	voice = VoiceResult.model_validate(read_json(voice_path)) if voice_path.exists() else None
	if voice and voice.generated_at < script.generated_at:
		console.print("[yellow]The script is newer than the audio; timing is estimated.[/yellow]")
		voice = None
	cfg = load_config(config_path)
	report = pacing_report(
		script, voice, scene_gap=cfg.tts.scene_gap_seconds, bridge_gap=cfg.tts.bridge_pause_seconds
	)
	write_json(paths.root / "pacing.json", report)
	table = Table(title=f"Edit review · {report['timing']} · {report['duration_seconds']:.1f}s")
	for title in ("Part", "Scene", "Beat", "Visual", "Seconds", "Timing"):
		table.add_column(title)
	for row in report["scenes"]:
		table.add_row(
			row["part"],
			row["scene"],
			row["beat"] or "—",
			row["visual"],
			f"{row['duration_seconds']:.1f}",
			row["timing"],
		)
	console.print(table)
	for issue in report["issues"]:
		console.print(f"[yellow]{issue['part']}/{issue['scene']}:[/yellow] {issue['message']}")
	if not report["issues"]:
		console.print("[green]No pacing flags. Watch the render to judge the edit.[/green]")


@app.command()
def demo(
	output: Path = typer.Option(Path("demos/out/editorial"), "--output"),
	height: int = typer.Option(720, "--height", min=180, max=2160),
	narrate: bool = typer.Option(
		False, "--narrate", help="Use configured TTS (billed); default is silent"
	),
) -> None:
	"""Render a self-contained style preview; no research or LLM calls."""
	from .demo import render_demo

	_setup_logging(False)
	load_dotenv()
	if height % 2 or round(height * 16 / 9) % 2:
		console.print("[red]Choose an even 16:9 resolution, such as 360, 720, or 1080.[/red]")
		raise typer.Exit(2)
	try:
		path = render_demo(output.resolve(), height, narrate=narrate)
	except (StageError, BudgetExceeded) as e:
		console.print(f"[red]{e}[/red]")
		raise typer.Exit(1) from e
	console.print(
		f"[green]{'Narrated' if narrate else 'Silent'} illustrative preview: {path}[/green]"
	)


@app.command()
def youtube_auth(
	client_secrets: Path | None = typer.Option(
		None, "--client-secrets", help="Google OAuth client JSON. Defaults to env vars."
	),
	port: int = typer.Option(0, "--port", help="Local callback port (0 = pick one)"),
) -> None:
	"""Run the one-time interactive OAuth flow and print a refresh token.

	Every later run is non-interactive: Stage 10 exchanges the refresh token for
	an access token itself. Store the printed value as a secret - it is a
	long-lived credential for the channel.
	"""
	_setup_logging(False)
	load_dotenv()

	from .youtube import ENV_CLIENT_ID, ENV_CLIENT_SECRET, SCOPE

	try:
		from google_auth_oauthlib.flow import InstalledAppFlow
	except ImportError:
		# The escape matters: rich would otherwise read [youtube] as markup and
		# print an install command that does not install anything.
		console.print(
			r"[red]This needs the google client libraries:[/red] uv pip install -e '.\[youtube]'"
		)
		raise typer.Exit(2) from None

	if client_secrets:
		if not client_secrets.exists():
			console.print(f"[red]No client secrets file at {client_secrets}[/red]")
			raise typer.Exit(2)
		flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets), scopes=[SCOPE])
	else:
		import os

		cid, secret = os.environ.get(ENV_CLIENT_ID), os.environ.get(ENV_CLIENT_SECRET)
		if not cid or not secret:
			console.print(
				f"[red]Set {ENV_CLIENT_ID} and {ENV_CLIENT_SECRET} in .env, or pass "
				f"--client-secrets.[/red]"
			)
			raise typer.Exit(2)
		flow = InstalledAppFlow.from_client_config(
			{
				"installed": {
					"client_id": cid,
					"client_secret": secret,
					"auth_uri": "https://accounts.google.com/o/oauth2/auth",
					"token_uri": "https://oauth2.googleapis.com/token",
					"redirect_uris": ["http://localhost"],
				}
			},
			scopes=[SCOPE],
		)

	console.print(f"Requesting the [cyan]{SCOPE}[/cyan] scope. A browser window will open.")
	# access_type=offline + prompt=consent is what actually returns a refresh
	# token; without the prompt Google reuses a prior grant and omits it.
	creds = flow.run_local_server(port=port, access_type="offline", prompt="consent")

	if not creds.refresh_token:
		console.print(
			"[yellow]Google returned no refresh token. Revoke this app's access at "
			"https://myaccount.google.com/permissions and try again.[/yellow]"
		)
		raise typer.Exit(1)

	console.print("\n[green]Add this to .env (and to your CI secrets):[/green]")
	console.print(f"YOUTUBE_REFRESH_TOKEN={creds.refresh_token}")
	console.print(
		"\n[dim]Uploads stay locked to private until the Google Cloud project passes the "
		"YouTube API compliance audit.[/dim]"
	)


@app.command()
def shortlist(
	run_id: str | None = typer.Option(None, "--run", help="Run ID (default: today)"),
	limit: int = typer.Option(15, "--limit"),
) -> None:
	"""Show the shortlist from a completed run."""
	from .schemas import ShortlistResult

	paths = RunPaths(run_id or new_run_id())
	if not paths.shortlist_json.exists():
		console.print(f"[red]No shortlist at {paths.shortlist_json}[/red]")
		raise typer.Exit(1)

	result = ShortlistResult.model_validate(read_json(paths.shortlist_json))
	table = Table(title=f"Shortlist - {paths.run_id} ({result.total_candidates} candidates)")
	table.add_column("#", justify="right")
	table.add_column("Score", justify="right")
	table.add_column("arXiv ID")
	table.add_column("Title", max_width=64)
	for i, entry in enumerate(result.shortlist[:limit], 1):
		table.add_row(str(i), f"{entry.score.overall:.1f}", entry.paper.arxiv_id, entry.paper.title)
	console.print(table)


@app.command()
def rank(
	run_id: str | None = typer.Option(None, "--run", help="Run ID (default: today)"),
) -> None:
	"""Show the finalists and substitutes from a completed run."""
	from .schemas import EnrichResult, RankResult

	paths = RunPaths(run_id or new_run_id())
	rank_path = paths.stage_dir("rank") / "rank.json"
	if not rank_path.exists():
		console.print(f"[red]No ranking at {rank_path}[/red]")
		raise typer.Exit(1)

	result = RankResult.model_validate(read_json(rank_path))

	# Titles live in the enrich artifact; the ranking stores only IDs.
	titles: dict[str, str] = {}
	enrich_path = paths.enriched_dir / "enrich.json"
	if enrich_path.exists():
		enriched = EnrichResult.model_validate(read_json(enrich_path))
		titles = {p.arxiv_id: p.paper.title for p in enriched.papers}

	table = Table(title=f"Ranking - {paths.run_id}")
	table.add_column("#", justify="right")
	table.add_column("Role")
	table.add_column("arXiv ID")
	table.add_column("Subfield")
	table.add_column("Title", max_width=52)
	for entry in result.finalists:
		table.add_row(
			str(entry.rank),
			"[green]finalist[/green]",
			entry.arxiv_id,
			entry.subfield or "-",
			titles.get(entry.arxiv_id, ""),
		)
	for entry in result.substitutes:
		table.add_row(
			str(entry.rank),
			"[dim]substitute[/dim]",
			entry.arxiv_id,
			entry.subfield or "-",
			titles.get(entry.arxiv_id, ""),
			style="dim",
		)
	console.print(table)

	for entry in result.finalists:
		console.print(f"\n[bold]{entry.rank}. {entry.arxiv_id}[/bold]")
		console.print(f"  {entry.justification}")


def main() -> None:
	try:
		app()
	except KeyboardInterrupt:
		console.print("[yellow]Interrupted[/yellow]")
		sys.exit(130)


if __name__ == "__main__":
	main()
