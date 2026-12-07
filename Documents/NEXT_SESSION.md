# Next session: start here (updated 2026-12-07)

## Before the session (Steve)
- [ ] Send the four data requests (DATA_REQUESTS.md; add affiliation and email first) and fill in the Tracking table.
- [ ] Decide the presentation date and audience (ROADMAP.md, phase 6).
- [ ] Empty `Data/_to_delete/` if you agree (a temporary full EEZ download, and the first-pass gear image tiles that were misaligned; see QA_LOG 2026-12-05).
- [ ] OrbStack running; dashboard up: `cd infra && docker compose --profile dashboard up -d`, then http://127.0.0.1:8080.

## Session plan
1. **Findings write-up** (ROADMAP phase 6.1): pick 4–6 results, draft text with numbers taken from the dashboard and its data downloads, add maps and charts.
2. **Demo script** (6.2) and a screen recording.
3. Figures 1–5: re-export where results changed (s22).
4. Hosting (6.4): the Oracle Cloud server is ready (HOSTING_OCI.md). Next: on the server `git clone` the repo into /srv/rightwhale, `docker compose --profile dashboard pull` + `build` (confirms arm64), copy the COGs, `pg_dump` on the Mac and `pg_restore` on the server, then Caddy on a domain with HTTPS and Cloudflare; licence pass before anything is public.

## Health checks (run before a demo)
```
cd ~/Documents/ConklinGeospatial/Projects/RightWhale
Scripts/pipeline/rw.sh --verify            # whole pipeline, verification mode (~10 min; writes nothing real; exit 1 on a FAIL)
/bin/zsh Scripts/tests/run_area_checks.sh  # area engine + API tests (~4 min; exit 1 on a FAIL)
```
Last full verification: see `Data/_verify/full_verify_2026-12-06.log` and the 2026-12-06 rows of QA_LOG.

## Where things are
| What | Where |
|---|---|
| Plan | Documents/ROADMAP.md (also in the claude.ai Project) |
| Area analysis spec, method, checks | Documents/AREA_ANALYSIS.md |
| Dashboard | Documents/DASHBOARD.md; code in infra/api |
| Oracle Cloud server | Documents/HOSTING_OCI.md; rebuild scripts in infra/oci/; `ssh ubuntu@129.159.176.123` |
| Database | Documents/DATABASE.md; sql/ |
| Data sources / gaps / requests | Documents/DATA_SOURCES.md, DATA_GAPS.md, DATA_REQUESTS.md |
| Problems found and fixed | Documents/QA_LOG.md |
| Daily logs | Documents/WORKLOG_<date>.md |
| Data versions | Scripts/pipeline/rw_config.py |
| Tests | Scripts/tests/ (README "Tests") |
