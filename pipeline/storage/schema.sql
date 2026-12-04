-- Tabloid run catalogue (D53). Plain Postgres, no extensions, so it runs on
-- Neon, Supabase or a local server alike. Every statement is idempotent:
-- `pipeline storage-check` applies this file on each call.
--
-- The run directory is the source of truth. Every table below is rebuilt from
-- runs/<id>/ by `pipeline sync`, so a row that drifts is fixed by syncing the
-- run again, never by hand.

CREATE TABLE IF NOT EXISTS runs (
	run_id            text PRIMARY KEY,
	-- running | succeeded | failed | budget | interrupted | partial
	status            text NOT NULL,
	last_stage        text,
	message           text,
	window_start      timestamptz,
	window_end        timestamptz,
	papers_fetched    integer,
	total_usd         numeric(10, 4) NOT NULL DEFAULT 0,
	ceiling_usd       numeric(10, 4),
	unpriced_calls    integer NOT NULL DEFAULT 0,
	episode_number    integer,
	title             text,
	duration_seconds  numeric(8, 2),
	-- From output/upload.json. Null until a real (non-dry-run) upload.
	video_id          text,
	video_url         text,
	publish_at        timestamptz,
	-- Where the archive lives: s3://<bucket>/<prefix>/<run_id>/
	archive_uri       text,
	archived_bytes    bigint,
	started_at        timestamptz,
	finished_at       timestamptz,
	created_at        timestamptz NOT NULL DEFAULT now(),
	updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS run_stages (
	run_id       text NOT NULL REFERENCES runs ON DELETE CASCADE,
	stage        text NOT NULL,
	position     smallint NOT NULL,
	-- pending | running | done | failed | interrupted | cached
	status       text NOT NULL,
	started_at   timestamptz,
	finished_at  timestamptz,
	calls        integer NOT NULL DEFAULT 0,
	cost_usd     numeric(10, 4) NOT NULL DEFAULT 0,
	target_usd   numeric(10, 4),
	message      text,
	PRIMARY KEY (run_id, stage)
);

-- One row per billed API call, mirrored from calls.jsonl.
CREATE TABLE IF NOT EXISTS calls (
	run_id        text NOT NULL REFERENCES runs ON DELETE CASCADE,
	seq           integer NOT NULL,
	ts            timestamptz NOT NULL,
	stage         text NOT NULL,
	provider      text NOT NULL,
	model         text NOT NULL,
	kind          text NOT NULL,
	input_units   bigint NOT NULL,
	output_units  bigint NOT NULL,
	cost_usd      numeric(12, 6) NOT NULL,
	unpriced      boolean NOT NULL DEFAULT false,
	PRIMARY KEY (run_id, seq)
);
CREATE INDEX IF NOT EXISTS calls_ts_idx ON calls (ts);

-- Only papers that made a shortlist. The full fetch (2,000+ abstracts a run)
-- stays in the archive as fetch/papers.jsonl: at ~2 KB a paper it would fill
-- a free-tier database in about a year.
CREATE TABLE IF NOT EXISTS papers (
	arxiv_id          text PRIMARY KEY,
	title             text NOT NULL,
	authors           text[] NOT NULL DEFAULT '{}',
	categories        text[] NOT NULL DEFAULT '{}',
	primary_category  text,
	submitted         timestamptz,
	abstract          text,
	pdf_url           text
);

CREATE TABLE IF NOT EXISTS run_papers (
	run_id            text NOT NULL REFERENCES runs ON DELETE CASCADE,
	arxiv_id          text NOT NULL REFERENCES papers,
	-- shortlisted | substitute | finalist | featured
	role              text NOT NULL,
	shortlist_score   numeric(4, 2),
	novelty           numeric(4, 2),
	interest          numeric(4, 2),
	visual_potential  numeric(4, 2),
	rationale         text,
	rank              smallint,
	-- Play order in the episode, 1-based. Null unless featured.
	segment_order     smallint,
	PRIMARY KEY (run_id, arxiv_id)
);
CREATE INDEX IF NOT EXISTS run_papers_arxiv_idx ON run_papers (arxiv_id);

-- Raw stage events from progress.jsonl, when the run wrote one.
CREATE TABLE IF NOT EXISTS stage_events (
	run_id      text NOT NULL REFERENCES runs ON DELETE CASCADE,
	seq         integer NOT NULL,
	ts          timestamptz NOT NULL,
	invocation  text,
	event       text NOT NULL,
	stage       text,
	payload     jsonb NOT NULL DEFAULT '{}',
	PRIMARY KEY (run_id, seq)
);

-- Every file in the archive. `key` is the object key in the bucket.
CREATE TABLE IF NOT EXISTS artifacts (
	run_id        text NOT NULL REFERENCES runs ON DELETE CASCADE,
	path          text NOT NULL,
	key           text NOT NULL,
	bytes         bigint NOT NULL,
	md5           text NOT NULL,
	content_type  text NOT NULL,
	uploaded_at   timestamptz,
	PRIMARY KEY (run_id, path)
);

-- Which code made the run (D55): `git describe` of the checkout, e.g.
-- v1.0.0, v1.0.0-3-gabc1234 (3 commits past the tag) or with -dirty for
-- uncommitted changes, and the full commit hash. Taken from the latest
-- invocation's plan event in progress.jsonl.
ALTER TABLE runs ADD COLUMN IF NOT EXISTS pipeline_version text;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS git_commit text;

-- Cross-run state shared by every machine that runs the pipeline (D55): the
-- fetch window marker and the next episode number. Not rebuilt by `pipeline
-- sync`: it is the one thing here that is not derived from a run directory.
CREATE TABLE IF NOT EXISTS pipeline_state (
	key         text PRIMARY KEY,
	value       text NOT NULL,
	updated_at  timestamptz NOT NULL DEFAULT now()
);

-- Papers that have had a segment in a packaged episode, so a later window
-- that overlaps cannot feature them again (D32).
CREATE TABLE IF NOT EXISTS covered_papers (
	arxiv_id    text PRIMARY KEY,
	run_id      text,
	covered_at  timestamptz NOT NULL DEFAULT now()
);

-- One line per run for a dashboard or a quick look in the SQL editor.
CREATE OR REPLACE VIEW run_summary AS
SELECT
	r.run_id,
	r.status,
	r.last_stage,
	r.episode_number,
	r.title,
	r.duration_seconds,
	r.total_usd,
	r.ceiling_usd,
	r.papers_fetched,
	r.video_url,
	r.archived_bytes,
	r.started_at,
	r.finished_at,
	r.updated_at,
	(
		SELECT array_agg(p.title ORDER BY rp.segment_order)
		FROM run_papers rp JOIN papers p USING (arxiv_id)
		WHERE rp.run_id = r.run_id AND rp.role = 'featured'
	) AS featured_titles,
	r.pipeline_version
FROM runs r;

CREATE OR REPLACE VIEW spend_by_month AS
SELECT
	date_trunc('month', ts)::date AS month,
	provider,
	stage,
	count(*) AS calls,
	sum(cost_usd) AS cost_usd
FROM calls
GROUP BY 1, 2, 3;
