"""Executable tests for the G3 appeal contract (EduAppeal).
Each property test tries to break the property; it passes only if every forbidden call reverts
with the expected error and every required state is reached. Also measures gas per operation and
runs an end-to-end scenario in which the model is withdrawn while appeals are open.
Usage: python test_g3.py  -> results/g3_properties.json, results/g3_gas.json"""
import json, os, hashlib
from web3 import Web3, EthereumTesterProvider

HERE = os.path.dirname(os.path.abspath(__file__))
ART = json.load(open(os.path.join(HERE, "build", "EduAppeal.json")))
H = lambda s: bytes(Web3.keccak(text=s))
WINDOW, DECIDE = 7 * 86400, 14 * 86400
ANSWER_TEXT = "Sharing a password by e-mail exposes the account to interception"

class Env:
    def __init__(self):
        self.w3 = Web3(EthereumTesterProvider())
        self.t = self.w3.provider.ethereum_tester
        a = self.w3.eth.accounts
        self.admin, self.engine, self.grader, self.reviewer, self.student, self.other, self.newadmin, self.reviewer2 = a[:8]
        C = self.w3.eth.contract(abi=ART["abi"], bytecode=ART["bytecode"])
        r = self.rcpt(C.constructor().transact({"from": self.admin}))
        self.c = self.w3.eth.contract(address=r.contractAddress, abi=ART["abi"])
        self.errors = {}
        for e_ in ART["abi"]:
            if e_["type"] == "error":
                sel = bytes(Web3.keccak(text=f"{e_['name']}()")[:4])
                self.errors[sel.hex()] = e_["name"]; self.errors[repr(sel)] = e_["name"]
        f = self.c.functions
        self.gas = {"deploy": r.gasUsed}
        for role, who in [("ENGINE", self.engine), ("GRADER", self.grader), ("REVIEWER", self.reviewer), ("REVIEWER", self.reviewer2), ("GRADER", self.reviewer2)]:
            g = self.tx(f.setRole(H(role), who, True), self.admin)
        self.gas["setRole"] = g
        self.cfg = H("Qwen/Qwen2.5-7B-Instruct@a09a3545|prompt 86ea05cf|greedy fp16 sdpa bs1")
        self.cfg2 = H("Qwen/Qwen3-8B@b968826d|prompt 86ea05cf|greedy fp16 sdpa bs1")
        self.gas["registerConfig"] = self.tx(f.registerConfig(self.cfg), self.admin)
        self.tx(f.registerConfig(self.cfg2), self.admin)
        self.exam = H("SEC-101 final 2027")
        self.gas["openExam"] = self.tx(f.openExam(self.exam, WINDOW, DECIDE), self.admin)
        self.digest = hashlib.sha256(b"4").digest()
        self.n = 0

    def rcpt(self, h): return self.w3.eth.get_transaction_receipt(h)
    def tx(self, fn, sender): return self.rcpt(fn.transact({"from": sender})).gasUsed
    def reverts(self, fn, sender):
        try:
            fn.transact({"from": sender}); return None
        except Exception as e:
            s = str(e)
            for sel, name in self.errors.items():
                if sel in s: return name
            return "revert:" + s[:80]
    def travel(self, secs):
        ts = self.w3.eth.get_block("latest")["timestamp"] + secs
        self.t.time_travel(ts)
    def answer(self, state="AIGraded", cfg=None, student=None):
        """create an answer and move it to the requested state"""
        self.n += 1; aid = H(f"answer-{self.n}"); f = self.c.functions
        g = self.tx(f.recordAIGrade(self.exam, aid, student or self.student, cfg or self.cfg, H(ANSWER_TEXT + str(self.n)), self.digest, 4), self.engine)
        if state == "AIGraded": return aid, g
        g = self.tx(f.validate(self.exam, aid, 4), self.grader)
        if state == "Validated": return aid, g
        g = self.tx(f.fileAppeal(self.exam, aid, 1, b"\0" * 32), self.student)
        if state == "Appealed": return aid, g
        raise ValueError(state)
    def state(self, aid): return self.c.functions.getAnswer(self.exam, aid).call()[0]

S = {0: "None", 1: "AIGraded", 2: "Validated", 3: "Appealed", 4: "Escalated", 5: "Final"}
results = []
def check(pid, prop, cases):
    ok = all(c[1] == c[2] for c in cases)
    results.append({"id": pid, "property": prop, "holds": ok,
                    "cases": [{"attempt": c[0], "expected": c[2], "got": c[1]} for c in cases]})
    print(("PASS " if ok else "FAIL ") + pid, prop); [print("    ", c) for c in cases if c[1] != c[2]]

e = Env(); f = e.c.functions; ex = e.exam; z = b"\0" * 32
# A1
e.tx(f.withdrawConfig(e.cfg2), e.admin)
check("A1", "Only a registered engine records AI grades, only under an active configuration", [
    ("unregistered address", e.reverts(f.recordAIGrade(ex, H("x1"), e.student, e.cfg, z, z, 3), e.other), "NotEngine"),
    ("unknown configuration", e.reverts(f.recordAIGrade(ex, H("x2"), e.student, H("unknown"), z, z, 3), e.engine), "UnknownConfig"),
    ("withdrawn configuration", e.reverts(f.recordAIGrade(ex, H("x3"), e.student, e.cfg2, z, z, 3), e.engine), "ConfigWithdrawn"),
    ("closed exam", e.reverts(f.recordAIGrade(H("no exam"), H("x4"), e.student, e.cfg, z, z, 3), e.engine), "ExamClosed"),
    ("same answer twice", (lambda a: e.reverts(f.recordAIGrade(ex, a, e.student, e.cfg, z, z, 3), e.engine))(e.answer()[0]), "BadState"),
    ("score above maximum", e.reverts(f.recordAIGrade(ex, H("x5"), e.student, e.cfg, z, z, 101), e.engine), "ScoreOutOfRange"),
])
# A2
def call_rev(fn):
    try: fn.call(); return "no revert"
    except Exception as ex_:
        s = str(ex_)
        for sel, name in e.errors.items():
            if sel in s: return name
        return "revert"
a, _ = e.answer()
e.travel(WINDOW + 10)
check("A2", "An AI score never becomes official on its own", [
    ("official grade before validation", call_rev(f.officialGrade(ex, a)), "BadState"),
    ("finalise before validation, even after the window", e.reverts(f.finalise(ex, a), e.other), "BadState"),
    ("appeal before validation", e.reverts(f.fileAppeal(ex, a, 1, z), e.student), "BadState"),
])
# A3
a, _ = e.answer()
e.tx(f.setRole(H("GRADER"), e.engine, True), e.admin)
check("A3", "The grader who validates is not the engine that graded", [
    ("engine address validates its own grade", e.reverts(f.validate(ex, a, 4), e.engine), "SameAsEngine"),
    ("non-grader validates", e.reverts(f.validate(ex, a, 4), e.other), "NotGrader"),
])
e.tx(f.setRole(H("GRADER"), e.engine, False), e.admin)
# A4
a, _ = e.answer("Validated"); b, _ = e.answer("Validated")
r1 = e.reverts(f.fileAppeal(ex, a, 1, z), e.other)
e.tx(f.fileAppeal(ex, a, 1, z), e.student)
r2 = e.reverts(f.fileAppeal(ex, a, 1, z), e.student)
e.travel(WINDOW + 10)
r3 = e.reverts(f.fileAppeal(ex, b, 1, z), e.student)
check("A4", "Only the student files the appeal, within the window, once", [
    ("another address appeals", r1, "NotStudent"), ("second appeal", r2, "BadState"), ("after the window", r3, "WindowClosed")])
# A5
a, _ = e.answer("Validated")
e.tx(f.setRole(H("REVIEWER"), e.grader, True), e.admin)
e.tx(f.fileAppeal(ex, a, 1, z), e.student)
check("A5", "The reviewer is not the grader who validated", [
    ("grader decides the appeal on their own grade", e.reverts(f.decide(ex, a, True, 0, 1), e.grader), "SameAsGrader"),
    ("non-reviewer decides", e.reverts(f.decide(ex, a, True, 0, 1), e.other), "NotReviewer")])
e.tx(f.setRole(H("REVIEWER"), e.grader, False), e.admin)
# A6
a, _ = e.answer("Appealed")
e.tx(f.decide(ex, a, False, 3, 2), e.reviewer)
b, _ = e.answer("Validated"); e.travel(WINDOW + 10); e.tx(f.finalise(ex, b), e.other)
check("A6", "A decided or final grade cannot change again", [
    ("second decision", e.reverts(f.decide(ex, a, False, 5, 2), e.reviewer2), "BadState"),
    ("grader re-validates", e.reverts(f.validate(ex, a, 5), e.grader), "BadState"),
    ("admin decides as escalation", e.reverts(f.decideEscalation(ex, a, 5, 1), e.admin), "BadState"),
    ("appeal after finalisation", e.reverts(f.fileAppeal(ex, b, 1, z), e.student), "BadState"),
    ("official grade after decision", call_rev(f.officialGrade(ex, a)), "no revert"),
    ("value of official grade", f.officialGrade(ex, a).call(), 3)])
# A7
a, _ = e.answer("Validated"); b, _ = e.answer("Appealed"); c, _ = e.answer("Appealed")
e.tx(f.withdrawConfig(e.cfg), e.admin)
r_new = e.reverts(f.recordAIGrade(ex, H("after-withdrawal"), e.student, e.cfg, z, z, 3), e.engine)
r_file = e.reverts(f.fileAppeal(ex, a, 1, z), e.student)
r_dec = e.reverts(f.decide(ex, b, True, 0, 1), e.reviewer)
e.travel(DECIDE + 10)
r_esc = e.reverts(f.escalate(ex, c), e.student)
r_adm = e.reverts(f.decideEscalation(ex, c, 2, 3), e.admin)
check("A7", "Withdrawing the configuration blocks new AI grades but no appeal step", [
    ("new AI grade after withdrawal", r_new, "ConfigWithdrawn"), ("file appeal after withdrawal", r_file, None),
    ("reviewer decides after withdrawal", r_dec, None), ("escalate after withdrawal", r_esc, None),
    ("admin decides escalation after withdrawal", r_adm, None), ("final state of escalated answer", S[e.state(c)], "Final")])
e.cfg = H("cfg-3"); e.tx(f.registerConfig(e.cfg), e.admin)  # fresh configuration for the remaining tests
# A8
a, _ = e.answer("Validated")
bad = hashlib.sha256(b"5").digest()
e.tx(f.fileAppeal(ex, a, 2, bad), e.student)
irr = e.c.functions.getAnswer(ex, a).call()[1]
r_up = e.reverts(f.decide(ex, a, True, 0, 1), e.reviewer)
r_own = e.reverts(f.decide(ex, a, False, 4, 4), e.reviewer)
b, _ = e.answer("Validated"); e.tx(f.fileAppeal(ex, b, 2, e.digest), e.student)
irr_same = e.c.functions.getAnswer(ex, b).call()[1]
check("A8", "An irreproducible answer cannot be upheld by its AI score alone", [
    ("mismatching re-execution digest flags the answer", irr, True), ("reviewer upholds", r_up, "CannotUpholdIrreproducible"),
    ("reviewer enters own grade", r_own, None), ("matching digest leaves the answer reproducible", irr_same, False)])
# A9
a, _ = e.answer("Appealed")
r_early = e.reverts(f.escalate(ex, a), e.student)
e.travel(DECIDE + 10)
r_late_rev = e.reverts(f.decide(ex, a, True, 0, 1), e.reviewer)
r_other = e.reverts(f.escalate(ex, a), e.other)
e.tx(f.escalate(ex, a), e.student)
r_rev_after = e.reverts(f.decide(ex, a, True, 0, 1), e.reviewer)
r_nonadmin = e.reverts(f.decideEscalation(ex, a, 2, 1), e.reviewer)
check("A9", "An undecided appeal can be escalated after its deadline, and only the admin decides it", [
    ("escalate before the deadline", r_early, "DecisionTimeNotOver"), ("reviewer decides after the deadline", r_late_rev, "DecisionTimeOver"),
    ("another address escalates", r_other, "NotStudent"), ("reviewer decides after escalation", r_rev_after, "BadState"),
    ("non-admin decides escalation", r_nonadmin, "NotAdmin")])
# A10: rebuild every answer's final state from events and compare with storage
ev = {}
for name in ["AIGradeRecorded", "GradeValidated", "AppealFiled", "AppealDecided", "AppealEscalated", "EscalationDecided", "GradeFinalised"]:
    for lg in getattr(e.c.events, name).get_logs(from_block=0):
        ev.setdefault(bytes(lg.args.answerId), []).append((lg.blockNumber, lg.logIndex, name, dict(lg.args)))
mism = 0; n_checked = 0
for aid, lst in ev.items():
    lst.sort(); st = 0; grade = None
    for _, _, name, args in lst:
        if name == "AIGradeRecorded": st = 1
        elif name == "GradeValidated": st, grade = 2, args["grade"]
        elif name == "AppealFiled": st = 3
        elif name == "AppealEscalated": st = 4
        elif name in ("AppealDecided", "EscalationDecided"): grade = args["grade"]
        elif name == "GradeFinalised": st, grade = 5, args["grade"]
    s = e.c.functions.getAnswer(ex, aid).call(); n_checked += 1
    if s[0] != st or (st >= 2 and s[3] != grade): mism += 1
check("A10", "The full history of an answer can be rebuilt from events", [
    (f"answers rebuilt from events ({n_checked})", mism, 0)])
# A11
r_unacc = e.reverts(f.acceptAdmin(), e.other)
e.tx(f.transferAdmin(e.newadmin), e.admin)
still = e.reverts(f.openExam(H("e2"), 1, 1), e.admin)
e.tx(f.acceptAdmin(), e.newadmin)
old = e.reverts(f.openExam(H("e3"), 1, 1), e.admin)
new = e.reverts(f.openExam(H("e4"), 1, 1), e.newadmin)
check("A11", "Admin powers hand over in two steps", [
    ("accept without nomination", r_unacc, "NotPendingAdmin"), ("old admin before acceptance", still, None),
    ("old admin after acceptance", old, "NotAdmin"), ("new admin after acceptance", new, None)])
# A12: the answer text appears nowhere on-chain
needle = ANSWER_TEXT.encode()
found = 0
for bn in range(0, e.w3.eth.block_number + 1):
    for txh in e.w3.eth.get_block(bn)["transactions"]:
        t = e.w3.eth.get_transaction(txh)
        if needle in bytes(t["input"]): found += 1
        for lg in e.rcpt(txh)["logs"]:
            if needle in bytes(lg["data"]): found += 1
check("A12", "Nothing on-chain reveals the answer text", [("transactions or logs containing the answer text", found, 0)])

# Scenario: one exam end to end, model withdrawn while two appeals are open
s = Env(); g = s.c.functions; ids = []
for i in range(10): ids.append(s.answer("Validated")[0])
for aid in ids[:3]: s.tx(g.fileAppeal(s.exam, aid, 1, b"\0" * 32), s.student)
s.tx(g.decide(s.exam, ids[0], False, 3, 2), s.reviewer)
s.tx(g.withdrawConfig(s.cfg), s.admin)
s.tx(g.decide(s.exam, ids[1], True, 0, 1), s.reviewer)
s.travel(DECIDE + 10); s.tx(g.escalate(s.exam, ids[2]), s.student); s.tx(g.decideEscalation(s.exam, ids[2], 5, 3), s.admin)
for aid in ids[3:]: s.tx(g.finalise(s.exam, aid), s.other)
finals = [S[s.state(a)] for a in ids]; grades = [g.officialGrade(s.exam, a).call() for a in ids]
scen = {"answers": 10, "appeals": 3, "withdrawn_with_open_appeals": 2, "all_final": all(x == "Final" for x in finals), "grades": grades}
print("SCENARIO", scen)

# Gas per operation (fresh contract, typical path)
gq = Env(); h = gq.c.functions; z = b"\0" * 32
gas = dict(gq.gas)
gq.n += 1; a = H("g1"); gas["recordAIGrade"] = gq.tx(h.recordAIGrade(gq.exam, a, gq.student, gq.cfg, H("ans"), gq.digest, 4), gq.engine)
gas["validate"] = gq.tx(h.validate(gq.exam, a, 4), gq.grader)
gas["fileAppeal (no re-execution digest)"] = gq.tx(h.fileAppeal(gq.exam, a, 1, z), gq.student)
gas["decide (uphold)"] = gq.tx(h.decide(gq.exam, a, True, 0, 1), gq.reviewer)
b = H("g2"); gq.tx(h.recordAIGrade(gq.exam, b, gq.student, gq.cfg, H("ans2"), gq.digest, 4), gq.engine); gq.tx(h.validate(gq.exam, b, 4), gq.grader)
gas["fileAppeal (mismatching digest)"] = gq.tx(h.fileAppeal(gq.exam, b, 2, hashlib.sha256(b"5").digest()), gq.student)
gas["decide (own grade)"] = gq.tx(h.decide(gq.exam, b, False, 3, 4), gq.reviewer)
c = H("g3"); gq.tx(h.recordAIGrade(gq.exam, c, gq.student, gq.cfg, H("ans3"), gq.digest, 4), gq.engine); gq.tx(h.validate(gq.exam, c, 4), gq.grader); gq.tx(h.fileAppeal(gq.exam, c, 1, z), gq.student)
gq.travel(DECIDE + 10); gas["escalate"] = gq.tx(h.escalate(gq.exam, c), gq.student); gas["decideEscalation"] = gq.tx(h.decideEscalation(gq.exam, c, 3, 3), gq.admin)
d = H("g4"); gq.tx(h.recordAIGrade(gq.exam, d, gq.student, gq.cfg, H("ans4"), gq.digest, 4), gq.engine); gq.tx(h.validate(gq.exam, d, 4), gq.grader)
gq.travel(WINDOW + 10); gas["finalise"] = gq.tx(h.finalise(gq.exam, d), gq.other)
gas["withdrawConfig"] = gq.tx(h.withdrawConfig(gq.cfg), gq.admin)
gas["path: AI grade + validate + finalise (no appeal)"] = gas["recordAIGrade"] + gas["validate"] + gas["finalise"]
gas["path: AI grade + validate + appeal + decide"] = gas["recordAIGrade"] + gas["validate"] + gas["fileAppeal (no re-execution digest)"] + gas["decide (uphold)"]
for k, v in gas.items(): print(f"  {k:52s} {v:>9,}")

os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
with open(os.path.join(HERE, "results", "g3_properties.json"), "w") as fp: json.dump({"compiler": ART["compiler"], "optimizer_runs": ART["optimizer_runs"], "evmVersion": ART["evmVersion"],
           "properties": results, "scenario": scen, "all_hold": all(r["holds"] for r in results)},
          fp, indent=1)
with open(os.path.join(HERE, "results", "g3_gas.json"), "w") as fp: json.dump(gas, fp, indent=1)
print("ALL HOLD:", all(r["holds"] for r in results))
