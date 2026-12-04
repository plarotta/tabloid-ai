-- A login the Worker can only read with. Run once in Neon's SQL editor (as the
-- owner role), after replacing the password. The Worker's DATABASE_URL is the
-- normal connection string with this user and password in it.
CREATE ROLE dashboard_ro LOGIN PASSWORD 'replace-with-a-long-random-password';
GRANT USAGE ON SCHEMA public TO dashboard_ro;
GRANT SELECT ON runs, run_stages, calls, stage_events, run_summary, spend_by_month
	TO dashboard_ro;
-- No access to papers, run_papers or artifacts: the dashboard does not need them.
-- (run_summary reads papers for featured titles; a view runs with its owner's
-- rights, so that still works.)
