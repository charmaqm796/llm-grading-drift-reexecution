"""Analyses added after the pre-registered ones (26-28 Dec 2026).

1. Net shift (fail->pass minus pass->fail) per version pair, with a cluster-bootstrap interval. The exact McNemar
   test treats answers as independent; this interval does not. Added to the plan.
2. Agreement of each model with each human grader (QWK, pass/fail disagreement; both pre-registered), with the
   change from the older to the newer version and its paired cluster-bootstrap interval (interval added).
3. Share of score-only outputs an observer could read from an unsalted SHA-256 digest by hashing the six digits.
Same bootstrap as analyze_g1.py: 10,000 resamples of questions with all their answers, seed 2027.

Usage: python analyze_additions.py <raw_outputs_S1_uid.jsonl> <data_all_uid.csv> <out_dir>"""
import sys, os, json, hashlib
import numpy as np, pandas as pd

raw, data_csv, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
SEED, B, THR = 2027, 10_000, 2.5
PAIRS = {'qwen': ('qwen2.5-7b', 'qwen3-8b'), 'phi': ('phi3-mini', 'phi3.5-mini')}

D = pd.read_csv(data_csv, dtype={'id': str, 'qkey': str})
R = pd.DataFrame([json.loads(l) for l in open(raw, encoding='utf-8')])
R = R[(R['cond'] == 'base') & (R['mode'] == 'score')]
assert not R.duplicated(['dataset', 'model', 'id']).any()
W = D.merge(R.pivot(index=['dataset', 'id'], columns='model', values='score').reset_index(), on=['dataset', 'id'], validate='one_to_one')

def draws(q):
    uq, inv = np.unique(q, return_inverse=True)
    return inv, len(uq), np.random.default_rng(SEED).integers(0, len(uq), (B, len(uq)))
def mean_ci(v, q):
    inv, n, idx = draws(q); s = np.bincount(inv, weights=np.asarray(v, float)); c = np.bincount(inv)
    return np.percentile(s[idx].sum(1) / c[idx].sum(1), [2.5, 97.5])

def conf(a, b, inv, n, k=21):
    """One k x k table of (model x 4, human x 4) per question."""
    t = np.zeros((n, k * k)); np.add.at(t, (inv, a * k + b), 1); return t
def qwk_tables(t, k=21):
    t = t.reshape(-1, k, k); w = np.subtract.outer(np.arange(k), np.arange(k)) ** 2
    e = np.einsum('ri,rj->rij', t.sum(2), t.sum(1)) / t.sum((1, 2))[:, None, None]
    return 1 - (w * t).sum((1, 2)) / (w * e).sum((1, 2))

shift, agree = [], []
for ds, d0 in W.groupby('dataset'):
    for fam, (old, new) in PAIRS.items():
        d = d0.dropna(subset=[old, new]); q = d['qkey'].values
        po, pn = (d[old] >= THR).values, (d[new] >= THR).values
        v = pn.astype(int) - po.astype(int); lo, hi = mean_ci(v, q)
        shift.append(dict(dataset=ds, pair=fam, n=len(d), fail_to_pass=int((v == 1).sum()), pass_to_fail=int((v == -1).sum()),
                          net_shift_pp=100 * v.mean(), ci_low=100 * lo, ci_high=100 * hi))
        inv, n, idx = draws(q)
        wts = np.zeros((B, n)); np.add.at(wts, (np.repeat(np.arange(B), n), idx.ravel()), 1)
        for g in ('g1', 'g2'):
            h = (d[g] >= THR).values; hq = (d[g] * 4).round().astype(int).values
            to = conf((d[old] * 4).astype(int).values, hq, inv, n); tn = conf((d[new] * 4).astype(int).values, hq, inv, n)
            ko, kn = qwk_tables(to.sum(0)[None])[0], qwk_tables(tn.sum(0)[None])[0]
            bq = np.concatenate([qwk_tables(wts[i:i + 1000] @ tn) - qwk_tables(wts[i:i + 1000] @ to) for i in range(0, B, 1000)])
            dis = (pn != h).astype(int) - (po != h).astype(int); l, u = mean_ci(dis, q); ql, qu = np.percentile(bq, [2.5, 97.5])
            agree.append(dict(dataset=ds, pair=fam, grader=g, n=len(d), qwk_old=ko, qwk_new=kn, qwk_change=kn - ko, qwk_ci_low=ql, qwk_ci_high=qu,
                              disagree_old_pct=100 * (po != h).mean(), disagree_new_pct=100 * (pn != h).mean(),
                              disagree_change_pp=100 * dis.mean(), dis_ci_low=100 * l, dis_ci_high=100 * u))
shift, agree = pd.DataFrame(shift), pd.DataFrame(agree)
shift.round(4).to_csv(f'{out}/net_shift.csv', index=False); agree.round(4).to_csv(f'{out}/model_vs_human.csv', index=False)

table = {hashlib.sha256(str(i).encode()).hexdigest(): i for i in range(6)}
R = R.assign(hit=[table.get(hashlib.sha256(r.encode()).hexdigest()) for r in R['raw']])
leak = R.groupby('model').agg(outputs=('raw', 'size'), read_from_digest=('hit', lambda s: int(s.notna().sum())))
assert (R.dropna(subset=['hit']).hit == R.dropna(subset=['hit']).score).all()
leak.loc['all'] = leak.sum(); leak['pct'] = (100 * leak.read_from_digest / leak.outputs).round(1)
leak.to_csv(f'{out}/unsalted_digest_attack.csv')
print(shift.round(2).to_string(index=False)); print(agree.round(3).to_string(index=False)); print(leak.to_string())
