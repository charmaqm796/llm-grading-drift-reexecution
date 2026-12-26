"""Relabel AR-ASAG identifiers in run S1 (deviation 1 in preregistration_v1.md).

S1 used AR<Answer_ID>, but Answer_ID restarts for every question, so identifiers were
not unique. From S2 on the notebook uses AR<Question_ID>.<Answer_ID>. Rows and model
outputs keep the same order in every run, so S1 is relabelled by position, using the
S2 data file as the key. The original S1 files are left untouched.
Usage: python relabel_s1.py <S1_dir> <S2_data_all.csv>"""
import sys, os, json
import pandas as pd

s1, s2_data = sys.argv[1:3]
old = pd.read_csv(os.path.join(s1, 'data_all.csv'), dtype=str, keep_default_na=False)
new = pd.read_csv(s2_data, dtype=str, keep_default_na=False)
cols = [c for c in old.columns if c != 'id']
assert old[cols].equals(new[cols]), 'rows must match apart from the identifier'
assert new.groupby('dataset')['id'].apply(lambda s: s.is_unique).all()
new.to_csv(os.path.join(s1, 'data_all_uid.csv'), index=False)

ids = {ds: list(g['id']) for ds, g in new.groupby('dataset', sort=False)}
olds = {ds: list(g['id']) for ds, g in old.groupby('dataset', sort=False)}
pos = {}
with open(os.path.join(s1, 'raw_outputs_S1.jsonl'), encoding='utf-8') as f, \
     open(os.path.join(s1, 'raw_outputs_S1_uid.jsonl'), 'w', encoding='utf-8') as g:
    for line in f:
        r = json.loads(line)
        k = (r['model'], r['dataset'], r['mode'])
        i = pos.get(k, 0); pos[k] = i + 1
        assert olds[r['dataset']][i] == r['id'], 'order differs from the data file'
        if r['dataset'] == 'arasag':
            r['id_original'] = r['id']
        r['id'] = ids[r['dataset']][i]
        g.write(json.dumps(r, ensure_ascii=False) + '\n')
print('relabelled', sum(pos.values()), 'outputs')
