"""Tests for EduAppealPrivate (grades and AI scores as salted commitments) and for salted answer hashes and output digests.
Re-runs properties A1-A12 in their commitment form and adds four privacy properties P1-P4.
Usage: python test_g3_private.py -> results/g3_private_properties.json, results/g3_private_gas.json"""
import json, os, hashlib
from web3 import Web3, EthereumTesterProvider
import client as CL

HERE = os.path.dirname(os.path.abspath(__file__))
ART = json.load(open(os.path.join(HERE, "build", "EduAppealPrivate.json")))
H = lambda s: bytes(Web3.keccak(text=s)); Z = b"\0" * 32
WINDOW, DECIDE = 7 * 86400, 14 * 86400
TEXTS = ["Sharing a password by e-mail exposes the account to interception",
         "Phishing tricks the user into giving credentials", "A firewall filters network traffic"]

class Env:
    def __init__(self):
        self.w3 = Web3(EthereumTesterProvider()); self.t = self.w3.provider.ethereum_tester
        a = self.w3.eth.accounts
        self.admin, self.engine, self.grader, self.reviewer, self.student, self.other, self.newadmin, self.reviewer2 = a[:8]
        C = self.w3.eth.contract(abi=ART["abi"], bytecode=ART["bytecode"])
        r = self.rc(C.constructor().transact({"from": self.admin}))
        self.c = self.w3.eth.contract(address=r.contractAddress, abi=ART["abi"]); f = self.c.functions
        self.errors = {}
        for e_ in ART["abi"]:
            if e_["type"] == "error":
                sel = bytes(Web3.keccak(text=f"{e_['name']}()")[:4]); self.errors[sel.hex()] = e_["name"]; self.errors[repr(sel)] = e_["name"]
        self.gas = {"deploy": r.gasUsed}
        for role, who in [("ENGINE", self.engine), ("GRADER", self.grader), ("REVIEWER", self.reviewer), ("REVIEWER", self.reviewer2)]:
            self.tx(f.setRole(H(role), who, True), self.admin)
        self.cfg = H("cfg-1"); self.cfg2 = H("cfg-2")
        self.tx(f.registerConfig(self.cfg), self.admin); self.tx(f.registerConfig(self.cfg2), self.admin)
        self.exam = H("SEC-101 final 2027"); self.tx(f.openExam(self.exam, WINDOW, DECIDE), self.admin)
        self.raw = "4"; self.dsalt = CL.new_salt(); self.digest = CL.output_digest(self.raw, self.dsalt); self.n = 0; self.salts = {}
    def rc(self, h): return self.w3.eth.get_transaction_receipt(h)
    def tx(self, fn, s): return self.rc(fn.transact({"from": s})).gasUsed
    def rev(self, fn, s, call=False):
        try:
            (fn.call() if call else fn.transact({"from": s})); return None
        except Exception as e:
            st = str(e)
            for k, v in self.errors.items():
                if k in st: return v
            return "revert"
    def travel(self, secs): self.t.time_travel(self.w3.eth.get_block("latest")["timestamp"] + secs)
    def cm(self, aid, v):
        salt = CL.new_salt(); self.salts[(aid, v)] = salt; return CL.commit(self.exam, aid, v, salt)
    def answer(self, upto="AIGraded", text=None):
        self.n += 1; aid = H(f"a{self.n}"); f = self.c.functions; asalt = CL.new_salt()
        g = self.tx(f.recordAIGrade(self.exam, aid, self.student, self.cfg, CL.answer_hash(text or TEXTS[0] + str(self.n), asalt), self.digest, self.cm(aid, 4)), self.engine)
        if upto == "AIGraded": return aid, g
        g = self.tx(f.validate(self.exam, aid, self.cm(aid, 4)), self.grader)
        if upto == "Validated": return aid, g
        g = self.tx(f.fileAppeal(self.exam, aid, 1, Z), self.student); return aid, g
    def st(self, aid): return self.c.functions.getAnswer(self.exam, aid).call()[0]

res = []
def check(pid, prop, cases):
    ok = all(c[1] == c[2] for c in cases)
    res.append({"id": pid, "property": prop, "holds": ok, "cases": [{"attempt": c[0], "expected": c[2], "got": c[1]} for c in cases]})
    print(("PASS " if ok else "FAIL ") + pid, prop); [print("    ", c) for c in cases if c[1] != c[2]]

e = Env(); f = e.c.functions; ex = e.exam
e.tx(f.withdrawConfig(e.cfg2), e.admin)
check("A1", "Only a registered engine records AI grades, only under an active configuration", [
    ("unregistered address", e.rev(f.recordAIGrade(ex, H("x1"), e.student, e.cfg, Z, Z, Z), e.other), "NotEngine"),
    ("unknown configuration", e.rev(f.recordAIGrade(ex, H("x2"), e.student, H("u"), Z, Z, Z), e.engine), "UnknownConfig"),
    ("withdrawn configuration", e.rev(f.recordAIGrade(ex, H("x3"), e.student, e.cfg2, Z, Z, Z), e.engine), "ConfigWithdrawn"),
    ("same answer twice", (lambda a: e.rev(f.recordAIGrade(ex, a, e.student, e.cfg, Z, Z, Z), e.engine))(e.answer()[0]), "BadState")])
a, _ = e.answer(); e.travel(WINDOW + 10)
check("A2", "An AI score never becomes official on its own", [
    ("verify official grade before validation", e.rev(f.verifyGrade(ex, a, 4, e.salts[(a, 4)]), None, call=True), "BadState"),
    ("finalise before validation", e.rev(f.finalise(ex, a), e.other), "BadState")])
a, _ = e.answer(); e.tx(f.setRole(H("GRADER"), e.engine, True), e.admin)
check("A3", "The grader who validates is not the engine that graded", [("engine validates own grade", e.rev(f.validate(ex, a, Z), e.engine), "SameAsEngine")])
e.tx(f.setRole(H("GRADER"), e.engine, False), e.admin)
a, _ = e.answer("Validated"); b, _ = e.answer("Validated")
r1 = e.rev(f.fileAppeal(ex, a, 1, Z), e.other); e.tx(f.fileAppeal(ex, a, 1, Z), e.student); r2 = e.rev(f.fileAppeal(ex, a, 1, Z), e.student)
e.travel(WINDOW + 10); r3 = e.rev(f.fileAppeal(ex, b, 1, Z), e.student)
check("A4", "Only the student files the appeal, within the window, once", [("another address", r1, "NotStudent"), ("second appeal", r2, "BadState"), ("after window", r3, "WindowClosed")])
a, _ = e.answer("Validated"); e.tx(f.setRole(H("REVIEWER"), e.grader, True), e.admin); e.tx(f.fileAppeal(ex, a, 1, Z), e.student)
check("A5", "The reviewer is not the grader who validated", [("grader decides own grade", e.rev(f.decide(ex, a, True, Z, 1), e.grader), "SameAsGrader")])
e.tx(f.setRole(H("REVIEWER"), e.grader, False), e.admin)
a, _ = e.answer("Appealed"); e.tx(f.decide(ex, a, False, e.cm(a, 3), 2), e.reviewer)
check("A6", "A decided or final grade cannot change again", [
    ("second decision", e.rev(f.decide(ex, a, False, e.cm(a, 5), 2), e.reviewer2), "BadState"),
    ("grader re-validates", e.rev(f.validate(ex, a, Z), e.grader), "BadState"),
    ("new grade opens the commitment", f.verifyGrade(ex, a, 3, e.salts[(a, 3)]).call(), True),
    ("old validated grade no longer opens it", f.verifyGrade(ex, a, 4, e.salts[(a, 4)]).call(), False)])
a, _ = e.answer("Validated"); b, _ = e.answer("Appealed"); c, _ = e.answer("Appealed")
e.tx(f.withdrawConfig(e.cfg), e.admin)
rn = e.rev(f.recordAIGrade(ex, H("after"), e.student, e.cfg, Z, Z, Z), e.engine); rf = e.rev(f.fileAppeal(ex, a, 1, Z), e.student); rd = e.rev(f.decide(ex, b, True, Z, 1), e.reviewer)
e.travel(DECIDE + 10); re_ = e.rev(f.escalate(ex, c), e.student); ra = e.rev(f.decideEscalation(ex, c, e.cm(c, 2), 3), e.admin)
check("A7", "Withdrawal blocks new AI grades but no appeal step", [("new AI grade", rn, "ConfigWithdrawn"), ("file", rf, None), ("decide", rd, None), ("escalate", re_, None), ("admin decides", ra, None), ("final", e.st(c), 5)])
e.cfg = H("cfg-3"); e.tx(f.registerConfig(e.cfg), e.admin)
a, _ = e.answer("Validated"); e.tx(f.fileAppeal(ex, a, 2, CL.output_digest("5", e.dsalt)), e.student)
b, _ = e.answer("Validated"); e.tx(f.fileAppeal(ex, b, 2, CL.output_digest(e.raw, e.dsalt)), e.student)
check("A8", "An irreproducible answer cannot be upheld by its AI score alone", [
    ("flagged", f.getAnswer(ex, a).call()[1], True), ("uphold", e.rev(f.decide(ex, a, True, Z, 1), e.reviewer), "CannotUpholdIrreproducible"),
    ("own grade", e.rev(f.decide(ex, a, False, e.cm(a, 4), 4), e.reviewer), None),
    ("matching digest leaves the answer reproducible", f.getAnswer(ex, b).call()[1], False)])
a, _ = e.answer("Appealed"); r_early = e.rev(f.escalate(ex, a), e.student); e.travel(DECIDE + 10)
r_late = e.rev(f.decide(ex, a, True, Z, 1), e.reviewer); e.tx(f.escalate(ex, a), e.student); r_na = e.rev(f.decideEscalation(ex, a, Z, 1), e.reviewer)
check("A9", "Escalation after the deadline; only the admin decides it", [("early", r_early, "DecisionTimeNotOver"), ("late reviewer", r_late, "DecisionTimeOver"), ("non-admin", r_na, "NotAdmin")])
ev = {}
for name in ["AIGradeRecorded", "GradeValidated", "AppealFiled", "AppealDecided", "AppealEscalated", "EscalationDecided", "GradeFinalised"]:
    for lg in getattr(e.c.events, name).get_logs(from_block=0): ev.setdefault(bytes(lg.args.answerId), []).append((lg.blockNumber, lg.logIndex, name, dict(lg.args)))
mism = 0
for aid, lst in ev.items():
    lst.sort(); s_ = 0; gc = None
    for _, _, n, ar in lst:
        s_ = {"AIGradeRecorded": 1, "GradeValidated": 2, "AppealFiled": 3, "AppealEscalated": 4, "GradeFinalised": 5}.get(n, s_)
        if "gradeCommit" in ar: gc = ar["gradeCommit"]
    ans = f.getAnswer(ex, aid).call()
    if ans[0] != s_ or (s_ >= 2 and ans[3] != gc): mism += 1
check("A10", "The history of every answer can be rebuilt from events", [(f"answers rebuilt ({len(ev)})", mism, 0)])
r_u = e.rev(f.acceptAdmin(), e.other); e.tx(f.transferAdmin(e.newadmin), e.admin); e.tx(f.acceptAdmin(), e.newadmin)
check("A11", "Admin powers hand over in two steps", [("accept without nomination", r_u, "NotPendingAdmin"), ("old admin after", e.rev(f.openExam(H("e3"), 1, 1), e.admin), "NotAdmin")])
needle = TEXTS[0].encode(); found = 0
for bn in range(e.w3.eth.block_number + 1):
    for th in e.w3.eth.get_block(bn)["transactions"]:
        if needle in bytes(e.w3.eth.get_transaction(th)["input"]): found += 1
check("A12", "Nothing on-chain reveals the answer text", [("transactions containing the text", found, 0)])

# Privacy properties
p = Env(); g = p.c.functions; ex2 = p.exam
aid, _ = p.answer("Validated", text=TEXTS[1]); p.travel(WINDOW + 10); p.tx(g.finalise(ex2, aid), p.other)
stored = g.getAnswer(ex2, aid).call()
# P1: an observer who tries every grade 0..100 cannot tell the grade without the salt
hits = sum(CL.commit(ex2, aid, v, Z) == stored[3] for v in range(101))
check("P1", "Grades and AI scores cannot be read or brute-forced from the chain without the salt", [
    ("grade values 0-100 matching the commitment with a guessed salt", hits, 0),
    ("grade opens with the right salt", g.verifyGrade(ex2, aid, 4, p.salts[(aid, 4)]).call(), True),
    ("wrong grade with the right salt", g.verifyGrade(ex2, aid, 3, p.salts[(aid, 4)]).call(), False)])
# P2: a dictionary attack on the salted answer hash fails; on an unsalted hash it would succeed
cands = TEXTS + [t.lower() for t in TEXTS]
salted_hit = sum(hashlib.sha256(c.encode()).digest() == stored[10] for c in cands)
unsalted_example = hashlib.sha256(TEXTS[1].encode()).digest()
unsalted_hit = sum(hashlib.sha256(c.encode()).digest() == unsalted_example for c in cands)
check("P2", "Salted answer hashes resist guessing the answer text", [
    ("candidate texts matching the salted hash", salted_hit, 0), ("same attack on an unsalted hash (for comparison)", unsalted_hit, 1)])
# P3: a revealed grade above the scale is refused
check("P3", "A revealed grade outside the scale is refused", [("reveal 101", p.rev(g.verifyGrade(ex2, aid, 101, Z), None, call=True), "ScoreOutOfRange")])

# P4: score-only outputs are short, so an observer can hash every candidate; the salt must defeat that attack
outs = [f"{pre}{v}{post}" for v in range(6) for pre in ("", "Score: ") for post in ("", "\n", " ")]
recorded = [bytes(lg.args.outputDigest) for lg in p.c.events.AIGradeRecorded().get_logs(from_block=0)]
plain = hashlib.sha256(p.raw.encode()).digest()
check("P4", "The output digest does not reveal a score-only output without the salt", [
    ("candidate outputs matching the stored digest", sum(hashlib.sha256(o.encode()).digest() == stored[11] for o in outs), 0),
    ("candidate outputs matching the digests in the event log", sum(hashlib.sha256(o.encode()).digest() in recorded for o in outs), 0),
    ("same attack on an unsalted digest (for comparison)", sum(hashlib.sha256(o.encode()).digest() == plain for o in outs), 1),
    ("holder of the salt can match a re-execution", CL.output_digest(p.raw, p.dsalt) == stored[11], True)])

# Gas
q = Env(); h = q.c.functions; gas = dict(q.gas); a = H("g1")
gas["recordAIGrade"] = q.tx(h.recordAIGrade(q.exam, a, q.student, q.cfg, CL.answer_hash("x", CL.new_salt()), q.digest, q.cm(a, 4)), q.engine)
gas["validate"] = q.tx(h.validate(q.exam, a, q.cm(a, 4)), q.grader)
gas["fileAppeal (no re-execution digest)"] = q.tx(h.fileAppeal(q.exam, a, 1, Z), q.student)
gas["decide (uphold)"] = q.tx(h.decide(q.exam, a, True, Z, 1), q.reviewer)
b = H("g2"); q.tx(h.recordAIGrade(q.exam, b, q.student, q.cfg, Z, q.digest, q.cm(b, 4)), q.engine); q.tx(h.validate(q.exam, b, q.cm(b, 4)), q.grader)
q.travel(WINDOW + 10); gas["finalise"] = q.tx(h.finalise(q.exam, b), q.other)
gas["path: AI grade + validate + finalise (no appeal)"] = gas["recordAIGrade"] + gas["validate"] + gas["finalise"]
gas["path: AI grade + validate + appeal + decide"] = gas["recordAIGrade"] + gas["validate"] + gas["fileAppeal (no re-execution digest)"] + gas["decide (uphold)"]
for k, v in gas.items(): print(f"  {k:52s} {v:>9,}")
with open(os.path.join(HERE, "results", "g3_private_properties.json"), "w") as fp:
    json.dump({"compiler": ART["compiler"], "properties": res, "all_hold": all(r["holds"] for r in res)}, fp, indent=1)
with open(os.path.join(HERE, "results", "g3_private_gas.json"), "w") as fp: json.dump(gas, fp, indent=1)
print("ALL HOLD:", all(r["holds"] for r in res))
