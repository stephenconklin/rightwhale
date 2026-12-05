# Next session: start here (written 2026-12-04)

## Before the session (Steve)
- [ ] If you haven't yet: push to GitHub (`git add -A && git commit -m "..." && git push`).
- [ ] Decide on **promotion**: should the script versions replace the first-pass outputs in Data/processed? (Recommended: yes. Small changes to quoted numbers, e.g. Southern New England bottom warming 0.97 instead of 1.06 °C and the Boston lane reduction 32.6% instead of 32.8%; see VERIFICATION.md.)
- [ ] Optional: read the NARWC Data Access Protocol (narwc.org, "Accessing NARWC Data").
- [ ] OrbStack running (`docker run hello-world` works).

## Session plan (ROADMAP.md)
1. **Promotion**, if approved: snapshot Data/processed to Data/_verify/firstpass_snapshot/, then `Scripts/pipeline/rw.sh` in real mode. Then update the quoted numbers in METHODS/QA_LOG/FIGURES and re-export the figures.
2. **Phase 0 item 5:** move the later scripts into the pipeline as s15+ (speed_zones, speed_zone_coverage, speed_zone_canada, ais_speed_monthly, risk_speed_weighted, uncertainty_ranges, temperature_trend, emolt_check, style_sightings, fig1-5, make_iso_metadata, check_data_updates). Each reads rw_config.py and gets a verify mode; then run a full `rw.sh --verify`.
3. **Draft the data requests** (NARWC sightings + effort; Transport Canada zone GIS; DFO 2025 habitat polygons). Steve sends them.
4. **If time allows, Phase 2 start:** Docker Compose for PostGIS in OrbStack, `sql/schema.sql`, `~/.pg_service.conf` (Steve enters the password himself).

## Where things are
| What | Where |
|---|---|
| Plan | Documents/ROADMAP.md (also in the claude.ai Project) |
| Data gaps | Documents/DATA_GAPS.md |
| Verification | Documents/VERIFICATION.md, Data/_verify/verification_results.csv, Data/_verify/headless_full_run.log |
| Data versions | Scripts/pipeline/rw_config.py |
| Run the pipeline | `Scripts/pipeline/rw.sh --verify` (see README "Running the pipeline from Terminal") |
| Pending external | DFO AIS re-sample (s07b) when egisp.dfo-mpo.gc.ca answers |
