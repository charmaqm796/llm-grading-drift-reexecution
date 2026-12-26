"""Differential fuzzing of EduAppeal / EduAppealPrivate against a reference model of the G3 rules.
Random actions by random accounts; after each step the contract must (a) accept exactly the calls the
model accepts and (b) hold exactly the model's state. The model is written from the design rules, not
from the contract code. Usage: python fuzz_g3.py <EduAppeal|EduAppealPrivate> <steps> <seed>"""
import json, os, sys, random, hashlib
from web3 import Web3, EthereumTesterProvider
import client as CL

V, STEPS, SEED = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
PRIV = V == "EduAppealPrivate"
_d = os.path.dirname(os.path.abspath(__file__))
ART = json.load(open(os.path.join(_d, "mutation" if V.startswith("Mut") else "build", V + ".json")))
H = lambda s: bytes(Web3.keccak(text=s)); Z = b"\0" * 32; DAY = 86400
W, D = 7 * DAY, 14 * DAY
rng = random.Random(SEED)
w3 = Web3(EthereumTesterProvider()); T = w3.provider.ethereum_tester; acc = w3.eth.accounts[:7]
admin = acc[0]
C = w3.eth.contract(abi=ART["abi"], bytecode=ART["bytecode"])
c = w3.eth.contract(address=w3.eth.get_transaction_receipt(C.constructor().transact({"from": admin})).contractAddress, abi=ART["abi"]); f = c.functions
EXAM = H("exam"); f.openExam(EXAM, W, D).transact({"from": admin})
CFGS = [H("cfg-a"), H("cfg-b"), H("cfg-c")]  # cfg-c never registered
for k in CFGS[:2]: f.registerConfig(k).transact({"from": admin})
IDS = [H(f"ans-{i}") for i in range(120)]
DIG = hashlib.sha256(b"out").digest(); BAD = hashlib.sha256(b"other").digest()
ROLES = {"ENGINE": set(), "GRADER": set(), "REVIEWER": set()}
withdrawn = set(); registered = set(CFGS[:2])
M = {i: {"st": 0} for i in IDS}   # reference model per answer
salts = {}
for role, who_ in [("ENGINE", acc[1]), ("GRADER", acc[2]), ("REVIEWER", acc[3]), ("GRADER", acc[4]), ("REVIEWER", acc[4])]:
    f.setRole(H(role), who_, True).transact({"from": admin}); ROLES[role].add(who_)
LIKELY = {"record": [acc[1]], "validate": [acc[2], acc[4], acc[1]], "appeal": [acc[6]], "appeal_bad": [acc[6]],
          "decide_up": [acc[3], acc[4]], "decide_own": [acc[3], acc[4]], "escalate": [acc[6]], "esc_decide": [admin], "withdraw": [admin], "role": [admin]}

def val(aid, v):
    if not PRIV: return v
    s = CL.new_salt(); salts[(aid, v, s)] = 1; return CL.commit(EXAM, aid, v, s)
def now_next(): return w3.eth.get_block("latest")["timestamp"] + 1
def send(fn, who):
    try:
        h = fn.transact({"from": who}); r = w3.eth.get_transaction_receipt(h)
        return True, w3.eth.get_block(r.blockNumber)["timestamp"]
    except Exception:
        return False, None

counts = {}; mism = []
for step in range(STEPS):
    act = rng.choice(["record", "validate", "appeal", "appeal_bad", "decide_up", "decide_own", "escalate", "esc_decide", "finalise", "withdraw"])
    if rng.random() < 0.07: act = "travel"
    if rng.random() < 0.03: act = "role"
    NEED = {"record": 0, "validate": 1, "appeal": 2, "appeal_bad": 2, "finalise": 2, "decide_up": 3, "decide_own": 3, "escalate": 3, "esc_decide": 4}
    fit = [a for a in IDS if M[a]["st"] == NEED.get(act, -1)]
    aid = rng.choice(fit) if fit and rng.random() < 0.75 else rng.choice(IDS); m = M[aid]; t = now_next()
    who = rng.choice(LIKELY.get(act, acc)) if rng.random() < 0.75 else rng.choice(acc)
    if act == "withdraw" and rng.random() < 0.8: act = "travel"   # keep withdrawals rare
    if act == "travel":
        T.time_travel(w3.eth.get_block("latest")["timestamp"] + int(rng.choice([0.6, 0.6, 2.5, 8.3, 15.1]) * DAY)); continue
    if act == "role":
        role = rng.choice(list(ROLES)); tgt = rng.choice(acc[1:]); on = rng.random() < 0.6
        exp = who == admin; ok, _ = send(f.setRole(H(role), tgt, on), who)
        if ok and exp: (ROLES[role].add if on else ROLES[role].discard)(tgt)
    elif act == "record":
        cfg = rng.choice(CFGS); score = rng.choice([0, 3, 5, 100] + ([] if PRIV else [101]))
        exp = who in ROLES["ENGINE"] and cfg in registered and cfg not in withdrawn and m["st"] == 0 and (PRIV or score <= 100)
        ok, ts = send(f.recordAIGrade(EXAM, aid, acc[6], cfg, H("a"), DIG, val(aid, score)), who)
        if ok: m.update(st=1, engine=who, student=acc[6])
    elif act == "validate":
        g = rng.choice([2, 4] + ([] if PRIV else [101]))
        exp = who in ROLES["GRADER"] and m["st"] == 1 and who != m.get("engine") and (PRIV or g <= 100)
        ok, ts = send(f.validate(EXAM, aid, val(aid, g)), who)
        if ok: m.update(st=2, grader=who, vat=ts, grade=g)
    elif act in ("appeal", "appeal_bad"):
        dg = BAD if act == "appeal_bad" else rng.choice([Z, DIG])
        exp = m["st"] == 2 and who == m.get("student") and t <= m["vat"] + W
        ok, ts = send(f.fileAppeal(EXAM, aid, 1, dg), who)
        if ok:
            if ts > m["vat"] + W: mism.append((step, "appeal accepted after window"))
            m.update(st=3, aat=ts, irr=dg == BAD)
    elif act in ("decide_up", "decide_own"):
        up = act == "decide_up"; g = 3
        exp = who in ROLES["REVIEWER"] and m["st"] == 3 and who != m.get("grader") and t <= m["aat"] + D and not (up and m.get("irr"))
        ok, ts = send(f.decide(EXAM, aid, up, val(aid, g) if not up else (Z if PRIV else 0), 1), who)
        if ok: m.update(st=5, grade=m["grade"] if up else g)
    elif act == "escalate":
        exp = m["st"] == 3 and who == m.get("student") and t > m["aat"] + D
        ok, ts = send(f.escalate(EXAM, aid), who)
        if ok: m.update(st=4)
    elif act == "esc_decide":
        exp = who == admin and m["st"] == 4
        ok, ts = send(f.decideEscalation(EXAM, aid, val(aid, 1), 3), who)
        if ok: m.update(st=5, grade=1)
    elif act == "finalise":
        exp = m["st"] == 2 and t > m["vat"] + W
        ok, ts = send(f.finalise(EXAM, aid), who)
        if ok: m.update(st=5)
    elif act == "withdraw":
        cfg = rng.choice(CFGS[1:]); exp = who == admin and cfg in registered   # cfg-a stays active; cfg-b may be withdrawn
        ok, ts = send(f.withdrawConfig(cfg), who)
        if ok: withdrawn.add(cfg)
    counts[(act, ok)] = counts.get((act, ok), 0) + 1
    if ok != exp: mism.append((step, act, "contract accepted" if ok else "contract refused", "model expected the opposite"))
    # state agreement for every answer
    for a in (IDS if step % 50 == 0 else [aid]):
        s = f.getAnswer(EXAM, a).call()
        if s[0] != M[a]["st"]: mism.append((step, "state differs", a.hex()[:8], s[0], M[a]["st"]))
        if not PRIV and M[a]["st"] >= 2 and s[3] != M[a]["grade"]: mism.append((step, "grade differs", a.hex()[:8], s[3], M[a]["grade"]))
    if len(mism) > 5: break

for a in IDS:   # final full check
    s = f.getAnswer(EXAM, a).call()
    if s[0] != M[a]["st"]: mism.append(("end", "state differs", a.hex()[:8], s[0], M[a]["st"]))
    if not PRIV and M[a]["st"] >= 2 and s[3] != M[a]["grade"]: mism.append(("end", "grade differs", a.hex()[:8]))
finals = sum(M[a]["st"] == 5 for a in IDS)
summary = {"variant": V, "seed": SEED, "steps": STEPS, "mismatches": mism[:10], "n_mismatches": len(mism),
           "accepted_calls": sum(v for (a, ok), v in counts.items() if ok), "refused_calls": sum(v for (a, ok), v in counts.items() if not ok),
           "final_answers": sum(M[a]["st"] == 5 for a in IDS), "accepted_by_action": {a: counts.get((a, True), 0) for a in sorted({a for a, _ in counts})}}
print(json.dumps(summary))
