// Tabloid runs: the live feed behind the run dashboard (D54).
//
//   POST /mcp/<ACCESS_TOKEN>   MCP endpoint; claude.ai adds it as a custom
//                              connector, and the dashboard artifact reads it
//   GET  /api/runs?limit=10    the same data as JSON, for a page hosted on
//   GET  /api/stages?runs=10   Cloudflare later (bearer ACCESS_TOKEN, or put
//   GET  /api/runs/<run_id>    these routes behind Cloudflare Access)
//   GET  /                     health check, no data
//
// The database credential is a Worker secret for a read-only role. Nothing
// here can write.

import { neon } from "@neondatabase/serverless";
import { mcp } from "./mcp.ts";
import { BadRequest, checkRunId, clampLimit, getRun, listRuns, listStages, type Sql } from "./queries.ts";

export interface Env {
	DATABASE_URL: string;
	ACCESS_TOKEN: string;
}

/** Compares in constant time, so the token cannot be guessed byte by byte. */
export function sameSecret(a: string, b: string): boolean {
	const enc = new TextEncoder();
	const x = enc.encode(a);
	const y = enc.encode(b);
	let diff = x.length ^ y.length;
	for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] ?? 0) ^ (y[i] ?? 0);
	return diff === 0;
}

const notFound = () => new Response("Not found", { status: 404 });

export async function route(request: Request, env: Env, sql: () => Sql): Promise<Response> {
	const url = new URL(request.url);
	const parts = url.pathname.split("/").filter(Boolean);
	const tokenOk = (t: string | undefined) =>
		!!env.ACCESS_TOKEN && env.ACCESS_TOKEN.length >= 32 && !!t && sameSecret(t, env.ACCESS_TOKEN);

	if (parts.length === 0) return new Response("tabloid-runs ok\n");

	if (parts[0] === "mcp") {
		// Unknown and wrong tokens look the same: a plain 404.
		if (parts.length !== 2 || !tokenOk(parts[1])) return notFound();
		return mcp(request, sql);
	}

	if (parts[0] === "api") {
		const bearer = request.headers.get("Authorization")?.replace(/^Bearer\s+/i, "");
		if (!tokenOk(bearer)) return new Response("Unauthorized", { status: 401 });
		if (request.method !== "GET") return new Response(null, { status: 405 });
		try {
			if (parts.length === 2 && parts[1] === "runs") {
				return Response.json(await listRuns(sql(), clampLimit(url.searchParams.get("limit") ?? undefined)));
			}
			if (parts.length === 2 && parts[1] === "stages") {
				return Response.json(await listStages(sql(), clampLimit(url.searchParams.get("runs") ?? undefined)));
			}
			if (parts.length === 3 && parts[1] === "runs") {
				const run = await getRun(sql(), checkRunId(parts[2]));
				return run ? Response.json(run) : notFound();
			}
		} catch (e) {
			if (e instanceof BadRequest) return new Response(e.message, { status: 400 });
			console.error("api", url.pathname, e);
			return new Response("The run database could not be read", { status: 502 });
		}
	}
	return notFound();
}

export default {
	async fetch(request: Request, env: Env): Promise<Response> {
		let cached: Sql | undefined;
		const sql = () => (cached ??= neon(env.DATABASE_URL) as unknown as Sql);
		return route(request, env, sql);
	},
} satisfies ExportedHandler<Env>;
