// The only SQL the Worker runs. Both front doors (/mcp for the claude.ai
// connector, /api for a Cloudflare-hosted page later) call these, so a move
// changes how the page reaches the data and nothing about the data.
//
// Postgres numerics arrive from Neon as strings; every money column is cast to
// float8 here so callers get numbers.

export type Row = Record<string, unknown>;
export type Sql = (strings: TemplateStringsArray, ...values: unknown[]) => Promise<Row[]>;

export const RUN_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

export class BadRequest extends Error {}

export function clampLimit(value: unknown, fallback = 10, max = 50): number {
	const n = typeof value === "string" ? Number(value) : value;
	if (n === undefined || n === null || n === "") return fallback;
	if (typeof n !== "number" || !Number.isInteger(n) || n < 1) {
		throw new BadRequest("limit must be a whole number from 1");
	}
	return Math.min(n, max);
}

export function checkRunId(value: unknown): string {
	if (typeof value !== "string" || !RUN_ID.test(value)) {
		throw new BadRequest("run_id must look like 2026-12-04");
	}
	return value;
}

/** The latest runs, newest first: one line each, in the dashboard's shape. */
export async function listRuns(sql: Sql, limit: number) {
	const runs = await sql`
		SELECT r.run_id, r.status, r.last_stage, r.message,
			r.total_usd::float8 AS total_usd, r.ceiling_usd::float8 AS ceiling_usd,
			r.unpriced_calls, r.papers_fetched, r.episode_number, r.title,
			r.video_url, r.started_at, r.finished_at, r.updated_at,
			(SELECT s.stage FROM run_stages s
				WHERE s.run_id = r.run_id AND s.status = 'running'
				ORDER BY s.position DESC LIMIT 1) AS current_stage,
			(SELECT count(*)::int FROM run_stages s
				WHERE s.run_id = r.run_id AND s.status IN ('done', 'cached')) AS stages_done,
			(SELECT count(*)::int FROM run_stages s WHERE s.run_id = r.run_id) AS stages_total,
			(SELECT count(*)::int FROM calls c WHERE c.run_id = r.run_id) AS calls,
			rs.featured_titles
		FROM runs r LEFT JOIN run_summary rs USING (run_id)
		ORDER BY coalesce(r.started_at, r.updated_at) DESC
		LIMIT ${limit}`;
	return { as_of: new Date().toISOString(), runs };
}

/** Every stage of the latest runs, for the stage list. `seconds` of a stage
 * still running counts up to now; `attempts` is how many times it started. */
export async function listStages(sql: Sql, runs: number) {
	const stages = await sql`
		SELECT s.run_id || '__' || s.stage AS id, s.run_id, s.stage,
			s.position AS "order", s.status, s.calls,
			s.cost_usd::float8 AS cost_usd, s.target_usd::float8 AS target_usd,
			s.message, s.started_at, s.finished_at,
			extract(epoch FROM coalesce(s.finished_at,
				CASE WHEN s.status = 'running' THEN now() END) - s.started_at)::float8
				AS seconds,
			(SELECT count(*)::int FROM stage_events e
				WHERE e.run_id = s.run_id AND e.stage = s.stage AND e.event = 'start')
				AS attempts
		FROM run_stages s
		WHERE s.run_id IN (
			SELECT run_id FROM runs
			ORDER BY coalesce(started_at, updated_at) DESC LIMIT ${runs})
		ORDER BY s.run_id DESC, s.position`;
	return { as_of: new Date().toISOString(), stages };
}

/** One run in full: its row, every stage, spend by provider, recent events. */
export async function getRun(sql: Sql, runId: string, events = 30) {
	const [runs, stages, providers, recent] = await Promise.all([
		sql`
			SELECT run_id, status, last_stage, message, window_start, window_end,
				papers_fetched, total_usd::float8 AS total_usd,
				ceiling_usd::float8 AS ceiling_usd, unpriced_calls, episode_number,
				title, duration_seconds::float8 AS duration_seconds, video_url,
				publish_at, archive_uri, archived_bytes, started_at, finished_at,
				updated_at
			FROM runs WHERE run_id = ${runId}`,
		sql`
			SELECT stage, position, status, started_at, finished_at, calls,
				cost_usd::float8 AS cost_usd, target_usd::float8 AS target_usd, message
			FROM run_stages WHERE run_id = ${runId}
			ORDER BY position`,
		sql`
			SELECT provider, count(*)::int AS calls, sum(cost_usd)::float8 AS cost_usd,
				max(ts) AS last_call_at
			FROM calls WHERE run_id = ${runId}
			GROUP BY provider ORDER BY 3 DESC`,
		sql`
			SELECT seq, ts, event, stage, payload
			FROM stage_events WHERE run_id = ${runId}
			ORDER BY seq DESC LIMIT ${events}`,
	]);
	if (runs.length === 0) return null;
	return {
		as_of: new Date().toISOString(),
		run: runs[0],
		stages,
		providers,
		events: recent,
	};
}
