"""G2 analysis: exact re-execution (run S3) and negative controls (run S4).

Usage:
  python analyze_g2.py <S1_raw_uid.jsonl> <S2_raw.jsonl> <S3_raw.jsonl> <S4_raw.jsonl> <out_dir>

Baselines: S1 for score-only outputs (full datasets), S2 for outputs with a
justification (400-answer control subset). S1 is read from its relabelled copy,
whose AR-ASAG identifiers follow the AR<Question_ID>.<Answer_ID> scheme used
from S2 on (see the deviation log in preregistration_v1.md).
A pass is a score of at least 2.5, i.e. an integer score of 3 or more.
"""
import sys, os, json, hashlib, collections
import pandas as pd
from scipy.stats import beta

s1, s2, s3, s4, out = sys.argv[1:6]
os.makedirs(out, exist_ok=True)

def load(path):
    return pd.DataFrame([json.loads(l) for l in open(path, encoding='utf-8')])

KEY = ['model', 'dataset', 'mode', 'id']
base = pd.concat([load(s1), load(s2)], ignore_index=True)
assert not base.duplicated(KEY).any()

def digest(df):
    """SHA-256 over sorted 'id<TAB>raw' lines: the value an institution would anchor."""
    lines = sorted(f"{i}\t{r}" for i, r in zip(df['id'], df['raw']))
    return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()

def passed(s):
    return s.apply(lambda v: None if pd.isna(v) else bool(v >= 2.5))

def compare(run):
    m = run.merge(base, on=KEY, suffixes=('', '_b'), validate='many_to_one')
    assert len(m) == len(run), 'every output must have a baseline'
    same_raw = m['raw'] == m['raw_b']
    same_score = (m['score'] == m['score_b']) | (m['score'].isna() & m['score_b'].isna())
    pa, pb = passed(m['score']), passed(m['score_b'])
    flips = ((pa != pb) & pa.notna() & pb.notna()) | (pa.isna() != pb.isna())
    return m.assign(same_raw=same_raw, same_score=same_score, flip=flips)

# ---- S3: independent re-execution under the committed configuration ----
r3 = compare(load(s3))
rows = []
for (mo, ds, md), g in r3.groupby(['model', 'dataset', 'mode']):
    b = base[(base.model == mo) & (base.dataset == ds) & (base['mode'] == md)]
    rows.append(dict(model=mo, dataset=ds, mode=md, n=len(g), identical_raw=int(g.same_raw.sum()),
                     digest_run=digest(g), digest_baseline=digest(b), digests_equal=digest(g) == digest(b)))
s3tab = pd.DataFrame(rows)
s3tab.to_csv(os.path.join(out, 'g2_reexecution.csv'), index=False)
k, n = int(r3.same_raw.sum()), len(r3)
lo = beta.ppf(0.025, k, n - k + 1) if k > 0 else 0.0
summary = dict(outputs=n, identical=k, digests_equal=int(s3tab.digests_equal.sum()), digests=len(s3tab),
               clopper_pearson_95=[round(lo, 6), 1.0])

# ---- S4: one environment factor changed at a time ----
r4 = compare(load(s4))
ctl = (r4.groupby(['cond', 'mode'])
         .agg(n=('id', 'size'), identical_raw=('same_raw', 'sum'), identical_score=('same_score', 'mean'),
              decision_changes=('flip', 'sum'), models=('model', lambda s: ', '.join(sorted(set(s)))))
         .reset_index())
ctl['identical_raw_pct'] = (100 * ctl.identical_raw / ctl.n).round(1)
ctl['identical_score_pct'] = (100 * ctl.identical_score).round(1)
ctl.drop(columns='identical_score').to_csv(os.path.join(out, 'g2_controls.csv'), index=False)
by_model = (r4.groupby(['cond', 'mode', 'model'])
              .agg(n=('id', 'size'), identical_raw=('same_raw', 'sum'), decision_changes=('flip', 'sum'))
              .reset_index())
by_model.to_csv(os.path.join(out, 'g2_controls_by_model.csv'), index=False)

json.dump(summary, open(os.path.join(out, 'g2_summary.json'), 'w'), indent=2)
print(json.dumps(summary, indent=2))
print(ctl.drop(columns='identical_score').to_string(index=False))
