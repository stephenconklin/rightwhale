"""Step 40. Species distribution model v1 (ROADMAP Phase 4; learning exercise, written up in Documents/SDM.md).
Presence-background model in the MaxEnt / maxnet form: a penalised logistic regression of presences against background
points, with linear + quadratic features of standardised covariates. Fitted with SciPy (L-BFGS, analytic gradient).

Data (all on the Duke 5 km grid, CetMap_NA):
  presences   OBIS right whale records 2010-2019 (= the Duke 2010-2019 era), one per cell and season (thinning)
  background  (A) TARGET-GROUP: OBIS humpback/fin/minke/sei records 2010-2019, one per cell and season (s40a) - same
              survey-effort bias as the presences, so the bias largely cancels (the main lesson of this step)
              (B) RANDOM: uniform over valid ocean cells, same count - for comparison
  covariates  log depth, log slope, distance to the 200 m isobath (km, negative seaward), seasonal bottom temperature and
              SST 2010-2020 (GLORYS12, the season of the record: DJF, MAM, JJA, SON)
Validation:
  * spatial block cross-validation: 100 km blocks (20 x 20 cells) in 5 folds; AUC of held-out presences vs held-out background
  * temporal test: model trained on 2010-2019, AUC of 2020-2026 presences vs 2020-2026 target-group records
  * benchmark: Spearman correlation of predicted suitability with Duke 2010-2019 density (season mean) over the Duke model
    domain, where the Duke model has values - an independent, effort-corrected density model
Outputs (Data/processed/sdm/): sdm_suitability_{tg,random}_{season}.tif (0-1 relative suitability; 1 = most like the
presences), sdm_metrics.csv, sdm_coefficients.csv, sdm_response_curves.csv, sdm_points_summary.csv."""
PIPE = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/pipeline'
exec(open(PIPE + '/rw_common.py').read())
import re, csv, numpy as np, pandas as pd
from scipy import optimize, stats
SEASONS = {'winter_DJF': (12, 1, 2), 'spring_MAM': (3, 4, 5), 'summer_JJA': (6, 7, 8), 'fall_SON': (9, 10, 11)}
TRAIN = (2010, 2019); TEST = (2020, 2026); LAM = globals().get('LAM', 1e-3); SEED = 42
OUTD = PROC + '/sdm/'; os.makedirs(OUTD, exist_ok=True)
rng = np.random.default_rng(SEED)

# ---------------- covariates ----------------
elev = read(IN + '/covariates/cov_depth_m_5km.tif')
ocean = np.isfinite(elev) & (elev < 0)
static = {'log_depth_m': np.where(ocean, np.log1p(-elev), np.nan),
          'log_slope_deg': np.log1p(read(IN + '/covariates/cov_slope_deg_5km.tif')),
          'dist_shelfbreak_km': read(IN + '/covariates/cov_dist_shelfbreak200_km_5km.tif')}
seasonal = {s: {'bottomT_C': read(IN + f'/temperature/bottomT_{s}_2010_2020_mean_5km_cetmap.tif'),
                'sst_C': read(IN + f'/temperature/sst_{s}_2010_2020_mean_5km_cetmap.tif')} for s in SEASONS}
NAMES = list(static) + ['bottomT_C', 'sst_C']


def cov_stack(season):
    a = np.stack([static[k] for k in static] + [seasonal[season][k] for k in ('bottomT_C', 'sst_C')], axis=-1)   # H, W, 5
    ok = ocean & np.all(np.isfinite(a), axis=-1)
    return a, ok


STACK = {s: cov_stack(s) for s in SEASONS}

# ---------------- records -> cells ----------------
def parse_dates(df):
    y = pd.to_numeric(df.get('date_year'), errors='coerce')
    y = y.fillna(pd.to_numeric(df['eventDate'].astype(str).str.extract(r'(\d{4})')[0], errors='coerce'))
    m = pd.to_numeric(df.get('month'), errors='coerce')
    iso = df['eventDate'].astype(str).str.extract(r'^\d{4}-(\d{2})')[0]
    us = df['eventDate'].astype(str).str.extract(r'^(\d{1,2})/\d{1,2}/\d{4}')[0]
    m = m.fillna(pd.to_numeric(iso, errors='coerce')).fillna(pd.to_numeric(us, errors='coerce'))
    return y, m


src = osr.SpatialReference(); src.ImportFromEPSG(4326); src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
dst = osr.SpatialReference(); dst.ImportFromWkt(GRID_WKT); dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
ct = osr.CoordinateTransformation(src, dst)


def to_cells(df):
    pts = ct.TransformPoints(list(zip(df['decimalLongitude'].astype(float), df['decimalLatitude'].astype(float))))
    x = np.array([p[0] for p in pts]); y = np.array([p[1] for p in pts])
    c = np.floor((x - GT[0]) / GT[1]).astype(int); r = np.floor((y - GT[3]) / GT[5]).astype(int)
    inside = (c >= 0) & (c < W) & (r >= 0) & (r < H)
    return r, c, inside


def records(path, years):
    df = pd.read_csv(path, low_memory=False).dropna(subset=['decimalLatitude', 'decimalLongitude'])
    df['year'], df['mon'] = parse_dates(df)
    df = df[(df['year'] >= years[0]) & (df['year'] <= years[1]) & df['mon'].between(1, 12)].copy()
    df['season'] = df['mon'].astype(int).map({m: s for s, ms in SEASONS.items() for m in ms})
    r, c, inside = to_cells(df); df['r'], df['c'] = r, c; df = df[inside]
    keep = np.array([STACK[s][1][rr, cc] for s, rr, cc in zip(df['season'], df['r'], df['c'])], bool)
    df = df[keep]
    return df.drop_duplicates(['season', 'r', 'c'])          # thinning: one record per cell and season


pres = records(RAW + '/' + F('obis'), TRAIN)
tg = records(RAW + '/' + F('obis_tg'), TRAIN)
pres_test = records(RAW + '/' + F('obis'), TEST)
tg_test = records(RAW + '/' + F('obis_tg'), TEST)


def random_bg(n_by_season):
    out = []
    for s, n in n_by_season.items():
        rr, cc = np.nonzero(STACK[s][1]); i = rng.choice(len(rr), size=n, replace=False)
        out.append(pd.DataFrame({'season': s, 'r': rr[i], 'c': cc[i]}))
    return pd.concat(out, ignore_index=True)


rnd = random_bg(tg.groupby('season').size().to_dict())


def X_of(df):
    return np.array([STACK[s][0][r, c] for s, r, c in zip(df['season'], df['r'], df['c'])])


# ---------------- features and fitting ----------------
def features(Xraw, mu, sd):
    Z = (Xraw - mu) / sd
    return np.hstack([Z, Z ** 2])


def fit(Xp, Xb, lam=LAM):
    """Penalised logistic regression, presences weighted to balance the background (infinitely-weighted-logistic idea)."""
    allX = np.vstack([Xp, Xb]); mu, sd = allX.mean(0), allX.std(0)
    Fm = features(allX, mu, sd); y = np.r_[np.ones(len(Xp)), np.zeros(len(Xb))]
    w = np.r_[np.full(len(Xp), 0.5 / len(Xp)), np.full(len(Xb), 0.5 / len(Xb))]
    A = np.hstack([np.ones((len(Fm), 1)), Fm])

    def loss(b):
        z = A @ b; p = 1 / (1 + np.exp(-z))
        l = -(w * (y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12))).sum() + lam * (b[1:] ** 2).sum()
        g = A.T @ (w * (p - y)); g[1:] += 2 * lam * b[1:]
        return l, g
    b = optimize.minimize(loss, np.zeros(A.shape[1]), jac=True, method='L-BFGS-B').x
    return b, mu, sd


def predict(b, mu, sd, Xraw):
    return 1 / (1 + np.exp(-(b[0] + features(Xraw, mu, sd) @ b[1:])))


def auc(sp, sb):
    """Rank-based AUC: probability that a presence scores higher than a background point."""
    if len(sp) == 0 or len(sb) == 0: return float('nan')
    r = stats.rankdata(np.r_[sp, sb]); return float((r[:len(sp)].sum() - len(sp) * (len(sp) + 1) / 2) / (len(sp) * len(sb)))


Xp = X_of(pres); Xtg = X_of(tg); Xrd = X_of(rnd)
rows_m, rows_c, rows_r = [], [], []
models = {}
for name, Xb, bdf in (('tg', Xtg, tg), ('random', Xrd, rnd)):
    b, mu, sd = fit(Xp, Xb); models[name] = (b, mu, sd)
    # spatial block CV (100 km blocks, 5 folds)
    blk = lambda df: ((df['r'].values // 20) * 1000 + df['c'].values // 20)
    ub = np.unique(np.r_[blk(pres), blk(bdf)]); fold_of = dict(zip(ub, np.random.default_rng(SEED).integers(0, 5, len(ub))))
    fp = np.array([fold_of[k] for k in blk(pres)]); fb = np.array([fold_of[k] for k in blk(bdf)])
    aucs = []
    for k in range(5):
        bk = fit(Xp[fp != k], Xb[fb != k])
        aucs.append(auc(predict(*bk, Xp[fp == k]), predict(*bk, Xb[fb == k])))
    # temporal test, judged against the target-group records of the test years (effort-matched)
    a_t = auc(predict(b, mu, sd, X_of(pres_test)), predict(b, mu, sd, X_of(tg_test)))
    # benchmark against Duke density, per season, over cells where Duke has values
    rhos = {}
    for s, ms in SEASONS.items():
        a, ok = STACK[s]; suit = np.full((H, W), np.nan); suit[ok] = predict(b, mu, sd, a[ok])
        write_tif(OUTD + f'sdm_suitability_{name}_{s}.tif', suit)
        dk = np.nanmean(np.stack([duke('density', '2010-2019', m) for m in ms]), axis=0)
        both = np.isfinite(dk) & np.isfinite(suit)
        rhos[s] = float(stats.spearmanr(suit[both], dk[both]).statistic)
    rows_m.append([name, len(Xp), len(Xb), round(float(np.nanmean(aucs)), 3), round(float(np.nanstd(aucs)), 3), round(a_t, 3)]
                  + [round(rhos[s], 3) for s in SEASONS])
    for i, nm in enumerate(NAMES):
        rows_c.append([name, nm, round(float(b[1 + i]), 4), round(float(b[1 + len(NAMES) + i]), 4), round(float(mu[i]), 3), round(float(sd[i]), 3)])
    # response curves: one covariate varied over its 1-99 % range of the training data, others at their median
    allX = np.vstack([Xp, Xb]); med = np.median(allX, 0)
    for i, nm in enumerate(NAMES):
        lo, hi = np.percentile(allX[:, i], [1, 99])
        for v in np.linspace(lo, hi, 40):
            x = med.copy(); x[i] = v; rows_r.append([name, nm, round(float(v), 4), round(float(predict(b, mu, sd, x[None])[0]), 5)])
    log(name, 'spatial-CV AUC', round(float(np.nanmean(aucs)), 3), 'temporal AUC', round(a_t, 3), 'Duke rho', {k: round(v, 2) for k, v in rhos.items()})

write_csv(OUTD + 'sdm_metrics.csv', ['background', 'n_presence', 'n_background', 'auc_spatial_cv_mean', 'auc_spatial_cv_sd',
          'auc_temporal_2020_2026'] + [f'spearman_vs_duke_{s}' for s in SEASONS], rows_m)
write_csv(OUTD + 'sdm_coefficients.csv', ['background', 'covariate', 'coef_linear', 'coef_quadratic', 'mean', 'sd'], rows_c)
write_csv(OUTD + 'sdm_response_curves.csv', ['background', 'covariate', 'value', 'suitability'], rows_r)
summ = [[lab, s, int((df['season'] == s).sum())] for lab, df in (('presence_2010_2019', pres), ('targetgroup_2010_2019', tg),
        ('presence_2020_2026', pres_test), ('targetgroup_2020_2026', tg_test)) for s in SEASONS]
write_csv(OUTD + 'sdm_points_summary.csv', ['set', 'season', 'cells'], summ)
log('presence cells', len(pres), 'target-group cells', len(tg), 'test presence', len(pres_test), 'test tg', len(tg_test))
