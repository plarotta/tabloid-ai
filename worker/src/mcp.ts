// A minimal, stateless MCP server over Streamable HTTP: JSON-RPC in a POST,
// one JSON reply, no sessions and no SSE. That is all a read-only connector
// needs, and it keeps the Worker free of an SDK.

import { BadRequest, checkRunId, clampLimit, getRun, listRuns, listStages, type Sql } from "./queries.ts";

const PROTOCOLS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];

export const TOOLS = [
	{
		name: "list_runs",
		title: "List pipeline runs",
		description:
			"The latest Tabloid pipeline runs, newest first: status, last stage, spend " +
			"against the ceiling, episode title and featured papers.",
		inputSchema: {
			type: "object",
			properties: {
				limit: { type: "integer", minimum: 1, maximum: 50, description: "Default 10" },
			},
			additionalProperties: false,
		},
		annotations: { readOnlyHint: true, openWorldHint: false },
	},
	{
		name: "list_stages",
		title: "List stages of recent runs",
		description:
			"Every stage of the latest Tabloid runs: status, calls, cost against its " +
			"soft target, seconds taken (counting up while running) and attempts.",
		inputSchema: {
			type: "object",
			properties: {
				runs: { type: "integer", minimum: 1, maximum: 50, description: "How many runs back. Default 10" },
			},
			additionalProperties: false,
		},
		annotations: { readOnlyHint: true, openWorldHint: false },
	},
	{
		name: "get_run",
		title: "Get one run",
		description:
			"One Tabloid pipeline run in full: every stage with status, timing, calls " +
			"and cost against its target; spend by provider; the latest stage events.",
		inputSchema: {
			type: "object",
			properties: {
				run_id: { type: "string", description: "The run id, e.g. 2026-12-04" },
			},
			required: ["run_id"],
			additionalProperties: false,
		},
		annotations: { readOnlyHint: true, openWorldHint: false },
	},
] as const;

type Msg = { jsonrpc?: string; id?: string | number | null; method?: string; params?: any };

const ok = (id: Msg["id"], result: unknown) => ({ jsonrpc: "2.0", id, result });
const fail = (id: Msg["id"], code: number, message: string) => ({
	jsonrpc: "2.0",
	id: id ?? null,
	error: { code, message },
});

function toolResult(data: unknown) {
	return {
		content: [{ type: "text", text: JSON.stringify(data) }],
		structuredContent: data,
	};
}

async function callTool(sql: Sql, name: string, args: Record<string, unknown>) {
	if (name === "list_runs") return listRuns(sql, clampLimit(args.limit));
	if (name === "list_stages") return listStages(sql, clampLimit(args.runs));
	if (name === "get_run") {
		const run = await getRun(sql, checkRunId(args.run_id));
		if (!run) throw new BadRequest(`No run ${String(args.run_id)}`);
		return run;
	}
	throw new BadRequest(`Unknown tool ${name}`);
}

async function handle(sql: () => Sql, msg: Msg): Promise<object | null> {
	if (!msg || msg.jsonrpc !== "2.0" || typeof msg.method !== "string") {
		return fail(msg?.id, -32600, "Invalid request");
	}
	const isNotification = msg.id === undefined;
	switch (msg.method) {
		case "initialize": {
			const asked = msg.params?.protocolVersion;
			return ok(msg.id, {
				protocolVersion: PROTOCOLS.includes(asked) ? asked : PROTOCOLS[0],
				capabilities: { tools: { listChanged: false } },
				serverInfo: { name: "tabloid-runs", title: "Tabloid runs", version: "1.0.0" },
				instructions:
					"Read-only status and spend of the Tabloid episode pipeline's runs.",
			});
		}
		case "ping":
			return ok(msg.id, {});
		case "tools/list":
			return ok(msg.id, { tools: TOOLS });
		case "tools/call": {
			const name = String(msg.params?.name ?? "");
			try {
				const data = await callTool(sql(), name, msg.params?.arguments ?? {});
				return ok(msg.id, toolResult(data));
			} catch (e) {
				if (e instanceof BadRequest) {
					// A tool error the model or page can read, per the spec.
					return ok(msg.id, {
						content: [{ type: "text", text: e.message }],
						isError: true,
					});
				}
				console.error("tools/call", name, e);
				return fail(msg.id, -32603, "The run database could not be read");
			}
		}
		default:
			if (isNotification) return null; // notifications/initialized and friends
			return fail(msg.id, -32601, `Method not found: ${msg.method}`);
	}
}

export async function mcp(request: Request, sql: () => Sql): Promise<Response> {
	if (request.method === "GET") {
		// No server-initiated stream: the spec's answer is 405.
		return new Response(null, { status: 405, headers: { Allow: "POST" } });
	}
	if (request.method === "DELETE") return new Response(null, { status: 204 });
	if (request.method !== "POST") return new Response(null, { status: 405 });

	let body: unknown;
	try {
		body = await request.json();
	} catch {
		return Response.json(fail(null, -32700, "Parse error"), { status: 400 });
	}
	const batch = Array.isArray(body);
	const msgs = (batch ? body : [body]) as Msg[];
	const replies = (await Promise.all(msgs.map((m) => handle(sql, m)))).filter(
		(r): r is object => r !== null,
	);
	if (replies.length === 0) return new Response(null, { status: 202 });
	return Response.json(batch ? replies : replies[0]);
}
