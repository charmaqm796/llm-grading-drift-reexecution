# Pre-registered analysis plan: version drift and re-execution of LLM grading

Dec 25, 2026 · @Med

## Purpose and status

This plan fixes the hypotheses, measures, thresholds and tests of the full study before any model is run on the full data. It will be frozen by recording its SHA-256 hash and date in the public repository before the first full run.

What has been seen before writing it:

- **Pilot (24 Dec 2026):** 200 Mohler answers graded by the four models, plus one re-execution session and one set of negative controls. These results shaped the design and are reported as a pilot, not as confirmatory evidence.
- **AR-ASAG human grades only:** score scale, agreement between the two graders (Pearson r = 0.8385) and their pass rates (67.0% and 69.1% at 2.5). No model has graded any AR-ASAG answer yet.
- **Mohler beyond the 200 pilot answers:** human grades only; no model outputs.

Any change made after the first full run is logged as a deviation (Section 7), with its date and reason.

## Research questions and hypotheses

**G1. Version drift.** When an open-weight grading model is replaced by its successor, how often does a student’s pass/fail decision change, and how does this compare with disagreement between two human graders?

- **H1a (estimation, no direction set):** for each dataset and each version pair, we estimate the pass/fail flip rate between versions and the flip rate between the two human graders, with 95% confidence intervals. We do not predict which is larger.
- **H1b (direction):** version flips are not symmetric, i.e. fail→pass and pass→fail changes differ in number (exact McNemar test).
- **H1c (score level):** we estimate the share of answers whose integer score changes between versions, and quadratic weighted kappa (QWK) between versions, against the same measures between humans.

**G2. Re-execution.** If the model weights, prompt, decoding settings and execution environment are committed, does an independent re-execution reproduce the committed output?

- **H2a:** in an independent session with the identical configuration, 100% of raw outputs are byte-identical. A single mismatch falsifies byte-level reproducibility for that configuration.
- **H2b (estimation):** when one environment factor changes (attention kernel, batch size, precision, device placement), we estimate the share of raw outputs and of parsed scores that still match. No threshold is set in advance.
- **H2c:** the share of matches is lower for longer outputs (score with justification) than for score-only outputs.

## Data

Two public datasets, each with two independent human grades per answer, are used in full.

| Dataset | Language, domain | Answers | Questions | Human scale | Source and licence |
| --- | --- | --- | --- | --- | --- |
| Mohler | English, computer science | 2,273 | 80 | 0–5 (E11, E12 rescaled from 0–10) | Hugging Face `Viswa45/ASAG`, config `cleaned`, split `open_ended`; CC BY 4.0 |
| AR-ASAG | Arabic, information security | 2,133 | 48 (5 question types) | 0–5, steps of 0.25 | Mendeley Data, DOI 10.17632/dj95jh332j.1, XML version; CC BY 4.0 |

**Preprocessing.**

- Mohler: the same loading and rescaling code as the pilot. The 200 pilot answers are kept in the full set; a sensitivity analysis excludes them.
- AR-ASAG: answers are read from `Questions- Students Answers - Grade1 - Grade2 - Average Gold.xml`. Each answer’s `Question_ID` (for example `1.3`) is joined to the question and model answer whose `Question_Type.Question_ID` matches. The downloaded archive has SHA-256 `875ba6574bf8e3bd6cb007464085973c6be64a281c460ccff409e1e426f96a57`.
- Human grades are used as published (Mark1, Mark2); they are not averaged for the flip analysis.

**Exclusions.** Answers with empty text are not sent to the models and are reported by count (AR-ASAG: 1). No other answer is excluded.

## Models, prompts and decoding

Four open-weight models form two successive-version pairs. Each is loaded at the repository revision recorded on 24 Dec 2026.

| Pair | Older version (commit) | Newer version (commit) |
| --- | --- | --- |
| Qwen | Qwen/Qwen2.5-7B-Instruct (`a09a3545`) | Qwen/Qwen3-8B (`b968826d`) |
| Phi | microsoft/Phi-3-mini-4k-instruct (`f39ac1d2`) | microsoft/Phi-3.5-mini-instruct (`2fe19245`) |

**Prompts.** The pilot prompt (SHA-256 `86ea05cf…`) is used unchanged for both datasets: an English instruction with the question, reference answer and student answer inserted as they are, in English or Arabic. Thinking mode is disabled where the chat template allows it.

**Two output modes.**

1. *Score only*: “Reply with the integer only”, at most 8 new tokens. The score is the first digit 0–5 in the output.
2. *Score with justification*: the model gives `Score: <0–5>` on the first line and a justification of at most two sentences, at most 128 new tokens. The score is read from `Score:`; if absent, from the first digit 0–5. It ends with: “Reply in exactly this format: Score: \<integer from 0 to 5> on the first line, then Reason: \<at most two sentences>.” With the same system message, its SHA-256 is 4b73daa556db85ee498bffe8f53ccbf084860d4d2e9b1592e135893bb1299502. Because each call writes up to 128 tokens, this mode is run on the control subset only (Section 6).

Outputs with no digit 0–5 are counted as unparseable and reported per model. Outputs such as `4.5` are read as their first digit (4); their number is reported.

**Decoding and environment (baseline).** Greedy decoding, batch size 1, float16, SDPA attention, model split over two Tesla T4 GPUs by `device_map=auto`, Kaggle image with Python 3.13.16, Torch 2.11.0+cu130, transformers 5.27.1. Every call is saved with its raw text and a SHA-256 hash, together with an environment manifest.

## G1 analysis

All G1 analyses use the score-only outputs of the baseline run on all answers, computed separately for each dataset and each version pair.

**Pass/fail decision.** Pass = score ≥ 2.5 (primary). Robustness: score ≥ 3.0. Integer model scores give the same decision at both thresholds; human scores in steps of 0.25 or 0.5 do not, so the robustness check concerns the human comparison.

**Measures.**

| Measure | Between versions | Between human graders |
| --- | --- | --- |
| Pass/fail flip rate | older vs newer model | Mark1 vs Mark2 |
| Fail→pass and pass→fail counts | yes | yes |
| Exact-score change rate | integer scores | not comparable (different scales); reported descriptively |
| QWK | integer scores | scores × 4, rounded to integers (0–20) |
| Pass rate | each model | each grader |
| Agreement with each human (QWK, flip rate) | each model | — |

**Uncertainty.** 95% percentile bootstrap intervals, 10,000 resamples, resampling questions with all their answers (cluster bootstrap), seed 2027. The difference between the version flip rate and the human flip rate gets its own paired bootstrap interval.

**Tests.** Exact McNemar test (two-sided binomial test on the discordant pairs) for each dataset and version pair: four primary tests, Holm-corrected at α = 0.05. The human McNemar test is reported as a reference.

**Sensitivity analyses.** (a) Mohler without the 200 pilot answers. (b) Unparseable outputs counted as fail instead of excluded. (c) Results by AR-ASAG question type.

## G2 analysis

G2 compares each run with the baseline run, answer by answer, on raw text (byte identity) and on the parsed score.

| Run | What differs from the baseline | Answers | Output modes | Models |
| --- | --- | --- | --- | --- |
| Re-execution | nothing; new, independent session | score only: all answers; with justification: control subset | both | all 4 |
| eager | attention kernel: eager | control subset | both | all 4 |
| batch8 | batch of 8, left padding | control subset | both | all 4 |
| fp32 | float32 | control subset | both | Phi only (Qwen does not fit on 2×T4) |
| gpu1 | one GPU instead of two | control subset | both | Phi only (Qwen does not fit on one T4) |

The baseline run itself covers all answers in score-only mode and the control subset in justification mode. The control subset is 200 answers per dataset, drawn once with seed 2027, stratified by question, and saved with its hash before any control is run.

**Measures.** For each run, model, dataset and mode: share of byte-identical raw outputs, share of identical parsed scores, and number of pass/fail changes, each with an exact Clopper–Pearson 95% interval. A per-model digest (SHA-256 of the sorted answer-ID and raw-text pairs) is compared with the baseline digest.

**Decision rules.**

- H2a holds for a configuration only if the re-execution digest equals the baseline digest. Any mismatch is reported with the differing outputs.
- For H2b, an environment factor is called *output-relevant* if it changes at least one raw output, and *decision-relevant* if it changes at least one pass/fail decision.
- H2c is examined by comparing match rates between output modes; with expected counts this small, the comparison is descriptive and no test is run.

## Reporting, deviations and limits

**Reported in all cases.** Every pre-specified measure is reported for every dataset, pair and run, including null and unfavourable results. Unparseable and half-point outputs are counted per model. Raw outputs, manifests, code and this plan are published in the repository.

**Deviations.** Any change after the first full run (prompt, parsing, exclusions, models, tests) is listed in a dated deviation log with its reason and, where possible, the result under the original plan.

**Known limits stated in advance.**

- One hardware type (Tesla T4) and one software image; cross-hardware re-execution is not tested.
- Two version pairs from two families; results may not extend to hosted models or other families.
- AR-ASAG is graded with an English instruction; an Arabic instruction is not tested.
- Phi models may grade Arabic poorly; this is reported as found, not corrected.
- Human grades are treated as two observations of grading, not as ground truth.
