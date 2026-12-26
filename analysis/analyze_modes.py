"""Exploratory (not pre-registered): does asking for a justification change the score?
Compares, on the 400-answer control subset, the score given with a justification (S2)
with the score-only score given to the same answer by the same model (S1, relabelled copy).
Usage: python analyze_modes.py <S1_raw_uid.jsonl> <S2_raw.jsonl> <out_dir>"""
import sys, os, json
import pandas as pd

s1, s2, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
load = lambda p: pd.DataFrame([json.loads(l) for l in open(p, encoding='utf-8')])
a, b = load(s1), load(s2)
m = b.merge(a, on=['model', 'dataset', 'id'], suffixes=('_justify', '_score'), validate='one_to_one')
m['same'] = m['score_justify'] == m['score_score']
t = m.groupby('model').agg(n=('id', 'size'), identical_score_pct=('same', 'mean')).reset_index()
t['identical_score_pct'] = (100 * t.identical_score_pct).round(1)
t.to_csv(os.path.join(out, 'modes_exploratory.csv'), index=False)
print(t.to_string(index=False))
