# Research code and data

Code, data and raw outputs for a study under review.

Code, data and raw outputs for the article *Can a committed AI grade be checked again? Version drift,
re-execution and appeal in LLM-based assessment* (manuscript in preparation).

The study asks three questions:

- **G1 – drift.** When an open-weight grading model is replaced by its successor, how often does a pass/fail
  decision change, compared with disagreement between two human graders?
- **G2 – re-execution.** If the model revision, prompt, decoding settings and environment are committed, does an
  independent re-execution reproduce the output exactly, and which environment fields must be committed?
- **G3 – appeal.** Can an appeal stay decidable after the grading model has been withdrawn?

The analysis plan for G1 and G2 was frozen before the full runs: `preregistration_v1.md`
(SHA-256 `fd8eaaef1a9f0dfe4c2552b3474e1b616b4fe1378198d8c90de1664f2d8b5f8c`, commit `2072f05`).

## Contents

| Folder | What it holds |
| --- | --- |
| `preregistration_v1.md` | Frozen analysis plan, with its deviation log |
| `AR-ASAG-Dataset.zip` | Mirror of the AR-ASAG release used (SHA-256 `875ba657…96a57`) |
| `notebooks/` | `full_study.ipynb` (runs S1–S4 on Kaggle) and the pilot notebook |
| `analysis/` | Scripts that turn raw outputs into the reported numbers |
| `results/S1`–`S4`, `results/pilot` | Raw outputs, data files and run manifests, exactly as the runs wrote them |
| `results/analysis/` | Outputs of the analysis scripts |
| `contracts/` | Appeal contract (G3), tests, fuzzer, mutants and their results; see `contracts/README.md` |

## Runs

| Run | What it did | Outputs |
| --- | --- | --- |
| Pilot | 200 Mohler answers, four models, score only, three repetitions (shaped the design; not confirmatory) | 2,400 |
| S1 | Baseline: all 4,405 answers, four models, score only | 17,620 |
| S2 | Baseline with a written justification: 400-answer control subset | 1,600 |
| S3 | Independent re-execution of S1 and S2 in a new session | 19,220 |
| S4 | Negative controls on the subset: eager attention, batch of 8, float32, one GPU | 9,600 |

Environment for every run: Kaggle, 2 × NVIDIA Tesla T4, Python 3.13.16, PyTorch 2.11.0 (CUDA 13.0),
transformers 5.27.1, greedy decoding, float16, SDPA attention, batch size 1 (S4 changes one factor at a time).
Each run folder has a `manifest_*.json` with the model revisions, prompt hashes and data hashes, and a
`SHA256SUMS.txt` (check with `sha256sum -c SHA256SUMS.txt`).

Models (Hugging Face, pinned revisions): Qwen/Qwen2.5-7B-Instruct `a09a3545…`, Qwen/Qwen3-8B `b968826d…`,
microsoft/Phi-3-mini-4k-instruct `f39ac1d2…`, microsoft/Phi-3.5-mini-instruct `2fe19245…`
(full hashes in the manifests).

## Reproducing the numbers

Python 3.11 or later with pandas, numpy and scipy.

```bash
# 1. S1 identifiers (deviation 1): rebuild the relabelled copies of S1
python analysis/relabel_s1.py results/S1 results/S2/data_all.csv

# 2. G1: flip rates, cluster-bootstrap intervals, McNemar tests with Holm correction
python analysis/analyze_g1.py results/S1/raw_outputs_S1_uid.jsonl results/S1/data_all_uid.csv results/analysis/g1

# 3. G2: exact re-execution (S3) and negative controls (S4)
python analysis/analyze_g2.py results/S1/raw_outputs_S1_uid.jsonl results/S2/raw_outputs_S2.jsonl \
       results/S3/raw_outputs_S3.jsonl results/S4/raw_outputs_S4.jsonl results/analysis/g2

# 4. Added after the plan: net shift, agreement with each human grader, attack on an unsalted digest
python analysis/analyze_additions.py results/S1/raw_outputs_S1_uid.jsonl results/S1/data_all_uid.csv \
       results/analysis/additions

# 5. Exploratory (not pre-registered): score with and without a justification
python analysis/analyze_modes.py results/S1/raw_outputs_S1_uid.jsonl results/S2/raw_outputs_S2.jsonl \
       results/analysis/exploratory
```

Each script was run on the files in this repository and reproduces the published outputs in
`results/analysis/` byte for byte (G1) or to the reported precision (G2, exploratory).
The robustness checks reported in Section 5.1 (pass mark 3.0, pilot answers excluded, unparseable outputs
counted as fails, AR-ASAG question types) are not yet scripted here; the pass mark 3.0 is in
`results/analysis/g1/g1_results.csv`.

## Notes and deviations

1. **AR-ASAG identifiers.** In S1, AR-ASAG answers were labelled `AR<Answer_ID>`, which is not unique because
   `Answer_ID` restarts for each question. From S2 on, labels are `AR<Question_ID>.<Answer_ID>`. S1 was relabelled
   by position (rows and outputs keep the same order in every run); `relabel_s1.py` does this and checks the order.
   The original S1 files are kept unchanged.
2. **Mohler questions.** The Hugging Face copy (Viswa45/ASAG, configuration `cleaned`, split `open_ended`) has
   81 question identifiers but 79 distinct question texts: "What is a pointer?" (E06, E12) and "What is a queue?"
   (E09, E12) appear twice with different reference answers. The cluster bootstrap uses the question text, so 79
   clusters; clustering by identifier (81 clusters) moves no interval bound by more than 0.1 percentage points.
3. **Score scale.** Assignments E11 and E12 are graded out of 10 in that copy; scores were divided by 2.

4. **Salted output digest (28 Dec 2026).** The per-answer output digest was an unsalted SHA-256. A score-only output
   is usually one digit, so hashing 0 to 5 reads the score of 16,909 of the 17,620 S1 outputs (96.0%). The digest is
   now salted (`contracts/client.py`) and tested (P4). The contract logic is unchanged; only comments changed.
5. **Added intervals.** Cluster-bootstrap intervals for the net shift and for the change in model-human agreement
   were added after the runs (`analysis/analyze_additions.py`).

## Data sources and licences

- Mohler, Bunescu & Mihalcea (2011), via Hugging Face `Viswa45/ASAG` (CC BY 4.0).
- Ouahrani & Bennouar (2020), AR-ASAG, Mendeley Data, https://doi.org/10.17632/dj95jh332j.1 (CC BY 4.0).

The `data_all.csv` files contain the questions, reference answers, student answers and human grades from these
two datasets, redistributed under their CC BY 4.0 licences.

## Limits

All runs used one GPU type and one software image. The contract was tested on a local EVM, not on a public
network, and has not been independently audited.
