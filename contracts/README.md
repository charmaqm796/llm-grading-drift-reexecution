# G3 – appeal contract for committed AI grades

`contracts/EduAppeal.sol` lets a student appeal an AI-assisted grade and keeps the appeal decidable after the
grading model is withdrawn: every path to a final grade passes through a human (grader, reviewer or admin).

Reproduce (Node.js with solc-js 0.8.24; Python 3.13 with web3 and eth-tester, as in https://github.com/charmaqm796/educhain-batching-evaluation):

```bash
node compile.js contracts/EduAppeal.sol EduAppeal build/EduAppeal.json
python test_g3.py      # -> results/g3_properties.json, results/g3_gas.json
```

Settings: solc 0.8.24, optimizer 200 runs, EVM version paris, local EVM (py-evm via eth-tester).
The tests try to break rules A1–A12 listed in the article (Section 4.5) and run one end-to-end exam in which the
model is withdrawn while two appeals are open. Passing tests are evidence, not a formal proof or an audit.

## Additional checks

- `contracts/EduAppealPrivate.sol`: same rules, but grades and AI scores are stored as salted commitments
  (`client.py` computes them, the salted answer hash and the salted output digest). `python test_g3_private.py` re-runs A1–A12 and adds
  privacy properties P1–P4. P4 checks that a score-only output cannot be recovered by hashing candidate outputs.
- `python fuzz_g3.py <EduAppeal|EduAppealPrivate> 3000 <seed>`: differential fuzzing against a reference model of
  the rules (random actions by random accounts; the contract must accept exactly what the model accepts and hold
  the same state). Seeds 1–3 for both contracts are logged in `results/fuzz_log.jsonl`.
- Mutation check: `mutation/M1–M3.sol` each remove one check; the fuzzer detects all three (`results/mutation.json`).
- Static analysis: Slither (102 detectors) reports only the use of block timestamps for deadlines, in both contracts.
