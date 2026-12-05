# Species distribution model v1 (learning exercise)

ROADMAP Phase 4. Script: `Scripts/pipeline/s40_sdm.py` (data pull: `s40a_obis_targetgroup.py`). Outputs: `Data/processed/sdm/`, loaded into PostGIS (`grid.layer` variables `sdm__sdm_suitability_*`) and shown in the dashboard (Map tab, "SDM v1 suitability …"; deep link `/?layer=sdm__sdm_suitability_tg_summer_jja`).

**What this is:** a first, honest pass through the whole SDM workflow (data → background choice → features → fit → validation → maps → database → dashboard), built to learn where presence-only models go wrong. **What it is not:** a density estimate or a replacement for the Duke model. Suitability is relative (0–1), and the main limit (no survey effort) is still present.

![SDM v1 in the dashboard](images/dashboard_sdm.png)

## 1. The question
Where do right-whale records occur, compared with places that were surveyed equally well but held other baleen whales? Each season (DJF, MAM, JJA, SON) gets its own covariates and maps on the Duke 5 km grid (CetMap_NA).

## 2. Data
| Piece | Source | Notes |
|---|---|---|
| Presences | OBIS right whale records (D05, pull 2026-12-04) | Train 2010–2019 (same era as Duke 2010–2019), test 2020–2026. Thinned to one record per cell and season: 1,338 training presences |
| Target-group background | OBIS humpback, fin, minke and sei whale records, 2003+, −82..−50 E, 24..52 N (64,465 records, pull 2026-12-05, `s40a`) | One per cell and season: 4,514 background points (2010–2019) |
| Random background | Uniform over valid ocean cells, same count (4,514) | For comparison only |
| Covariates | GEBCO 2026 depth and slope (log), distance to the 200 m isobath (km, negative seaward), GLORYS12 seasonal bottom temperature and SST 2010–2020 | All already on the 5 km grid from earlier steps |

Presence and target-group counts by season are in `sdm_points_summary.csv`. Spring has the most presences (626, mostly Cape Cod Bay); fall has the fewest (184).

## 3. Model
- **Form:** MaxEnt in its maxnet form, which is a penalised logistic regression of presences against background.
  - Presences are weighted so that both classes carry equal total weight.
  - Features are linear and quadratic terms of standardised covariates.
  - Ridge penalty λ = 1e-3.
  - Fitted with SciPy L-BFGS and an analytic gradient.
- **Why not `maxnet`/`elapid`?** Writing the likelihood out keeps every step visible, and the model is small enough. Hinge and product features (maxnet defaults) are left for v2.
- **Prediction:** one map per season, scaled 0–1 (1 = most like the presences).

## 4. Validation
| Metric | Target-group | Random |
|---|---|---|
| Spatial block CV AUC (100 km blocks, 5 folds), mean ± sd | **0.679 ± 0.062** | 0.949 ± 0.011 |
| Temporal test AUC: 2020–2026 presences vs 2020–2026 target-group records | **0.652** | 0.617 |
| Spearman with Duke 2010–2019 density, winter / spring / summer / fall | 0.50 / 0.65 / 0.51 / 0.44 | 0.63 / 0.78 / 0.54 / 0.48 |

## 5. What the numbers say (the lessons)
1. **A high AUC can be meaningless.**
   - Against random background, the model only has to tell the shelf from the deep ocean. Random background is mostly deep water (mean log-depth 6.9, about 960 m, vs 4.5, about 90 m, for target-group points), so it does that easily: AUC 0.95.
   - That says where people survey, not where right whales choose to be.
2. **Target-group background asks a harder and more honest question.**
   - Its points carry the same survey-effort bias as the presences, so much of the bias cancels.
   - AUC 0.68 is modest, but it measures something real: where right whales are found compared with other baleen whales in the same surveyed waters.
3. **Transfer in time is the real test.**
   - On the 2020–2026 records, the random-background model drops from 0.95 to 0.62.
   - The target-group model drops only from 0.68 to 0.65 and now does better.
   - Overfitting to effort shows up as poor transfer.
4. **Agreement with Duke is not the goal metric.**
   - The random model correlates better with Duke density (spring 0.78 vs 0.65), because Duke density is itself largely a shelf-vs-offshore pattern.
   - The target-group model removes most of that shared shelf signal and keeps the contrast with other whales. A higher correlation here partly rewards the bias.
5. **Coefficients** (`sdm_coefficients.csv`, standardised):
   - Target-group: strong negative SST effect (linear −0.82, quadratic −0.29); right-whale records sit in colder surface water than other baleen whales. Mildly positive for deeper water within the shelf.
   - Random: strongly negative for depth (shallow shelf) and negative for SST. This is the "shelf vs ocean" signal again.
6. **The 2010s shift is visible in the data.**
   - Winter presences rise from 255 (2010–2019) to 279 (2020–2026), while summer and fall fall from 273 → 180 and 184 → 109.
   - This fits the move into the Gulf of St. Lawrence in summer, where OBIS coverage is thinner.
   - A model trained on 2010–2019 habitat cannot fully predict where whales went next. That is one reason temporal AUC is lower.

## 6. Limits
- **Presence-only:** there are no absences or effort, so suitability is relative and bias is reduced, not removed.
- **OBIS:**
  - coverage differs by country and program;
  - 2025–26 records are sparse (publication lag);
  - Canadian summer effort is under-represented.
- **Covariates:**
  - no prey (*Calanus*), mixed-layer depth, salinity or chlorophyll yet;
  - seasonal climatologies rather than the conditions on each record's date.
- **Model:**
  - λ fixed, not tuned;
  - quadratic features only;
  - no spatial autocorrelation term;
  - block size (100 km) set by judgement, not from a variogram.
- **Seasons** pool three months each, so the spring map is dominated by Cape Cod Bay.

## 7. v2 plan
1. **Effort data:** request NARWC sightings with survey effort (DATA_REQUESTS.md). With effort, fit presence–absence or count GAMs in `mgcv` (R) with an effort offset. This is the main step up.
2. **Covariates:**
   - GLORYS mixed-layer depth and salinity;
   - Copernicus BGC chlorophyll;
   - a *Calanus* index;
   - monthly rather than seasonal values, matched to each record's month.
3. **Model:**
   - tune λ by spatial CV;
   - add hinge features;
   - compare with `maxnet` as a check.
4. **Validation:**
   - set block size from residual autocorrelation (`blockCV`);
   - hold out 2023–26 separately;
   - report the Boyce index alongside AUC.
5. **Products:**
   - monthly range-wide suitability COGs;
   - partial-dependence charts in the dashboard (`sdm_response_curves.csv` is ready);
   - range-wide risk = suitability × traffic (U.S. + DFO).

## 8. Reproduce
```
Scripts/pipeline/rw.sh --steps s40a s40 s30 s31   # pull, fit, load, COGs
```
Seed 42; λ can be overridden with `--set LAM=…`. Run time is about 1 minute.
