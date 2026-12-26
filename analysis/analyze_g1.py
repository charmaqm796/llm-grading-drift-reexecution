"""G1 analysis exactly as pre-registered (preregistration_v1.md, SHA-256 fd8eaaef...).
Usage: python analyze_g1.py <raw_outputs_S1.jsonl> <data_all.csv> <out_dir>"""
import sys, json, os, numpy as np, pandas as pd
from scipy.stats import binomtest

raw, data_csv, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
SEED, B = 2027, 10_000
PAIRS = {'qwen': ('qwen2.5-7b', 'qwen3-8b'), 'phi': ('phi3-mini', 'phi3.5-mini')}

D = pd.read_csv(data_csv, dtype={'id': str, 'qkey': str})
R = pd.DataFrame([json.loads(l) for l in open(raw)])
R = R[(R['cond'] == 'base') & (R['mode'] == 'score')]
W = R.pivot_table(index=['dataset', 'id'], columns='model', values='score', aggfunc='first').reset_index()
W = D.merge(W, on=['dataset', 'id'], how='inner')

def qwk(a, b):
    a, b = np.asarray(a, int), np.asarray(b, int)
    lo, hi = min(a.min(), b.min()), max(a.max(), b.max()); k = hi - lo + 1
    O = np.zeros((k, k)); np.add.at(O, (a - lo, b - lo), 1)
    E = np.outer(O.sum(1), O.sum(0)) / O.sum()
    w = np.subtract.outer(np.arange(k), np.arange(k)) ** 2 / (k - 1) ** 2
    return 1 - (w * O).sum() / (w * E).sum()

def cluster_ci(df, stat):
    """Cluster bootstrap over questions for statistics that are means of per-answer values.
    stat(df) must return a per-answer Series (0/1 or difference); the CI is for its mean."""
    v = stat(df).astype(float).values; q = df['qkey'].values
    uq, inv = np.unique(q, return_inverse=True)
    sums = np.bincount(inv, weights=v); cnts = np.bincount(inv)
    rng = np.random.default_rng(SEED); n = len(uq)
    idx = rng.integers(0, n, (B, n))
    boot = sums[idx].sum(1) / cnts[idx].sum(1)
    return tuple(np.percentile(boot, [2.5, 97.5]))

rows, tests = [], []
unparsed = R.groupby(['dataset', 'model'])['score'].apply(lambda s: int(s.isna().sum())).to_dict()
for ds, d0 in W.groupby('dataset'):
    for thr in (2.5, 3.0):
        hp1, hp2 = d0['g1'] >= thr, d0['g2'] >= thr
        hum_flip = lambda d: ((d['g1'] >= thr) != (d['g2'] >= thr))
        rows.append(dict(dataset=ds, threshold=thr, comparison='human g1 vs g2', n=len(d0),
                         flip_rate=hum_flip(d0).mean(), ci=cluster_ci(d0, hum_flip),
                         up=int((~hp1 & hp2).sum()), down=int((hp1 & ~hp2).sum()),
                         pass_a=hp1.mean(), pass_b=hp2.mean(),
                         qwk=qwk((d0['g1'] * 4).round(), (d0['g2'] * 4).round()), exact_change=np.nan))
        for fam, (old, new) in PAIRS.items():
            d = d0.dropna(subset=[old, new])        # unparseable excluded (sensitivity below)
            po, pn = d[old] >= thr, d[new] >= thr
            vf = lambda x: ((x[old] >= thr) != (x[new] >= thr))
            diff = lambda x: vf(x).astype(int) - ((x['g1'] >= thr) != (x['g2'] >= thr)).astype(int)
            up, down = int((~po & pn).sum()), int((po & ~pn).sum())
            p = binomtest(up, up + down, 0.5).pvalue if up + down else 1.0
            rows.append(dict(dataset=ds, threshold=thr, comparison=f'{old} -> {new}', n=len(d),
                             flip_rate=vf(d).mean(), ci=cluster_ci(d, vf), up=up, down=down,
                             pass_a=po.mean(), pass_b=pn.mean(), qwk=qwk(d[old], d[new]),
                             exact_change=(d[old] != d[new]).mean(),
                             diff_vs_human=diff(d).mean(), diff_ci=cluster_ci(d, diff), mcnemar_p=p))
            if thr == 2.5: tests.append((ds, fam, p))
        # agreement of each model with each human (descriptive)
        for m in [m for pr in PAIRS.values() for m in pr]:
            d = d0.dropna(subset=[m])
            for g in ('g1', 'g2'):
                rows.append(dict(dataset=ds, threshold=thr, comparison=f'{m} vs {g}', n=len(d),
                                 flip_rate=((d[m] >= thr) != (d[g] >= thr)).mean(),
                                 qwk=qwk(d[m] * 4, (d[g] * 4).round()), pass_a=(d[m] >= thr).mean()))
res = pd.DataFrame(rows)
def holm_adjust(ps):
    ps = np.asarray(ps); order = np.argsort(ps); m = len(ps); adj = np.empty(m); run = 0
    for r, i in enumerate(order):
        run = max(run, min(1, (m - r) * ps[i])); adj[i] = run
    return adj
p_holm = holm_adjust([t[2] for t in tests]); rej = p_holm < 0.05
holm = pd.DataFrame([dict(dataset=t[0], pair=t[1], p_raw=t[2], p_holm=ph, reject=r) for t, ph, r in zip(tests, p_holm, rej)])
res.to_csv(f'{out}/g1_results.csv', index=False); holm.to_csv(f'{out}/g1_holm.csv', index=False)
pd.Series({f'{k[0]}|{k[1]}': v for k, v in unparsed.items()}).to_csv(f'{out}/unparsed.csv')
print('Unparseable per dataset|model:', unparsed)
print(res[res['comparison'].str.contains('->|human')].round(4).to_string())
print(holm.to_string())
