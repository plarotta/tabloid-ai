# tabloid-runs Worker

The live feed behind the run dashboard (D54). It reads the run catalogue in
Neon with a read-only login and serves it two ways:

- **`/mcp/<ACCESS_TOKEN>`**: an MCP server. Added to claude.ai as a custom
  connector named **Tabloid runs**, it is what the dashboard artifact polls.
  claude.ai pages cannot `fetch()` other sites, but they can call the viewer's
  connectors. Tools: `list_runs`, `list_stages`, `get_run`, all read-only.
- **`/api/...`**: the same queries as JSON behind a bearer token, for when the
  dashboard moves onto Cloudflare itself.

The pipeline keeps the catalogue current while it runs: a row when each stage
starts, a refresh every `storage.live_interval_s` (30 s), and one as it ends.

Free plan: 100,000 requests a day and 10 ms CPU a request; time waiting on Neon
does not count. A dashboard tab polling every 15 s uses ~5,800 a day.

## Deploy (once, ~10 minutes)

You need Node 20+ and the Cloudflare account that holds the R2 bucket.

1. **A read-only database login.** In the Neon console, open the SQL editor on
   the Tabloid database and run [`readonly-role.sql`](readonly-role.sql) after
   replacing the password with a long random one. Then build its connection
   string: take your normal one from Connect and swap in
   `dashboard_ro:<that password>`.

2. **Install and sign in.**
   ```sh
   cd worker
   npm install
   npx wrangler login
   ```

3. **Secrets.** Each command prompts for the value, which never lands in a file.
   ```sh
   npx wrangler secret put DATABASE_URL    # the dashboard_ro string from step 1
   openssl rand -hex 32                    # copy this output...
   npx wrangler secret put ACCESS_TOKEN    # ...and paste it here
   ```
   The first `secret put` offers to create the Worker: say yes.

4. **Deploy.**
   ```sh
   npx wrangler deploy
   ```
   It prints the URL, `https://tabloid-runs.<your-subdomain>.workers.dev`.
   Check it: `curl https://tabloid-runs.<sub>.workers.dev/` answers
   `tabloid-runs ok`, and
   `curl -H "Authorization: Bearer <token>" https://tabloid-runs.<sub>.workers.dev/api/runs`
   lists runs.

5. **Add the connector.** claude.ai → Settings → Connectors → Add custom
   connector. Name: `Tabloid runs`. URL:
   `https://tabloid-runs.<sub>.workers.dev/mcp/<token>`. No OAuth settings.

The connector URL is the secret: anyone holding it can read run status and
spend (nothing else, and nothing writable). To rotate it, `secret put
ACCESS_TOKEN` again and update the connector's URL.

## Develop

```sh
npm test          # node:test, no database
npm run check     # TypeScript
echo 'DATABASE_URL=...' > .dev.vars && echo 'ACCESS_TOKEN=...' >> .dev.vars
npm run dev       # local Worker on :8787 against the real database
```

## Moving the dashboard onto Cloudflare later

Serve the page from this Worker with [static assets](https://developers.cloudflare.com/workers/static-assets/),
have it call `/api/*`, and put the Worker behind
[Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/policies/access/)
(free up to 50 users). Then delete the connector and the `/mcp` route.
