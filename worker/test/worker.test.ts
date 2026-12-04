import assert from "node:assert/strict";
import { test } from "node:test";
import { route, type Env } from "../src/index.ts";
import type { Row, Sql } from "../src/queries.ts";

const TOKEN = "t".repeat(40);
const env: Env = { DATABASE_URL: "postgres://unused", ACCESS_TOKEN: TOKEN };

/** A fake Neon: answers by which table the query reads, and keeps the params. */
function fakeSql(tables: Record<string, Row[]>) {
	const seen: { text: string; values: unknown[] }[] = [];
	const sql: Sql = async (strings, ...values) => {
		const text = strings.join("$");
		seen.push({ text, values });
		const table = Object.keys(tables).find((t) => new RegExp(`FROM ${t}\\b`).test(text));
		return table ? tables[table] : [];
	};
	return { sql: () => sql, seen };
}

const db = fakeSql({
	runs: [{ run_id: "2026-12-04", status: "running" }],
	run_stages: [{ stage: "fetch", position: 0, status: "done" }],
	calls: [{ provider: "anthropic", calls: 3, cost_usd: 0.4 }],
	stage_events: [],
});

const rpc = (body: unknown, token = TOKEN) =>
	new Request(`https://w.example/mcp/${token}`, {
		method: "POST",
		headers: { "content-type": "application/json" },
		body: JSON.stringify(body),
	});

test("a wrong or missing token is a 404 with no data", async () => {
	for (const path of ["/mcp", "/mcp/nope", `/mcp/${TOKEN}x`]) {
		const res = await route(new Request(`https://w.example${path}`, { method: "POST" }), env, db.sql);
		assert.equal(res.status, 404);
	}
	const api = await route(new Request("https://w.example/api/runs"), env, db.sql);
	assert.equal(api.status, 401);
});

test("a short configured token refuses everything", async () => {
	const res = await route(rpc({ jsonrpc: "2.0", id: 1, method: "ping" }, "short"), { ...env, ACCESS_TOKEN: "short" }, db.sql);
	assert.equal(res.status, 404);
});

test("initialize, the initialized notification and tools/list", async () => {
	let res = await route(
		rpc({ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-06-18" } }),
		env,
		db.sql,
	);
	const init: any = await res.json();
	assert.equal(init.result.protocolVersion, "2025-06-18");
	assert.ok(init.result.capabilities.tools);

	res = await route(rpc({ jsonrpc: "2.0", method: "notifications/initialized" }), env, db.sql);
	assert.equal(res.status, 202);

	res = await route(rpc({ jsonrpc: "2.0", id: 2, method: "tools/list" }), env, db.sql);
	const list: any = await res.json();
	assert.deepEqual(list.result.tools.map((t: any) => t.name), ["list_runs", "list_stages", "get_run"]);
});

test("list_runs and get_run return structured content", async () => {
	let res = await route(
		rpc({ jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "list_runs", arguments: { limit: 500 } } }),
		env,
		db.sql,
	);
	const runs: any = await res.json();
	assert.equal(runs.result.structuredContent.runs[0].run_id, "2026-12-04");
	assert.equal(db.seen.at(-1)!.values[0], 50); // the limit is capped

	res = await route(
		rpc({ jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: "get_run", arguments: { run_id: "2026-12-04" } } }),
		env,
		db.sql,
	);
	const run: any = await res.json();
	assert.equal(run.result.structuredContent.stages[0].stage, "fetch");
	assert.equal(run.result.structuredContent.providers[0].cost_usd, 0.4);
});

test("bad arguments are tool errors, not crashes, and reach no query", async () => {
	const before = db.seen.length;
	const res = await route(
		rpc({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "get_run", arguments: { run_id: "x'; drop table runs" } } }),
		env,
		db.sql,
	);
	const out: any = await res.json();
	assert.equal(out.result.isError, true);
	assert.equal(db.seen.length, before);
});

test("the JSON API serves the same queries behind the bearer token", async () => {
	const res = await route(
		new Request("https://w.example/api/runs/2026-12-04", { headers: { Authorization: `Bearer ${TOKEN}` } }),
		env,
		db.sql,
	);
	assert.equal(res.status, 200);
	const body: any = await res.json();
	assert.equal(body.run.run_id, "2026-12-04");
});
