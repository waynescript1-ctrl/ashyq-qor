"""Student club voting on DEMO DATA: python -m tools club demo|budget [--members N] [--lang kk|ru|en]

``demo``: a club of N members pays dues, the treasurer publishes a proposal (with a conflict-of-interest
disclosure and two milestones) and pins its text on chain, each member's eligibility is checked, votes are
collected, the tally is read, the spend waits for the result to be final, and the audit recounts everything.

``budget``: participatory budgeting. Three proposals compete for one budget; the approved ones are funded
from the top by weighted "yes" votes until the budget runs out (rule: :func:`allocate`).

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
        return {"plan": plan, "tallies": [club.tally(p.id) for p in props], "passed": k, "checks": n, "ok": k == n}
    finally:
        club.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools club", description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=("demo", "budget"), help="demo: one proposal end to end; budget: three compete")
    ap.add_argument("--members", type=int, default=6, help="club size, 3 to 40 (default 6; the last one has not paid)")
    ap.add_argument("--lang", choices=("kk", "ru", "en"), default="en")
    a = ap.parse_args(argv)
    if not 3 <= a.members <= 40:
        ap.error("--members must be between 3 and 40")
    from .report import safe_stdout

    safe_stdout()
    r = (run_demo if a.what == "demo" else run_budget)(a.members, a.lang)
    sys.stdout.flush()
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
