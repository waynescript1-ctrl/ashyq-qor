"""Student club voting: python -m tools club demo|budget|ccf|page|live [--members N] [--lang kk|ru|en]

``demo``: a club of N members pays dues, the treasurer publishes a proposal (with a conflict-of-interest
disclosure and two milestones) and pins its text on chain, each member's eligibility is checked, votes are
collected, the tally is read, the spend waits for the result to be final, and the audit recounts everything.

``budget``: participatory budgeting. Three proposals compete for one budget; the approved ones are funded
from the top by weighted "yes" votes until the budget runs out (rule: :func:`allocate`).

``page``: the budget round as data for the page ``#/club`` (docs/club/page.json).

``live``: the club round of live run 6 on Zcash testnet (docs/LIVE_RUN_6.md), recomputed from its export
(docs/runs/live-run-6.export.json) and fund file: dues, ballots, both counts, the budget split, the payouts with
their FROST authorizations and the audit -> docs/club/live.json, which the page shows first (the demo stays).

``ccf``: a quarterly round after ZIP 1016 (Coinholder-Controlled Fund): four proposals, a public review
window, an absolute quorum, one veto by the fund and one overdue milestone report (:class:`CcfRound`).

Everything runs on a fresh MockChain (no real coins, no network) through the app's own code: the API
answers eligibility (POST /api/voting) and builds every vote (POST /api/proposals/<id>/vote), the tally is
core.governance.tally_all, and the audit is core.audit.audit compared with the app's answers. Docs:
docs/CLUB_VOTING.md
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from core import votekey
from core.chain_mock import BASE_HEIGHT, MockChain, demo_address, demo_seed, height_time
from core.governance import FINALITY_DEPTH, check_disclosure, check_milestones, proposal_digest
from core.memo import anchor_memo, donation_memo, spend_memo
from core.models import Campaign, Proposal, ZAT_PER_ZEC

SLUG = "student-club"
DUES_ZAT = 1_000_000  # 0.01 ZEC a month
ANCHOR_FEE_ZAT = 10_000  # what pinning a proposal's text costs the fund (a self-transfer, fee only)
VOTE_BLOCKS = 12  # voting stays open this many blocks after the proposal is published
NAMES = ["Aruzhan", "Daniyar", "Madina", "Nurlan", "Saule", "Timur", "Aliya", "Yerlan", "Dina", "Askar", "Zhanar",
         "Bekzat"]

T: dict[str, dict[str, str]] = {
    "banner": {
        "kk": "ДЕМО ДЕРЕКТЕР: MockChain, нақты монета жоқ, желі жоқ. Студенттік клуб дауыс береді.",
        "ru": "ДЕМО-ДАННЫЕ: MockChain, настоящих монет нет, сети нет. Студенческий клуб голосует.",
        "en": "DEMO DATA: MockChain, no real coins, no network. A student club votes.",
    },
    "s1": {"kk": "1. Мүшелер жарна төлейді", "ru": "1. Участники платят взносы", "en": "1. Members pay their dues"},
    "paid": {"kk": "  {name:<8} код {code}: {amount} ZEC жарна төледі, блок {h}",
             "ru": "  {name:<8} код {code}: взнос {amount} ZEC, блок {h}",
             "en": "  {name:<8} code {code}: paid {amount} ZEC dues, block {h}"},
    "unpaid": {"kk": "  {name:<8} код {code}: жарна әлі төленбеген",
               "ru": "  {name:<8} код {code}: взнос ещё не оплачен",
               "en": "  {name:<8} code {code}: has not paid dues yet"},
    "raised": {"kk": "  Клуб қорында: {v} ZEC", "ru": "  В кассе клуба: {v} ZEC", "en": "  In the club's fund: {v} ZEC"},
    "s2": {"kk": "2. Ұсыныс жасалады", "ru": "2. Создаётся предложение", "en": "2. A proposal is created"},
    "prop": {"kk": "  P{id}: {title}, {amount} ZEC, алушы: {to}",
             "ru": "  P{id}: {title}, {amount} ZEC, получатель: {to}",
             "en": "  P{id}: {title}, {amount} ZEC, to: {to}"},
    "coi": {"kk": "  Мүдделер қақтығысы: {text}", "ru": "  Конфликт интересов: {text}", "en": "  Conflict of interest: {text}"},
    "ms": {"kk": "  Кезең M{n}: {title}, {amount} ZEC", "ru": "  Этап M{n}: {title}, {amount} ZEC",
           "en": "  Milestone M{n}: {title}, {amount} ZEC"},
    "anchor": {"kk": "  Мәтін блокчейнде бекітілді (sha256 {d}…), дауыс беру {h} блокқа дейін",
               "ru": "  Текст закреплён в блокчейне (sha256 {d}…), голосование до блока {h}",
               "en": "  Text pinned on chain (sha256 {d}…), voting until block {h}"},
    "s3": {"kk": "3. Кім дауыс бере алады", "ru": "3. Кто может голосовать", "en": "3. Who can vote"},
    "elig": {"kk": "  {name:<8} дауыс бере алады, салмағы {w} ZEC (жарнасы)",
             "ru": "  {name:<8} может голосовать, вес {w} ZEC (его взносы)",
             "en": "  {name:<8} can vote, weight {w} ZEC (their dues)"},
    "inelig": {"kk": "  {name:<8} дауыс бере алмайды: бұл клубқа жарна жоқ (сервер жауабы: {why})",
               "ru": "  {name:<8} не может голосовать: нет взносов в этот клуб (ответ сервера: {why})",
               "en": "  {name:<8} cannot vote: no dues to this club (the server says: {why})"},
    "s4": {"kk": "4. Дауыстар жиналады", "ru": "4. Собираются голоса", "en": "4. Votes are collected"},
    "vote": {"kk": "  {name:<8} «{c}» деп дауыс берді, блок {h}: {memo}",
             "ru": "  {name:<8} голосует «{c}», блок {h}: {memo}",
             "en": "  {name:<8} votes {c}, block {h}: {memo}"},
    "changed": {"kk": "  {name} пікірін өзгертті: соңғы дауысы ғана саналады",
                "ru": "  {name} передумал(а): считается только последний голос",
                "en": "  {name} changed their mind: only the last vote counts"},
    "s5": {"kk": "5. Дауыс санау", "ru": "5. Подсчёт", "en": "5. Tally"},
    "open": {"kk": "  P{id} ашық, {n} блок қалды", "ru": "  P{id} открыто, осталось {n} блоков",
             "en": "  P{id} is open, {n} blocks left"},
    "tally": {"kk": "  P{id}: {st}. Иә {y} ZEC ({yv} адам), жоқ {n} ZEC ({nv} адам)",
              "ru": "  P{id}: {st}. За {y} ZEC ({yv} чел.), против {n} ZEC ({nv} чел.)",
              "en": "  P{id}: {st}. Yes {y} ZEC ({yv} voters), no {n} ZEC ({nv} voters)"},
    "s6": {"kk": "6. Нәтиже бекігеннен кейін ғана шығын", "ru": "6. Расход только после окончательного результата",
           "en": "6. Spend only after the result is final"},
    "wait": {"kk": "  Блок {tip}: төлем нәтиже бекігеннен кейін, {f} блоктан бастап қана саналады. Қазір төлесе, before_finality деп белгіленер еді, сондықтан күтеміз",
             "ru": "  Блок {tip}: платёж засчитывается только с блока {f}, когда результат окончательный. Сейчас его пометили бы before_finality, поэтому ждём",
             "en": "  Block {tip}: a payment counts only from block {f}, once the result is final. One now would be flagged before_finality, so we wait"},
    "spend": {"kk": "  Төленді {amount} ZEC, блок {h}: {memo}", "ru": "  Оплачено {amount} ZEC, блок {h}: {memo}",
              "en": "  Paid {amount} ZEC, block {h}: {memo}"},
    "msspent": {"kk": "  M{n}: {s} / {a} ZEC жұмсалды", "ru": "  M{n}: потрачено {s} из {a} ZEC",
                "en": "  M{n}: spent {s} of {a} ZEC"},
    "s7": {"kk": "7. Аудит: бәрі блокчейн жолдарынан қайта есептеледі", "ru": "7. Аудит: всё пересчитано из строк блокчейна",
           "en": "7. Audit: everything recounted from chain rows"},
    "verdict_ok": {"kk": "АУДИТ PASS {k}/{n}: қосындылар, дауыстар мен шығындар сәйкес",
                   "ru": "AUDIT PASS {k}/{n}: суммы, голоса и расходы сходятся",
                   "en": "AUDIT PASS {k}/{n}: totals, votes and spends agree"},
    "verdict_bad": {"kk": "АУДИТ FAIL {k}/{n}", "ru": "AUDIT FAIL {k}/{n}", "en": "AUDIT FAIL {k}/{n}"},
    "b2": {"kk": "2. Бір бюджетке үш ұсыныс", "ru": "2. Три предложения на один бюджет", "en": "2. Three proposals, one budget"},
    "budget": {"kk": "  Бюджет: {v} ZEC", "ru": "  Бюджет: {v} ZEC", "en": "  Budget: {v} ZEC"},
    "b6": {"kk": "6. Бюджетті бөлу: мақұлданғандар, «иә» салмағы бойынша жоғарыдан",
           "ru": "6. Распределение бюджета: одобренные, сверху по весу «за»",
           "en": "6. Splitting the budget: approved ones, from the top by yes weight"},
    "alloc": {"kk": "  P{id} {amount} ZEC, иә {y} ZEC: {r}", "ru": "  P{id} {amount} ZEC, за {y} ZEC: {r}",
              "en": "  P{id} {amount} ZEC, yes {y} ZEC: {r}"},
    "left": {"kk": "  Бюджеттен қалды: {v} ZEC", "ru": "  Остаток бюджета: {v} ZEC", "en": "  Budget left: {v} ZEC"},
    "r_funded": {"kk": "қаржыландырылады", "ru": "финансируется", "en": "funded"},
    "r_does_not_fit": {"kk": "қалған бюджетке сыймайды", "ru": "не помещается в остаток", "en": "does not fit what is left"},
    "r_not_approved": {"kk": "мақұлданбаған", "ru": "не одобрено", "en": "not approved"},
    "r_open": {"kk": "дауыс беру әлі ашық", "ru": "голосование ещё открыто", "en": "voting still open"},
    "yes": {"kk": "иә", "ru": "за", "en": "yes"},
    "no": {"kk": "жоқ", "ru": "против", "en": "no"},
    "st_approved": {"kk": "мақұлданды", "ru": "одобрено", "en": "approved"},
    "st_rejected": {"kk": "қабылданбады", "ru": "отклонено", "en": "rejected"},
    "st_no_votes": {"kk": "дауыс жоқ", "ru": "нет голосов", "en": "no votes"},
    "st_open": {"kk": "ашық", "ru": "открыто", "en": "open"},
    "st_no_quorum": {"kk": "кворум жоқ", "ru": "нет кворума", "en": "no quorum"},
    "st_not_anchored": {"kk": "мәтін бекітілмеген", "ru": "текст не закреплён", "en": "text not pinned"},
}

CLUB = Campaign(slug=SLUG, title_kk="Робототехника студенттік клубы", title_ru="Студенческий клуб робототехники",
                title_en="Student robotics club", address=demo_address(SLUG), goal_zat=10 * DUES_ZAT,
                created_at=height_time(BASE_HEIGHT))

# what the club votes on in the budget round: (title kk, ru, en, share of the dues raised in per cent)
BUDGET_ITEMS = [
    ("Робот жинағы", "Набор для робота", "Robot kit", 40),
    ("Хакатонға жол ақысы", "Поездка на хакатон", "Trip to a hackathon", 35),
    ("Клуб футболкалары", "Футболки клуба", "Club T-shirts", 20),
]


def zec(zat: int) -> str:
    whole, frac = divmod(zat, ZAT_PER_ZEC)
    return f"{whole}.{frac:08d}".rstrip("0").rstrip(".")


# --- participatory budgeting ----------------------------------------------------


def allocate(tallies: Iterable[dict[str, Any]], budget_zat: int) -> dict[str, Any]:
    """Split one budget across competing proposals (``Tally.to_dict()`` rows from core.governance).

    Only proposals the vote approved can be funded. They are ranked by yes weight, ties broken by
    yes minus no weight, then the smaller amount, then the lower id, so the order never depends on
    input order. Walking down the ranking, a proposal is funded when its whole amount fits what is
    left of the budget, otherwise it is skipped (``does_not_fit``) and the next one is tried.
    """
    if budget_zat < 0:
        raise ValueError("budget must not be negative")
    rows = [dict(id=int(t["proposal"]["id"]), amount_zat=int(t["proposal"]["amount_zat"]), yes_zat=int(t["yes_zat"]),
                 no_zat=int(t["no_zat"]), status=t["status"]) for t in tallies]
    rows.sort(key=lambda r: (r["status"] != "approved", -r["yes_zat"], -(r["yes_zat"] - r["no_zat"]),
                             r["amount_zat"], r["id"]))
    left = budget_zat
    for r in rows:
        if r["status"] == "open":
            r["result"] = "open"
        elif r["status"] != "approved":
            r["result"] = "not_approved"
        elif r["amount_zat"] <= left:
            r["result"] = "funded"
            left -= r["amount_zat"]
        else:
            r["result"] = "does_not_fit"
        r["left_zat"] = left
    return {"budget_zat": budget_zat, "rows": rows, "funded": [r["id"] for r in rows if r["result"] == "funded"],
            "left_zat": left}


# --- the club on a demo chain, driven through the app ------------------------------


@dataclass
class Member:
    name: str
    seed: str
    code: str
    dues: int  # months paid


class Club:
    """A fresh MockChain with one campaign (the club) and the real app on top of it."""

    def __init__(self, members: int, lang: str, out=print):
        from fastapi.testclient import TestClient

        from api.backend import Settings
        from api.main import create_app

        self.lang, self.out = lang, out
        self.chain = MockChain(tip=BASE_HEIGHT, fixtures=False)
        self.chain.campaigns = [CLUB]
        self.members = []
        for i in range(members):
            name = NAMES[i] if i < len(NAMES) else f"Member{i + 1}"
            seed = demo_seed(f"club-{i}")
            # the last member has not paid; the second one paid two months (more dues, more weight)
            dues = 0 if i == members - 1 else 2 if i == 1 else 1
            self.members.append(Member(name, seed, votekey.donor_code_for_seed(seed), dues))
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.app = create_app(Settings(chain="mock", db_path=str(Path(self._tmp.name) / "club.sqlite"), rate_limit=False),
                              run_sync_loop=False, chain=self.chain)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.backend = self.app.state.backend
        self.proposals: list[Proposal] = []

    def close(self) -> None:
        self.client.__exit__(None, None, None)
        self.backend.store.close()
        self._tmp.cleanup()

    # helpers
    def say(self, key: str, **kw: Any) -> None:
        self.out(T[key][self.lang].format(**kw))

    def mine(self, blocks: int = 1) -> int:
        tip = self.chain.mine(blocks)
        self.backend.sync()
        return tip

    @property
    def tip(self) -> int:
        return self.chain.tip_height()

    # steps
    def pay_dues(self) -> int:
        self.say("s1")
        for m in self.members:
            if not m.dues:
                self.say("unpaid", name=m.name, code=m.code)
                continue
            for _ in range(m.dues):
                self.chain.add_tx("in", DUES_ZAT, donation_memo(SLUG, m.code, "dues"))
            h = self.mine()
            self.say("paid", name=m.name, code=m.code, amount=zec(DUES_ZAT * m.dues), h=h)
        raised = self.client.get(f"/api/campaigns/{SLUG}").json()["raised_zat"]
        self.say("raised", v=zec(raised))
        return raised

    def publish(self, pid: int, titles: tuple[str, str, str], amount: int, recipient: str,
                disclosure: tuple[str, str, str] = ("", "", ""), milestones: list[dict[str, Any]] | None = None,
                votes_expected: int = 0) -> Proposal:
        """Validated with the same checks as a fund file, stored, then its digest is pinned on chain."""
        p = Proposal(id=pid, campaign_slug=SLUG, title_kk=titles[0], title_ru=titles[1], title_en=titles[2],
                     amount_zat=amount, recipient=recipient, deadline_height=self.tip + 1 + max(VOTE_BLOCKS, votes_expected + 4),
                     created_at=height_time(self.tip), milestones=check_milestones(milestones, amount),
                     **{f"disclosure_{lg}": check_disclosure(d) for lg, d in zip(("kk", "ru", "en"), disclosure)})
        self.backend.store.upsert_proposal(p)
        self.chain.add_tx("out", ANCHOR_FEE_ZAT, anchor_memo(SLUG, pid, proposal_digest(p)))
        self.proposals.append(p)
        self.say("prop", id=pid, title=p.title(self.lang), amount=zec(amount), to=recipient)
        if p.disclosure(self.lang):
            self.say("coi", text=p.disclosure(self.lang))
        for n, m in enumerate(p.milestones, 1):
            self.say("ms", n=n, title=m[f"title_{self.lang}"], amount=zec(m["amount_zat"]))
        return p

    def eligibility(self, pid: int) -> list[Member]:
        """POST /api/voting per member; a member without dues also tries to vote and is refused by the API."""
        self.say("s3")
        ok = []
        for m in self.members:
            info = self.client.post("/api/voting", json={"donor_code": m.code}).json()
            w = info["weights"].get(SLUG, 0)
            if w:
                ok.append(m)
                self.say("elig", name=m.name, w=zec(w))
            else:
                r = self.client.post(f"/api/proposals/{pid}/vote", json={
                    "choice": "yes", "vote_key": votekey.key_at(m.seed, info["next_level"]),
                    "level": info["next_level"], "lang": self.lang})
                self.say("inelig", name=m.name, why=r.json().get("detail"))
        return ok

    def vote(self, m: Member, pid: int, choice: str) -> dict[str, Any]:
        """Exactly what the page does: next level from /api/voting, the key at that level, the API builds the memo."""
        lvl = self.client.post("/api/voting", json={"donor_code": m.code}).json()["next_level"]
        r = self.client.post(f"/api/proposals/{pid}/vote", json={
            "choice": choice, "vote_key": votekey.key_at(m.seed, lvl), "level": lvl, "lang": self.lang})
        if r.status_code != 200:
            raise RuntimeError(f"vote refused: {r.json()}")
        v = r.json()
        self.chain.add_tx("in", v["amount_zat"], v["memo"])  # the member's wallet pays the ZIP-321 link
        # the app sees the vote in the mempool, so the next vote of this member (another proposal, same block) must
        # reveal the next key level: one key chain per donor code, shared by every proposal (core/governance.py rule 3)
        self.backend.sync()
        return v

    def tally(self, pid: int) -> dict[str, Any]:
        return self.client.get(f"/api/proposals/{pid}").json()

    def say_tally(self, t: dict[str, Any]) -> None:
        if t["status"] == "open":
            self.say("open", id=t["proposal"]["id"], n=t["blocks_left"])
            return
        self.say("tally", id=t["proposal"]["id"], st=T["st_" + t["status"]][self.lang], y=zec(t["yes_zat"]),
                 yv=t["yes_voters"], n=zec(t["no_zat"]), nv=t["no_voters"])

    def wait_final(self, deadline: int) -> None:
        final = deadline + FINALITY_DEPTH + 1  # a spend mined at deadline + FINALITY_DEPTH is still flagged
        if self.tip + 1 < final:
            self.say("wait", tip=self.tip, f=final)
            self.mine(final - 1 - self.tip)

    def spend(self, pid: int, amount: int, receipt: str, milestone: int | None = None) -> None:
        memo = spend_memo(SLUG, receipt, proposal_id=pid, milestone=milestone)
        self.chain.add_tx("out", amount, memo)
        h = self.mine()
        self.say("spend", amount=zec(amount), h=h, memo=memo)

    def audit(self) -> tuple[int, int]:
        """core.audit over the raw chain rows, plus the app's published numbers against the recount."""
        from core.audit import audit, compare_with_api

        self.say("s7")
        a = audit(self.chain.list_transactions(), [SLUG], self.proposals, self.tip)
        lines = a.checks + compare_with_api(a, {SLUG: self.client.get(f"/api/campaigns/{SLUG}").json()},
                                            self.client.get("/api/proposals").json())
        for name, ok, detail in lines:
            self.out(f"  {'PASS' if ok else 'FAIL'}  {name}: {detail}")
        k = sum(1 for _, ok, _ in lines if ok)
        self.say("verdict_ok" if k == len(lines) else "verdict_bad", k=k, n=len(lines))
        return k, len(lines)


def _choices(i: int, n_props: int) -> list[str]:
    """Who votes how in the demo (deterministic): most say yes, every third says no."""
    return ["no" if (i + k) % 3 == 2 else "yes" for k in range(n_props)]


def _budget_choice(i: int, k: int) -> str | None:
    """Budget round (deterministic): P1 is the favourite, P2 is approved but will not fit, P3 is approved
    by a smaller margin; ``None`` is a member who does not vote on that proposal."""
    if k == 0:
        return "no" if i % 3 == 2 else "yes"
    if k == 1:
        return "no" if i % 3 == 0 else "yes"
    return None if i % 5 == 4 else "no" if i % 5 in (2, 3) else "yes"


def run_demo(members: int = 6, lang: str = "en", out=print) -> dict[str, Any]:
    club = Club(members, lang, out)
    try:
        out(T["banner"][lang])
        out("")
        raised = club.pay_dues()
        out("")
        club.say("s2")
        amount = max(raised * 6 // 10 // 100_000 * 100_000, 200_000)  # 60 % of the dues, in whole 0.001 ZEC
        m1 = amount * 3 // 4
        p = club.publish(
            1, ("Робот жинағы мен датчиктер", "Набор робота и датчики", "Robot kit and sensors"), amount,
            "«TechnoDom» ЖШС, Алматы",
            ("Клуб қазынашысының ағасы осы дүкенде жұмыс істейді; ол дауыс бермейді.",
             "Брат казначея клуба работает в этом магазине; казначей не голосует.",
             "The club treasurer's brother works at this shop; the treasurer does not vote."),
            [{"title_kk": "Робот жинағы", "title_ru": "Набор робота", "title_en": "Robot kit", "amount_zat": m1},
             {"title_kk": "Датчиктер", "title_ru": "Датчики", "title_en": "Sensors", "amount_zat": amount - m1}],
            votes_expected=members + 1)
        club.mine()
        club.say("anchor", d=proposal_digest(p)[:12], h=p.deadline_height)
        out("")
        voters = club.eligibility(p.id)
        out("")
        club.say("s4")
        changed = None
        for i, m in enumerate(voters):
            choice = _choices(i, 1)[0]
            if i == 1:  # changes their mind: a "no" first, then the final "yes"
                v = club.vote(m, p.id, "no")
                club.say("vote", name=m.name, c=T["no"][lang], h=club.mine(), memo=v["memo"])
                changed, choice = m, "yes"
            v = club.vote(m, p.id, choice)
            club.say("vote", name=m.name, c=T[choice][lang], h=club.mine(), memo=v["memo"])
            if m is changed:
                club.say("changed", name=m.name)
        out("")
        club.say("s5")
        club.say_tally(club.tally(p.id))
        if club.tip < p.deadline_height:
            club.mine(p.deadline_height - club.tip)
        t = club.tally(p.id)
        club.say_tally(t)
        out("")
        club.say("s6")
        if t["status"] == "approved":
            club.wait_final(p.deadline_height)
            for n, ms in enumerate(p.milestones, 1):
                club.spend(p.id, ms["amount_zat"], f"invoice {100 + n}: {ms['title_en']}", milestone=n)
            for ms in club.tally(p.id)["milestones"]:
                club.say("msspent", n=ms["n"], s=zec(ms["spent_zat"]), a=zec(ms["amount_zat"]))
        out("")
        k, n = club.audit()
        return {"tally": club.tally(p.id), "passed": k, "checks": n, "ok": k == n, "tip": club.tip}
    finally:
        club.close()


def run_budget(members: int = 6, lang: str = "en", out=print) -> dict[str, Any]:
    club = Club(members, lang, out)
    try:
        out(T["banner"][lang])
        out("")
        raised = club.pay_dues()
        out("")
        club.say("b2")
        budget = raised * 7 // 10 // 100_000 * 100_000
        club.say("budget", v=zec(budget))
        props = [club.publish(k + 1, item[:3], max(raised * item[3] // 100 // 100_000 * 100_000, 100_000),
                              "club treasurer", votes_expected=members * len(BUDGET_ITEMS))
                 for k, item in enumerate(BUDGET_ITEMS)]
        club.mine()
        out("")
        voters = club.eligibility(props[0].id)
        out("")
        club.say("s4")
        for i, m in enumerate(voters):
            for k, p in enumerate(props):
                choice = _budget_choice(i, k)
                if choice is None:
                    continue
                # one vote per block: within a block rows are ordered by txid, so a later key level could be
                # read first and make an earlier one stale (docs/CLUB_VOTING.md)
                v = club.vote(m, p.id, choice)
                club.say("vote", name=m.name, c=f"{T[choice][lang]} P{p.id}", h=club.mine(), memo=v["memo"])
        last = max(p.deadline_height for p in props)
        if club.tip < last:
            club.mine(last - club.tip)
        out("")
        club.say("s5")
        tallies = [club.tally(p.id) for p in props]
        for t in tallies:
            club.say_tally(t)
        out("")
        club.say("b6")
        plan = allocate(tallies, budget)
        for r in plan["rows"]:
            club.say("alloc", id=r["id"], amount=zec(r["amount_zat"]), y=zec(r["yes_zat"]),
                     r=T["r_" + r["result"]][lang])
        club.say("left", v=zec(plan["left_zat"]))
        if plan["funded"]:
            club.wait_final(last)
        for pid in plan["funded"]:
            p = next(x for x in props if x.id == pid)
            club.spend(pid, p.amount_zat, f"receipt for P{pid}: {p.title_en}")
        out("")
        k, n = club.audit()
        return {"plan": plan, "tallies": [club.tally(p.id) for p in props], "passed": k, "checks": n, "ok": k == n,
                "budget_zat": budget, "raised_zat": raised,
                "members": [{"name": m.name, "code": m.code, "dues_zat": DUES_ZAT * m.dues} for m in club.members]}
    finally:
        club.close()


# --- a quarterly round after ZIP 1016 (Coinholder-Controlled Fund), DEMO DATA ----------------

CCF_SLUG = "community-fund"
CCF_QUORUM_ZAT = 8_000_000  # 0.08 ZEC: the demo's absolute quorum (ZIP 1016 on mainnet: 420,000 ZEC)
REVIEW_BLOCKS = 8  # public review before voting (ZIP 1016: 30 days)
CCF_VOTE_BLOCKS = 16
CCF_HOLDERS = [("Aruzhan", 5_000_000), ("Daniyar", 4_000_000), ("Madina", 3_000_000), ("Nurlan", 2_000_000),
               ("Saule", 2_000_000), ("Timur", 1_000_000)]
VETO_REASON = "The recipient did not pass the legal check required for a grant; the fund cannot pay it."
REPORT_TEXT = "P1 M1 report: kk and ru wallet strings translated, 1,240 lines, reviewed by two native speakers."
# (id, titles kk/ru/en, amount, milestones [(title en, share %, due blocks after finality or 0)])
CCF_PROPOSALS = [
    (1, ("Әмиянды қазақ және орыс тіліне аудару", "Перевод кошелька на казахский и русский", "Wallet translation to Kazakh and Russian"),
     6_000_000, [("Strings translated", 50, 6), ("Release with the translation", 50, 60)]),
    (2, ("Блок-эксплорер айнасы", "Зеркало блок-эксплорера", "Block explorer mirror"), 4_000_000, []),
    (3, ("Студенттер кездесуі", "Встреча студентов", "Student meetup"), 2_000_000, []),
    (4, ("Аппараттық әмиян нұсқаулығы", "Руководство по аппаратному кошельку", "Hardware wallet guide"),
     5_000_000, [("Draft guide", 40, 8), ("Final guide", 60, 60)]),
]
# who votes how: (holder index, proposal id, choice); the first one is cast during the review window
CCF_EARLY_VOTE = (1, 1, "no")
CCF_VOTES = [(0, 1, "yes"), (1, 1, "yes"), (2, 1, "no"), (3, 1, "yes"),
             (0, 2, "yes"), (2, 2, "yes"), (4, 2, "no"),
             (5, 3, "yes"), (4, 3, "abstain"),
             (0, 4, "yes"), (1, 4, "yes"), (3, 4, "no")]

TC: dict[str, dict[str, str]] = {
    "banner": {
        "kk": "ДЕМО ДЕРЕКТЕР: MockChain, нақты монета жоқ, желі жоқ. ZIP 1016 үлгісіндегі тоқсандық раунд (Coinholder-Controlled Fund).",
        "ru": "ДЕМО-ДАННЫЕ: MockChain, настоящих монет нет, сети нет. Квартальный раунд по образцу ZIP 1016 (Coinholder-Controlled Fund).",
        "en": "DEMO DATA: MockChain, no real coins, no network. A quarterly round after ZIP 1016 (Coinholder-Controlled Fund).",
    },
    "rule": {"kk": "Ереже zip1016: кворум {q} ZEC (абсолютті; mainnet-те 420 000 ZEC), жай көпшілік, дауыс беруге дейін {r} блок ашық талқылау",
             "ru": "Правило zip1016: кворум {q} ZEC (абсолютный; в mainnet 420 000 ZEC), простое большинство, {r} блоков открытого обсуждения до голосования",
             "en": "Rule zip1016: quorum {q} ZEC (absolute; 420,000 ZEC on mainnet), simple majority, {r} blocks of public review before voting"},
    "c1": {"kk": "1. Монета ұстаушылар қорды толтырады", "ru": "1. Держатели монет пополняют фонд", "en": "1. Coinholders fund the round"},
    "gift": {"kk": "  {name:<8} код {code}: {amount} ZEC", "ru": "  {name:<8} код {code}: {amount} ZEC",
             "en": "  {name:<8} code {code}: {amount} ZEC"},
    "c2": {"kk": "2. Ұсыныстар жарияланады, мәтіндері блокчейнде бекітіледі",
           "ru": "2. Предложения опубликованы, тексты закреплены в блокчейне",
           "en": "2. Proposals are published, their texts pinned on chain"},
    "prop": {"kk": "  P{id}: {title}, {amount} ZEC", "ru": "  P{id}: {title}, {amount} ZEC", "en": "  P{id}: {title}, {amount} ZEC"},
    "ms": {"kk": "    M{n}: {title}, {amount} ZEC, есеп {due} блокқа дейін", "ru": "    M{n}: {title}, {amount} ZEC, отчёт до блока {due}",
           "en": "    M{n}: {title}, {amount} ZEC, report due by block {due}"},
    "window": {"kk": "  Талқылау {r} блокқа дейін, дауыс беру {d} блокқа дейін",
               "ru": "  Обсуждение до блока {r}, голосование до блока {d}",
               "en": "  Public review until block {r}, voting until block {d}"},
    "c3": {"kk": "3. Талқылау кезінде берілген дауыс саналмайды", "ru": "3. Голос во время обсуждения не считается",
           "en": "3. A vote cast during the review does not count"},
    "early": {"kk": "  {name} P{id} бойынша ерте дауыс берді, блок {h}: voted_before_review_end",
              "ru": "  {name} проголосовал(а) по P{id} раньше срока, блок {h}: voted_before_review_end",
              "en": "  {name} voted on P{id} too early, block {h}: voted_before_review_end"},
    "c4": {"kk": "4. Дауыс беру", "ru": "4. Голосование", "en": "4. Voting"},
    "vote": {"kk": "  {name:<8} P{id} «{c}», блок {h}", "ru": "  {name:<8} P{id} «{c}», блок {h}",
             "en": "  {name:<8} P{id} {c}, block {h}"},
    "c5": {"kk": "5. Нәтиже: абсолютті кворум және жай көпшілік", "ru": "5. Итог: абсолютный кворум и простое большинство",
           "en": "5. Result: absolute quorum and simple majority"},
    "tally": {"kk": "  P{id}: {st}. Иә {y}, жоқ {n}, қалыс {a} ZEC; қатысты {t} / кворум {q} ZEC",
              "ru": "  P{id}: {st}. За {y}, против {n}, воздержались {a} ZEC; участие {t} из кворума {q} ZEC",
              "en": "  P{id}: {st}. Yes {y}, no {n}, abstain {a} ZEC; took part {t} of quorum {q} ZEC"},
    "c6": {"kk": "6. Вето: қор P{id} бойынша вето жібереді (ZIP 1016-да Key-Holder ұйымдары)",
           "ru": "6. Вето: фонд налагает вето на P{id} (в ZIP 1016 это делают Key-Holder организации)",
           "en": "6. Veto: the fund vetoes P{id} (in ZIP 1016, the Key-Holder Organizations)"},
    "veto": {"kk": "  Себебі: {why}\n  Блок {h}: {memo}", "ru": "  Причина: {why}\n  Блок {h}: {memo}",
             "en": "  Reason: {why}\n  Block {h}: {memo}"},
    "c7": {"kk": "7. Кезеңдер мен есептер", "ru": "7. Этапы и отчёты", "en": "7. Milestones and reports"},
    "paid": {"kk": "  Блок {h}: P{id} M{n} төленді, {amount} ZEC", "ru": "  Блок {h}: оплачен P{id} M{n}, {amount} ZEC",
             "en": "  Block {h}: paid P{id} M{n}, {amount} ZEC"},
    "report": {"kk": "  Блок {h}: P{id} M{n} есебі бекітілді (sha256 {d}…)",
               "ru": "  Блок {h}: отчёт P{id} M{n} закреплён (sha256 {d}…)",
               "en": "  Block {h}: report of P{id} M{n} pinned (sha256 {d}…)"},
    "overdue": {"kk": "  P{id} M{n} есебі {due} блокқа дейін келмеді: milestone_overdue, жаңа дауыс керек",
                "ru": "  Отчёт P{id} M{n} не пришёл до блока {due}: milestone_overdue, нужен новый голос",
                "en": "  The report of P{id} M{n} was due by block {due} and did not come: milestone_overdue, a new vote is due"},
    "c8": {"kk": "8. Белгілер", "ru": "8. Флаги", "en": "8. Flags"},
    "flags": {"kk": "  P{id} [{st}]: {f}", "ru": "  P{id} [{st}]: {f}", "en": "  P{id} [{st}]: {f}"},
    "noflags": {"kk": "белгі жоқ", "ru": "флагов нет", "en": "no flags"},
    "c9": {"kk": "9. Аудит: блокчейн жолдарынан, zip1016 ережесімен", "ru": "9. Аудит: из строк блокчейна, по правилу zip1016",
           "en": "9. Audit: from chain rows, with the zip1016 rule"},
    "next": {"kk": "Тоқсандық есеп: python -m tools quarterly --from {a} --to {b}",
             "ru": "Квартальный отчёт: python -m tools quarterly --from {a} --to {b}",
             "en": "Quarterly report: python -m tools quarterly --from {a} --to {b}"},
    "abstain": {"kk": "қалыс", "ru": "воздерж.", "en": "abstain"},
    "st_vetoed": {"kk": "вето", "ru": "вето", "en": "vetoed"},
    "frost_keys": {"kk": "  Қазынашылар: 3, қол қою шегі 2 (FROST DKG, RedPallas), топ кілті {vk}…",
                   "ru": "  Казначеи: 3, порог подписи 2 (FROST DKG, RedPallas), ключ группы {vk}…",
                   "en": "  Treasurers: 3, signing threshold 2 (FROST DKG, RedPallas), group key {vk}…"},
    "frost_ok": {"kk": "    {a}, {b} қазынашылар рұқсат берді (FROST 2/3, {aid}), тексерілді",
                 "ru": "    Разрешили казначеи {a} и {b} (FROST 2 из 3, {aid}), проверено",
                 "en": "    Authorized by treasurers {a} and {b} (FROST 2 of 3, {aid}), checked"},
    "frost_c": {"kk": "10. Әр төлемнің FROST рұқсаты (2/3 қазынашы)",
                "ru": "10. FROST-разрешение каждой выплаты (2 из 3 казначеев)",
                "en": "10. FROST authorization of each payout (2 of 3 treasurers)"},
    "frost_row": {"kk": "  P{id} M{n}, {amount} ZEC: {st}", "ru": "  P{id} M{n}, {amount} ZEC: {st}",
                  "en": "  P{id} M{n}, {amount} ZEC: {st}"},
    "frost_yes": {"kk": "{who} қазынашылар рұқсат берген, қолтаңба дұрыс", "ru": "разрешили казначеи {who}, подпись верна",
                  "en": "authorized by treasurers {who}, signature valid"},
    "frost_sum": {"kk": "FROST {k}/{n}: әр төлемге 3 қазынашының екеуі қол қойған. Транзакцияның өзіне қордың бір кілті қол қояды.",
                  "ru": "FROST {k}/{n}: каждую выплату подписали двое из трёх казначеев. Саму транзакцию подписывает один ключ фонда.",
                  "en": "FROST {k}/{n}: two of three treasurers signed each payout. The transaction itself is signed by the fund's one key."},
}


class CcfRound:
    """A quarterly round on a fresh MockChain, driven with the core functions only (no app): the zip1016
    rule lives in core.governance and is passed to the tally explicitly (the app and core.audit do not
    apply it yet, docs/GOVERNANCE_FIT.md)."""

    def __init__(self, lang: str = "en", out=None, treasurers: Any = None):
        from core.governance import Zip1016Rule

        self.lang, self.out = lang, out or (lambda *_: None)
        # core.frost_auth.Treasurers: with them every payout needs 2 of 3 FROST signatures (docs/FROST.md)
        self.treasurers = treasurers
        self.auths: list[dict[str, Any]] = []
        self.chain = MockChain(tip=BASE_HEIGHT, fixtures=False)
        self.campaign = Campaign(slug=CCF_SLUG, title_kk="Қауымдастық қоры", title_ru="Фонд сообщества",
                                 title_en="Community fund", address=demo_address(CCF_SLUG), goal_zat=20_000_000,
                                 created_at=height_time(BASE_HEIGHT))
        self.chain.campaigns = [self.campaign]
        self.holders = [Member(n, demo_seed(f"ccf-{i}"), votekey.donor_code_for_seed(demo_seed(f"ccf-{i}")), a)
                        for i, (n, a) in enumerate(CCF_HOLDERS)]
        self.proposals: list[Proposal] = []
        self.rule: Any = None
        self.Rule = Zip1016Rule
        self.start = BASE_HEIGHT + 1

    def say(self, key: str, **kw: Any) -> None:
        self.out(TC[key][self.lang].format(**kw) if key in TC else T[key][self.lang].format(**kw))

    @property
    def tip(self) -> int:
        return self.chain.tip_height()

    def mine_to(self, height: int) -> None:
        if self.tip < height:
            self.chain.mine(height - self.tip)

    def cast(self, i: int, pid: int, choice: str) -> int:
        from core.governance import next_level
        from core.memo import vote_memo

        m = self.holders[i]
        lvl = next_level(self.chain.list_transactions(), m.code)
        self.chain.add_tx("in", 10_000, vote_memo(CCF_SLUG, pid, m.code, choice, lvl, votekey.key_at(m.seed, lvl)))
        return self.chain.mine()  # one vote per block (docs/CLUB_VOTING.md, "One thing we found")

    def out_tx(self, amount: int, memo: str) -> int:
        self.chain.add_tx("out", amount, memo)
        return self.chain.mine()

    def tallies(self) -> dict[int, Any]:
        from core.governance import tally_all

        return tally_all(self.proposals, self.chain.list_transactions(), self.tip, rules={CCF_SLUG: self.rule})

    def run(self) -> dict[str, Any]:
        import hashlib

        from core.memo import report_memo, veto_memo

        lg = self.lang
        self.out(TC["banner"][lg])
        self.out("")
        self.say("c1")
        for m in self.holders:
            self.chain.add_tx("in", m.dues, donation_memo(CCF_SLUG, m.code, "round Q1"))
            self.say("gift", name=m.name, code=m.code, amount=zec(m.dues))
        self.chain.mine()
        self.out("")
        self.say("c2")
        published = self.tip + 1
        review_until = published + REVIEW_BLOCKS
        deadline = review_until + CCF_VOTE_BLOCKS
        final = deadline + FINALITY_DEPTH + 1
        self.rule = self.Rule(quorum_zat=CCF_QUORUM_ZAT, review_until=review_until)
        for pid, titles, amount, mss in CCF_PROPOSALS:
            raw = [{"title_kk": t, "title_ru": t, "title_en": t, "amount_zat": amount * share // 100,
                    "due_height": final + due} for t, share, due in mss]
            p = Proposal(id=pid, campaign_slug=CCF_SLUG, title_kk=titles[0], title_ru=titles[1], title_en=titles[2],
                         amount_zat=amount, recipient=f"grantee-{pid}", deadline_height=deadline,
                         created_at=height_time(self.tip), milestones=check_milestones(raw, amount))
            self.proposals.append(p)
            self.chain.add_tx("out", ANCHOR_FEE_ZAT, anchor_memo(CCF_SLUG, pid, proposal_digest(p)))
            self.say("prop", id=pid, title=p.title(lg), amount=zec(amount))
            for n, m in enumerate(p.milestones, 1):
                self.say("ms", n=n, title=m["title_en"], amount=zec(m["amount_zat"]), due=m["due_height"])
        self.chain.mine()
        self.say("rule", q=zec(CCF_QUORUM_ZAT), r=REVIEW_BLOCKS)
        self.say("window", r=review_until, d=deadline)
        self.out("")
        self.say("c3")
        i, pid, choice = CCF_EARLY_VOTE
        self.say("early", name=self.holders[i].name, id=pid, h=self.cast(i, pid, choice))
        self.mine_to(review_until)
        self.out("")
        self.say("c4")
        for i, pid, choice in CCF_VOTES:
            c = TC["abstain"][lg] if choice == "abstain" else T[choice][lg]
            self.say("vote", name=self.holders[i].name, id=pid, c=c, h=self.cast(i, pid, choice))
        self.mine_to(deadline)
        self.out("")
        self.say("c5")
        for pid, t in sorted(self.tallies().items()):
            self.say("tally", id=pid, st=self.status(t.status), y=zec(t.yes_zat), n=zec(t.no_zat), a=zec(t.abstain_zat),
                     t=zec(t.yes_zat + t.no_zat + t.abstain_zat), q=zec(t.quorum_zat))
        self.out("")
        self.say("c6", id=2)
        reason = hashlib.sha256(VETO_REASON.encode()).hexdigest()
        memo = veto_memo(CCF_SLUG, 2, reason)
        self.say("veto", why=VETO_REASON, h=self.out_tx(ANCHOR_FEE_ZAT, memo), memo=memo)
        self.out("")
        self.say("c7")
        self.mine_to(final - 1)
        if self.treasurers is not None:
            self.say("frost_keys", vk=self.treasurers.group["group_vk"][:16])
        p1, p4 = self.proposals[0], self.proposals[3]
        self.pay(p1, 1)
        h = self.out_tx(ANCHOR_FEE_ZAT, report_memo(CCF_SLUG, 1, 1, hashlib.sha256(REPORT_TEXT.encode()).hexdigest()))
        self.say("report", h=h, id=1, n=1, d=hashlib.sha256(REPORT_TEXT.encode()).hexdigest()[:12])
        self.pay(p1, 2)
        self.pay(p4, 1)
        due = p4.milestones[0]["due_height"]
        self.mine_to(due + 1)
        self.say("overdue", id=4, n=1, due=due)
        self.out("")
        res = self.tallies()
        self.say("c8")
        for pid, t in sorted(res.items()):
            self.say("flags", id=pid, st=self.status(t.status), f=", ".join(t.flags) or TC["noflags"][lg])
        self.out("")
        self.say("c9")
        from .quarterly import rule_audit

        _, checks = rule_audit(self.chain.list_transactions(), [CCF_SLUG], self.proposals, self.tip,
                               {CCF_SLUG: self.rule})
        for name, ok, detail in checks:
            self.out(f"  {'PASS' if ok else 'FAIL'}  {name}: {detail}")
        k = sum(1 for _, ok, _ in checks if ok)
        self.say("verdict_ok" if k == len(checks) else "verdict_bad", k=k, n=len(checks))
        frost = self.frost_audit(res) if self.treasurers is not None else None
        self.say("next", a=self.start, b=self.tip)
        out = {"tallies": {pid: t.to_dict() for pid, t in res.items()}, "passed": k, "checks": len(checks),
               "ok": k == len(checks) and (frost is None or all(r["ok"] for r in frost)), "tip": self.tip,
               "start": self.start}
        if frost is not None:
            out["frost"] = frost
        return out

    def frost_audit(self, res: dict[int, Any]) -> list[dict[str, Any]]:
        """Every payout on the chain against the published authorizations (core.frost_auth.audit_payouts)."""
        from core.frost_auth import audit_payouts

        self.out("")
        self.say("frost_c")
        rows = audit_payouts(res, self.auths, self.treasurers.public_group(), network="mock")
        for r in rows:
            st = (TC["frost_yes"][self.lang].format(who=", ".join(map(str, r["signers"]))) if r["ok"]
                  else "; ".join(r["reasons"]))
            self.say("frost_row", id=r["proposal_id"], n=r["milestone"] or "-", amount=zec(r["amount_zat"]), st=st)
        self.say("frost_sum", k=sum(r["ok"] for r in rows), n=len(rows))
        return rows

    def pay(self, p: Proposal, n: int) -> None:
        amount = p.milestones[n - 1]["amount_zat"]
        receipt = f"grant P{p.id} M{n}"
        ok_line = None
        if self.treasurers is not None:
            # the payout goes out only with two of the three treasurers' FROST signature over exactly this spend
            from core.frost_auth import auth_id, auth_word, require_payout_authorization, spend_for

            t = self.tallies()[p.id]
            pair = FROST_PAIRS[len(self.auths) % len(FROST_PAIRS)]
            auth = self.treasurers.sign(spend_for("mock", p, t, amount, p.recipient, n), pair)
            chk = require_payout_authorization(auth, self.treasurers.public_group(), network="mock", proposal=p,
                                               tally=t, amount_zat=amount, recipient=p.recipient, milestone=n,
                                               used=[auth_id(a) for a in self.auths])
            self.auths.append(auth)
            receipt += " " + auth_word(auth)
            ok_line = dict(a=chk.signers[0], b=chk.signers[1], aid=auth_word(auth))
        h = self.out_tx(amount, spend_memo(CCF_SLUG, receipt, proposal_id=p.id, milestone=n))
        self.say("paid", h=h, id=p.id, n=n, amount=zec(amount))
        if ok_line:
            self.say("frost_ok", **ok_line)

    def status(self, st: str) -> str:
        return (TC.get("st_" + st) or T["st_" + st])[self.lang]


FROST_PAIRS = ((1, 2), (2, 3), (1, 3))  # any two of the three treasurers can authorize


def run_ccf(lang: str = "en", out=print, treasurers: Any = None) -> dict[str, Any]:
    return CcfRound(lang, out, treasurers).run()


# --- the page #/club: the budget round as data, one member one vote next to the weighted count ---------

PAGE = Path(__file__).resolve().parent.parent / "docs" / "club" / "page.json"


def page_json(members: int = 6) -> dict[str, Any]:
    """What the page #/club shows (served at /api/club, frozen into the static snapshot): the budget round of
    ``run_budget`` on DEMO DATA, each ballot, the weighted tally and the same ballots counted one member one vote,
    and the budget split by :func:`allocate` under both counts. Values only; the sentences are in web/i18n.js."""
    r = run_budget(members, "en", out=lambda *_: None)
    names = {m["code"]: m["name"] for m in r["members"]}
    props, ballots, by_heads = [], [], []
    for t in r["tallies"]:
        p = t["proposal"]
        counted = [v for v in t["votes"] if v["status"] == "counted"]
        yes_h = sum(1 for v in counted if v["choice"] == "yes")
        no_h = sum(1 for v in counted if v["choice"] == "no")
        heads_status = "approved" if yes_h > no_h else "rejected"
        props.append({"id": p["id"], "title_kk": p["title_kk"], "title_ru": p["title_ru"], "title_en": p["title_en"],
                      "amount_zat": p["amount_zat"], "status": t["status"], "yes_zat": t["yes_zat"], "no_zat": t["no_zat"],
                      "yes_heads": yes_h, "no_heads": no_h, "heads_status": heads_status})
        by_heads.append({"proposal": {"id": p["id"], "amount_zat": p["amount_zat"]}, "yes_zat": yes_h, "no_zat": no_h,
                         "status": heads_status})
        ballots += [{"proposal": p["id"], "name": names.get(v["donor_code"], "?"), "code": v["donor_code"],
                     "choice": v["choice"], "weight_zat": v["weight_zat"], "status": v["status"]} for v in t["votes"]]
    heads = allocate(by_heads, r["budget_zat"])
    for row in heads["rows"]:
        row["yes_heads"], row["no_heads"] = row.pop("yes_zat"), row.pop("no_zat")
    return {
        "demo": True, "source": "python -m tools club page", "chain": "MockChain", "slug": SLUG,
        "club": {"title_kk": CLUB.title_kk, "title_ru": CLUB.title_ru, "title_en": CLUB.title_en},
        "dues_zat": DUES_ZAT, "raised_zat": r["raised_zat"], "budget_zat": r["budget_zat"],
        "members": r["members"], "proposals": props, "ballots": ballots,
        "allocation": r["plan"], "allocation_heads": heads,
        "audit": {"passed": r["passed"], "checks": r["checks"]},
    }


def write_page(check: bool = False, doc: dict[str, Any] | None = None, path: Path = PAGE, how: str = "page") -> int:
    import json

    text = json.dumps(page_json() if doc is None else doc, ensure_ascii=False, indent=1) + "\n"
    if check:
        same = path.is_file() and path.read_text(encoding="utf-8") == text
        print(f"{path}: {'up to date' if same else f'out of date (run python -m tools club {how})'}")
        return 0 if same else 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"{path}: written")
    return 0


# --- the club on Zcash testnet (live run 6): the same page, every number recomputed from the chain rows ---------

ROOT = Path(__file__).resolve().parent.parent
LIVE_PAGE = ROOT / "docs" / "club" / "live.json"
LIVE_FUND = ROOT / "docs" / "runs" / "live-run-6.fund.json"
LIVE_EXPORT = ROOT / "docs" / "runs" / "live-run-6.export.json"
LIVE_EXPLORER = "https://testnet.cipherscan.app/tx/{txid}"


def live_json(fund_file: Path = LIVE_FUND, export_file: Path = LIVE_EXPORT) -> dict[str, Any]:
    """What the page #/club shows for the live club round: the fund file names the club (key ``club``: campaign,
    budget share, member labels), the export holds the chain rows a viewing key shows (``python -m core.audit
    export``). Dues, ballots, tallies, the budget split under both counts, the payouts with their FROST
    authorizations and the audit are all recomputed here from those rows; nothing is typed in by hand."""
    import json

    from core.audit import _order, at_height, audit, classify_all, load_export
    from core.governance import load_proposal, tally_all
    from core.memo import parse_memo

    fund = json.loads(Path(fund_file).read_text(encoding="utf-8"))
    club = fund.get("club") or {}
    slug = club.get("slug")
    camp = next((c for c in fund.get("campaigns", []) if c.get("slug") == slug), None)
    if camp is None:
        raise ValueError(f"{fund_file}: the key 'club' must name a campaign of the file")
    bps = int(club.get("budget_bps", 7500))
    labels: dict[str, str] = dict(club.get("members") or {})
    chain = load_export(export_file)
    as_of, txs = chain.tip_height(), chain.list_transactions()
    slugs = list(chain.doc["slugs"])
    all_props = [load_proposal(p) for p in chain.doc["proposals"]]
    props = [p for p in all_props if p.campaign_slug == slug]
    rows = sorted(classify_all(at_height(txs, as_of), set(slugs)), key=_order)

    dues: dict[str, dict[str, Any]] = {}
    for t in rows:
        pm = parse_memo(t.memo_raw)
        if t.direction == "in" and t.block_height and pm.kind == "donation" and pm.campaign_slug == slug:
            d = dues.setdefault(pm.donor_code, {"dues_zat": 0, "txids": []})
            d["dues_zat"] += t.amount_zat
            d["txids"].append(t.txid)
    raised = sum(d["dues_zat"] for d in dues.values())
    budget = raised * bps // 10_000
    members = [{"name": labels.get(code, code), "code": code, "dues_zat": d["dues_zat"], "txids": d["txids"]}
               for code, d in sorted(dues.items(), key=lambda kv: (labels.get(kv[0], kv[0]), kv[0]))]
    tallies = tally_all(props, rows, as_of)
    names = {m["code"]: m["name"] for m in members}
    out_props, ballots, by_heads, payouts = [], [], [], []
    for p in props:
        t = tallies[p.id].to_dict()
        counted = [v for v in t["votes"] if v["status"] == "counted"]
        yes_h = sum(1 for v in counted if v["choice"] == "yes")
        no_h = sum(1 for v in counted if v["choice"] == "no")
        heads_status = t["status"] if t["status"] == "open" else "approved" if yes_h > no_h else "rejected"
        out_props.append({"id": p.id, "title_kk": p.title_kk, "title_ru": p.title_ru, "title_en": p.title_en,
                          "amount_zat": p.amount_zat, "recipient": p.recipient, "status": t["status"],
                          "yes_zat": t["yes_zat"], "no_zat": t["no_zat"], "yes_heads": yes_h, "no_heads": no_h,
                          "heads_status": heads_status, "deadline_height": p.deadline_height,
                          "anchor_txid": (t.get("anchor") or {}).get("txid")})
        by_heads.append({"proposal": {"id": p.id, "amount_zat": p.amount_zat}, "yes_zat": yes_h, "no_zat": no_h,
                         "status": heads_status})
        ballots += [{"proposal": p.id, "name": names.get(v["donor_code"], v["donor_code"]), "code": v["donor_code"],
                     "choice": v["choice"], "weight_zat": v["weight_zat"], "status": v["status"], "txid": v["txid"],
                     "block_height": v["block_height"]} for v in sorted(t["votes"], key=lambda v: (
                         v["block_height"] or 0, v["txid"]))]
        payouts += [{"proposal": p.id, "txid": s["txid"], "block_height": s.get("block_height"),
                     "amount_zat": s["amount_zat"], "receipt": s.get("note", "")} for s in t["spends"]]
    weighted = allocate([tallies[p.id].to_dict() for p in props], budget)
    heads = allocate(by_heads, budget)
    for row in heads["rows"]:
        row["yes_heads"], row["no_heads"] = row.pop("yes_zat"), row.pop("no_zat")
    a = audit(txs, slugs, all_props, as_of, require_anchor=True)
    passed, checks = sum(1 for _, ok, _ in a.checks if ok), len(a.checks)
    frost = fund.get("frost")
    if frost and slug in (frost.get("campaigns") or []):
        from core.frost_auth import FEE_MAX_ZAT, audit_lines, audit_payouts

        lines = audit_lines(txs, slugs, all_props, as_of, frost, network=chain.doc["network"])
        passed, checks = passed + sum(1 for _, ok, _ in lines if ok), checks + len(lines)
        by_tx = {r["txid"]: r for r in audit_payouts({p.id: tallies[p.id] for p in props},
                                                      frost.get("authorizations") or [], frost["group"],
                                                      network=chain.doc["network"], fee_max_zat=FEE_MAX_ZAT)}
        for po in payouts:
            r = by_tx.get(po["txid"]) or {}
            if r.get("ok") and r.get("fee_zat"):  # the chain row is the payment plus the fee
                po["amount_zat"], po["fee_zat"] = r["amount_zat"], r["fee_zat"]
            po["frost"] = {"auth_id": r.get("auth_id"), "ok": bool(r.get("ok")), "signers": r.get("signers", []),
                           "threshold": r.get("threshold"), "n": r.get("n")}
    return {
        "demo": False, "source": "python -m tools club live", "fund_file": Path(fund_file).name,
        "export_file": Path(export_file).name, "chain": f"Zcash {chain.doc['network']}",
        "network": chain.doc["network"], "run": "live run 6", "doc": "docs/LIVE_RUN_6.md", "slug": slug,
        "as_of": as_of, "rows_sha256": chain.doc["rows_sha256"], "explorer": LIVE_EXPLORER,
        "club": {"title_kk": camp["title_kk"], "title_ru": camp["title_ru"], "title_en": camp["title_en"]},
        "equal_dues": len({m["dues_zat"] for m in members}) == 1, "budget_bps": bps,
        "raised_zat": raised, "budget_zat": budget, "members": members, "proposals": out_props, "ballots": ballots,
        "allocation": weighted, "allocation_heads": heads, "payouts": payouts,
        "frost_group_vk": (frost or {}).get("group", {}).get("group_vk"),
        "audit": {"passed": passed, "checks": checks},
    }


TL: dict[str, dict[str, str]] = {
    "banner": {
        "kk": "ТІРІ ДЕРЕКТЕР: Zcash testnet (TAZ, нақты ақша емес), 6-тірі сынақ, блок {h}. Бәрі блокчейн жолдарынан қайта есептелді.",
        "ru": "ЖИВЫЕ ДАННЫЕ: Zcash testnet (TAZ, не настоящие деньги), живой прогон 6, блок {h}. Всё пересчитано из строк блокчейна.",
        "en": "LIVE DATA: Zcash testnet (TAZ, not real money), live run 6, block {h}. Everything recomputed from chain rows.",
    },
    "heads": {"kk": "  P{id}: бір мүше, бір дауыс: иә {y}, жоқ {n} адам: {st}",
              "ru": "  P{id}: один участник, один голос: за {y}, против {n} чел.: {st}",
              "en": "  P{id}: one member one vote: yes {y}, no {n} members: {st}"},
    "alloc": {"kk": "  P{id} {amount} ZEC, иә {y} адам: {r}", "ru": "  P{id} {amount} ZEC, за {y} чел.: {r}",
              "en": "  P{id} {amount} ZEC, yes {y} members: {r}"},
    "payout": {"kk": "  Төлем P{id} {amount} ZEC, tx {tx}…: {f}", "ru": "  Выплата P{id} {amount} ZEC, tx {tx}…: {f}",
               "en": "  Payout P{id} {amount} ZEC, tx {tx}…: {f}"},
    "frost_ok": {"kk": "FROST {k}/{n} қазынашы қол қойды ({who})", "ru": "FROST: подписали {k} из {n} казначеев ({who})",
                 "en": "FROST: signed by {k} of {n} treasurers ({who})"},
    "frost_no": {"kk": "FROST рұқсаты жоқ", "ru": "нет разрешения FROST", "en": "no FROST authorization"},
}


def say_live(d: dict[str, Any], lang: str = "en", out=print) -> None:
    """The live round in plain words (the same numbers as docs/club/live.json)."""
    out(TL["banner"][lang].format(h=d["as_of"]))
    out("")
    out(T["s1"][lang])
    for m in d["members"]:
        out(T["paid"][lang].format(name=m["name"], code=m["code"], amount=zec(m["dues_zat"]), h="-")
            .replace(", блок -", "").replace(", block -", ""))
    out(T["raised"][lang].format(v=zec(d["raised_zat"])))
    out(T["budget"][lang].format(v=zec(d["budget_zat"])))
    out("")
    out(T["s5"][lang])
    for p in d["proposals"]:
        out(T["tally"][lang].format(id=p["id"], st=T["st_" + p["status"]][lang], y=zec(p["yes_zat"]), yv=p["yes_heads"],
                                    n=zec(p["no_zat"]), nv=p["no_heads"]))
        out(TL["heads"][lang].format(id=p["id"], y=p["yes_heads"], n=p["no_heads"],
                                     st=T["st_" + p["heads_status"]][lang]))
    out("")
    out(T["b6"][lang])
    for r in d["allocation_heads"]["rows"]:
        out(TL["alloc"][lang].format(id=r["id"], amount=zec(r["amount_zat"]), y=r["yes_heads"],
                                     r=T["r_" + r["result"]][lang]))
    out(T["left"][lang].format(v=zec(d["allocation_heads"]["left_zat"])))
    for po in d["payouts"]:
        f = po.get("frost") or {}
        st = (TL["frost_ok"][lang].format(k=len(f["signers"]), n=f["n"], who=", ".join(map(str, f["signers"])))
              if f.get("ok") else TL["frost_no"][lang])
        out(TL["payout"][lang].format(id=po["proposal"], amount=zec(po["amount_zat"]), tx=po["txid"][:16], f=st))
    out("")
    k, n = d["audit"]["passed"], d["audit"]["checks"]
    out(T["verdict_ok" if k == n else "verdict_bad"][lang].format(k=k, n=n))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools club", description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=("demo", "budget", "ccf", "page", "live"),
                    help="demo: one proposal end to end; budget: three compete; ccf: a ZIP 1016 quarterly round; "
                         "page: write docs/club/page.json for the page #/club (--check: compare only); "
                         "live: the club round of live run 6 recomputed from its testnet export -> docs/club/live.json")
    ap.add_argument("--check", action="store_true", help="page, live: only say whether the file is up to date")
    ap.add_argument("--fund-file", type=Path, default=LIVE_FUND, help="live: the fund file naming the club")
    ap.add_argument("--from-export", type=Path, default=LIVE_EXPORT, help="live: python -m core.audit export file")
    ap.add_argument("--members", type=int, default=6, help="club size, 3 to 40 (default 6; the last one has not paid)")
    ap.add_argument("--lang", choices=("kk", "ru", "en"), default="en")
    ap.add_argument("--frost", action="store_true",
                    help="ccf: every payout needs 2 of 3 treasurers' FROST signature (tools/frost, docs/FROST.md)")
    a = ap.parse_args(argv)
    if not 3 <= a.members <= 40:
        ap.error("--members must be between 3 and 40")
    from .report import safe_stdout

    safe_stdout()
    if a.what == "page":
        return write_page(a.check)
    if a.what == "live":
        doc = live_json(a.fund_file, a.from_export)
        say_live(doc, a.lang)
        return write_page(a.check, doc, LIVE_PAGE, "live")
    if a.what == "ccf":
        if a.frost:
            from core.frost_auth import Treasurers, build_signer

            b = build_signer()
            if b is None:
                print("--frost needs the signer in tools/frost: install Rust (cargo), then python -m tools frost build")
                return 2
            with Treasurers(b) as tr:
                r = run_ccf(a.lang, treasurers=tr)
        else:
            r = run_ccf(a.lang)
        sys.stdout.flush()
        return 0 if r["ok"] else 1
    r = (run_demo if a.what == "demo" else run_budget)(a.members, a.lang)
    sys.stdout.flush()
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
