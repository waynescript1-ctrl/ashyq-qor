"""MockChain: a deterministic, in-memory ChainAdapter with demo fixtures.

Used for tests, offline demos and UI development. The demo campaign
addresses are checksum-valid testnet Unified Address *strings* derived from
a fixed seed; they are not backed by real keys, so never send funds to them.
The real fund addresses come from infra configuration.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from . import bech32, votekey
from .memo import anchor_memo, donation_memo, spend_memo, vote_memo
from .models import Campaign, LedgerTx, Proposal, ZAT_PER_ZEC

GENESIS_TIME = datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)
BLOCK_SECONDS = 75
BASE_HEIGHT = 3_150_000
DEMO_TIP = BASE_HEIGHT + 120
DEMO_VIEWING_KEY = "DEMO-ONLY: MockChain has no real viewing key"
DEMO_BIRTHDAY = BASE_HEIGHT


def _h(*parts: object) -> bytes:
    return hashlib.sha256("|".join(map(str, parts)).encode()).digest()


def demo_address(slug: str) -> str:
    """Deterministic checksum-valid testnet UA string (not spendable)."""
    payload = (_h("ashyq-demo-ua", slug) * 3)[:80]
    return bech32.encode("utest", payload, bech32.Encoding.BECH32M)


def demo_txid(n: int | str) -> str:
    return _h("ashyq-demo-tx", n).hex()


def height_time(height: int) -> str:
    t = GENESIS_TIME + timedelta(seconds=(height - BASE_HEIGHT) * BLOCK_SECONDS)
    return t.replace(microsecond=0).isoformat()


def _zec(x: str) -> int:
    whole, _, frac = x.partition(".")
    return int(whole) * ZAT_PER_ZEC + int(frac.ljust(8, "0") or "0")


DEMO_CAMPAIGNS: list[Campaign] = [
    Campaign(
        slug="baspana-almaty",
        title_kk="Алматыдағы жануарлар баспанасына азық",
        title_ru="Корм для приюта животных в Алматы",
        title_en="Food for an animal shelter in Almaty",
        address=demo_address("baspana-almaty"),
        goal_zat=_zec("5"),
        created_at=height_time(BASE_HEIGHT),
    ),
    Campaign(
        slug="auyl-mektep",
        title_kk="Ауыл мектебіне кітаптар",
        title_ru="Книги для сельской школы",
        title_en="Books for a village school",
        address=demo_address("auyl-mektep"),
        goal_zat=_zec("3"),
        created_at=height_time(BASE_HEIGHT + 2),
    ),
    Campaign(
        slug="balalar-aurukhana",
        title_kk="Балалар ауруханасына инфузомат",
        title_ru="Инфузомат для детской больницы",
        title_en="Infusion pump for a children's hospital",
        address=demo_address("balalar-aurukhana"),
        goal_zat=_zec("12"),
        created_at=height_time(BASE_HEIGHT + 5),
    ),
]


# DEMO DATA: arguments for and against each demo proposal and what follows either way (core.governance.check_arguments)
_ARGS = {
    "1": {
        "for": {
            "kk": "Иттерді шамамен бір ай асырайды; жеткізушіден көтерме алу апта сайын сатып алғаннан бір келісі арзанырақ.",
            "ru": "Кормит собак приюта примерно месяц; оптом у поставщика килограмм дешевле, чем при покупке каждую неделю.",
            "en": "Feeds the shelter's dogs for about a month; a bulk order from the supplier costs less per kilo than buying every week."
        },
        "against": {
            "kk": "Жиналған ақшаның көбі бір жеткізушіге кетеді; апта сайын сатып алса, ветеринарлық шұғыл жағдайға ақша қалады.",
            "ru": "Большая часть собранного уходит одному поставщику; при покупке по неделям остаются деньги на срочную ветпомощь.",
            "en": "Most of what was raised goes to one supplier; buying weekly keeps money free for veterinary emergencies."
        },
        "if_approved": {
            "kk": "Нәтиже бекігеннен кейін жеткізушіге 0,9 ZEC төленеді; қалғаны P2 мен P3-ке қалады.",
            "ru": "После окончательного результата поставщику уходит 0,9 ZEC; остальное остаётся для P2 и P3.",
            "en": "Once the result is final, 0.9 ZEC goes to the supplier; the rest stays for P2 and P3."
        },
        "if_rejected": {
            "kk": "Ақша қорда қалады; баспана азықты бұрынғыдай аз-аздан сатып ала береді.",
            "ru": "Деньги остаются в фонде; приют продолжает покупать корм понемногу, как раньше.",
            "en": "The money stays in the fund; the shelter keeps buying food in small amounts, as before."
        }
    },
    "2": {
        "for": {
            "kk": "Иттерді асырап алуға беру үшін екпе қажет; ол еріктілер мен келушілерді де қорғайды.",
            "ru": "Без прививки собак нельзя отдать в семьи; она защищает и волонтёров, и посетителей.",
            "en": "The dogs cannot be adopted without the shots; they also protect volunteers and visitors."
        },
        "against": {
            "kk": "Қалалық бағдарлама кейде баспана иттерін тегін егеді; соны күтсе, 1,1 ZEC үнемделер еді.",
            "ru": "Городская программа иногда прививает приютских собак бесплатно; если дождаться её, 1,1 ZEC останутся.",
            "en": "A city programme sometimes vaccinates shelter dogs for free; waiting for it would save 1.1 ZEC."
        },
        "if_approved": {
            "kk": "Аталған клиникада 12 ит егіледі; шот нөмірі шығын мемосында жарияланады.",
            "ru": "12 собак прививают в названной клинике; номер счёта публикуется в мемо расхода.",
            "en": "Twelve dogs get their shots at the named clinic; the invoice number is published in the spend memo."
        },
        "if_rejected": {
            "kk": "Бұл иттерді асырап алуға беру екпеге басқа қаржы табылғанша күтеді.",
            "ru": "Пристройство этих собак ждёт, пока прививки оплатит кто-то другой.",
            "en": "Adoption of these dogs waits until someone else pays for the shots."
        }
    },
    "3": {
        "for": {
            "kk": "Ескі шарбақтан иттер жолға шығып кетеді; жаңасы — көп жылға бір рет шығын.",
            "ru": "Через старый забор собаки выбегают на дорогу; новый — разовый расход на много лет.",
            "en": "Dogs get out onto the road through the old fence; a new one is a one-time cost for many years."
        },
        "against": {
            "kk": "Ең үлкен сұраныс, қалған екеуінен де көп; сынған бөліктерін жөндеу жеткілікті болуы мүмкін.",
            "ru": "Самый большой запрос, больше двух других вместе; может хватить ремонта сломанных секций.",
            "en": "The largest request, more than the other two together; repairing the broken sections may be enough."
        },
        "if_approved": {
            "kk": "Құрылысшыға 2,5 ZEC, науқанның ең үлкен төлемі; басқа ұсыныстарға ақша жетпеуі мүмкін.",
            "ru": "Строителю 2,5 ZEC, самый крупный платёж кампании; другим предложениям может не хватить денег.",
            "en": "2.5 ZEC to the builder, the campaign's largest payout; the other proposals may run short."
        },
        "if_rejected": {
            "kk": "Ескі шарбақ қалады; кішірек жөндеуді жаңа ұсыныс ретінде беруге болады.",
            "ru": "Старый забор остаётся; меньший ремонт можно предложить отдельным предложением.",
            "en": "The old fence stays; a smaller repair can come back as a new proposal."
        }
    }
}


def _args(pid: int) -> dict[str, dict[str, str]]:
    return {k: dict(v) for k, v in _ARGS[str(pid)].items()}


DEMO_PROPOSALS: list[Proposal] = [
    Proposal(
        id=1,
        campaign_slug="baspana-almaty",
        title_kk="Жеткізушіден 120 кг құрғақ азық",
        title_ru="120 кг сухого корма у поставщика",
        title_en="120 kg of dry food from the supplier",
        amount_zat=_zec("0.9"),
        recipient="«Зоомир» ЖШС, Алматы (шот №4471)",
        deadline_height=BASE_HEIGHT + 56,
        created_at=height_time(BASE_HEIGHT + 8),
        arguments=_args(1),
    ),
    Proposal(
        id=2,
        campaign_slug="baspana-almaty",
        title_kk="12 итке құтыруға қарсы екпе",
        title_ru="Прививки от бешенства для 12 собак",
        title_en="Rabies shots for 12 dogs",
        amount_zat=_zec("1.1"),
        recipient="«Достар» ветеринарлық клиникасы",
        deadline_height=BASE_HEIGHT + 200,
        created_at=height_time(BASE_HEIGHT + 96),
        arguments=_args(2),
    ),
    Proposal(
        id=3,
        campaign_slug="baspana-almaty",
        title_kk="Вольерге жаңа шарбақ",
        title_ru="Новый забор для вольера",
        title_en="A new fence for the enclosure",
        amount_zat=_zec("2.5"),
        recipient="ЖК Сейітов, құрылыс жұмыстары",
        deadline_height=BASE_HEIGHT + 100,
        created_at=height_time(BASE_HEIGHT + 62),
        arguments=_args(3),
    ),
]


def demo_seed(name: str) -> str:
    """Deterministic vote key seed of a demo donor (public fixture, never use for real)."""
    return votekey.crockford_encode(_h("ashyq-demo-seed", name)[:10])


# demo donors who can vote: name -> seed (their donor codes are derived from the seeds)
DEMO_VOTERS = {name: demo_seed(name) for name in ("aigerim", "bolat", "dana", "erlan", "zhanna")}


def demo_voter_code(name: str) -> str:
    return votekey.donor_code_for_seed(DEMO_VOTERS[name])


def _vote(name: str, pid: int, choice: str, level: int, slug: str = "baspana-almaty") -> str:
    seed = DEMO_VOTERS[name]
    return vote_memo(slug, pid, votekey.donor_code_for_seed(seed), choice, level, votekey.key_at(seed, level))


def _anchor(pid: int) -> str:
    from .governance import proposal_digest  # governance does not import this module at load time

    p = next(x for x in DEMO_PROPOSALS if x.id == pid)
    return anchor_memo(p.campaign_slug, p.id, proposal_digest(p))


def _replayed_vote(name: str, pid: int, choice: str, level: int) -> str:
    """Someone who read a donor's revealed key tries to reuse it: must be ignored."""
    return _vote(name, pid, choice, level)


@dataclass
class _Raw:
    txid: str
    direction: str
    amount_zat: int
    memo_raw: str
    block_height: int | None
    seen_at: str
    pool: str = ""


def _demo_raw() -> list[_Raw]:
    rows: list[tuple[str, str, str, int | None]] = [
        # (direction, amount ZEC, memo, height)
        ("in", "0.5", donation_memo("baspana-almaty", "7KQ2M9XD", "Мысықтарға сәлем!"), BASE_HEIGHT + 10),
        ("in", "1.25", donation_memo("baspana-almaty", "H3VT8R1N", "[kz:ALA]"), BASE_HEIGHT + 14),
        ("in", "0.3", donation_memo("auyl-mektep", "QW4E9P2Z", "[kz:TUR] Балаларға табыс!"), BASE_HEIGHT + 20),
        ("in", "2", donation_memo("balalar-aurukhana", "M8F6Y0CJ", "[kz:AST] Скорейшего выздоровления"), BASE_HEIGHT + 22),
        ("in", "0.75", donation_memo("auyl-mektep", "B5N1K7TS", "[kz:AST] Good luck with the library"), BASE_HEIGHT + 31),
        ("in", "1", donation_memo("balalar-aurukhana", "R2D9X4HA", "[kz:ALA]"), BASE_HEIGHT + 40),
        ("in", "0.12345678", donation_memo("baspana-almaty", "Z9C3W5GE", "[kz:ALA] Ит-мысықтарға"), BASE_HEIGHT + 47),
        ("out", "0.9", spend_memo("baspana-almaty", "Чек №4471: 120 кг корма, оплачено поставщику", proposal_id=1), BASE_HEIGHT + 67),
        ("in", "3.5", donation_memo("balalar-aurukhana", "T6J0V2QP", "[kz:AST] Сауығып кетсін"), BASE_HEIGHT + 66),
        ("out", "0.6", spend_memo("auyl-mektep", "Шот-фактура 2026-118: 40 кітап, жеткізу қосылған"), BASE_HEIGHT + 80),
        # foreign memo from some other wallet: counted for the fund, no campaign
        ("in", "0.05", "thanks for the work, from a zingo user", BASE_HEIGHT + 85),
        # malformed AQ1 memo (broken donor code) for a known campaign
        ("in", "0.2", "AQ1|baspana-almaty|??BAD-CODE|", BASE_HEIGHT + 90),
        # memo names a campaign that does not exist
        ("in", "0.4", donation_memo("zhol-zhondeu", "4P8S2K6M", "for the road"), BASE_HEIGHT + 95),
        ("out", "1.5", spend_memo("balalar-aurukhana", "Аванс 25% по договору поставки инфузомата"), BASE_HEIGHT + 110),
        # in the mempool, not mined yet
        ("in", "0.8", donation_memo("auyl-mektep", "N7A3E1WD", "Сәттілік!"), None),
        # --- donors decide (core/governance.py): donors with vote keys, votes, a replay ---
        ("in", "0.6", donation_memo("baspana-almaty", demo_voter_code("aigerim")), BASE_HEIGHT + 12),
        ("in", "0.35", donation_memo("baspana-almaty", demo_voter_code("bolat"), "[kz:ALA] Рақмет!"), BASE_HEIGHT + 18),
        ("in", "0.25", donation_memo("auyl-mektep", demo_voter_code("zhanna")), BASE_HEIGHT + 25),
        ("in", "1", donation_memo("baspana-almaty", demo_voter_code("dana"), "[kz:KAR]"), BASE_HEIGHT + 44),
        ("in", "0.15", donation_memo("baspana-almaty", demo_voter_code("erlan")), BASE_HEIGHT + 50),
        # P1 (deadline +56): approved, final at +66, then paid by the spend at +67 that names P1
        ("in", "0.0001", _vote("aigerim", 1, "yes", 0), BASE_HEIGHT + 30),
        ("in", "0.0001", _vote("bolat", 1, "yes", 0), BASE_HEIGHT + 33),
        ("in", "0.0001", _vote("dana", 1, "no", 0), BASE_HEIGHT + 52),
        ("in", "0.0001", _vote("dana", 1, "yes", 1), BASE_HEIGHT + 54),  # changed her mind
        ("in", "0.0001", _vote("erlan", 1, "no", 0), BASE_HEIGHT + 55),
        # P3 (deadline +100): rejected; a copied key is ignored
        ("in", "0.0001", _replayed_vote("aigerim", 3, "yes", 0), BASE_HEIGHT + 70),
        ("in", "0.0001", _vote("aigerim", 3, "no", 1), BASE_HEIGHT + 72),
        ("in", "0.0001", _vote("dana", 3, "no", 2), BASE_HEIGHT + 75),
        ("in", "0.0001", _vote("bolat", 3, "yes", 1), BASE_HEIGHT + 81),
        # P2 (deadline +200): open
        ("in", "0.0001", _vote("aigerim", 2, "yes", 2), BASE_HEIGHT + 105),
        ("in", "0.0001", _vote("zhanna", 2, "yes", 0), BASE_HEIGHT + 108),  # gave to another campaign: no weight
        ("in", "0.0001", _vote("erlan", 2, "yes", 1), BASE_HEIGHT + 112),
        ("in", "0.0001", _vote("dana", 2, "no", 3), BASE_HEIGHT + 115),
        ("in", "0.0001", _vote("bolat", 2, "yes", 2), None),  # in the mempool
        # the fund pins each proposal's text on chain right after publishing it: a self-transfer
        # whose only cost is the fee (0.0001 ZEC), seen by the viewing key as an "out" row
        ("out", "0.0001", _anchor(1), BASE_HEIGHT + 9),
        ("out", "0.0001", _anchor(3), BASE_HEIGHT + 63),
        ("out", "0.0001", _anchor(2), BASE_HEIGHT + 97),
    ]
    out = []
    for i, (d, amount, memo, height) in enumerate(rows):
        seen = height_time(height if height is not None else DEMO_TIP + 1)
        out.append(_Raw(demo_txid(i), d, _zec(amount), memo, height, seen))
    return out


def _flagged_spend_rows(first_index: int) -> list[_Raw]:
    """MOCK DATA, only with MOCK_FLAGGED_SPENDS=1 (the scripted demo): two spends the rules do not count.

    P1 is paid at +62, before its result is final (+66): ``before_finality``. P3 was rejected, yet a spend
    names it: ``not_approved``. Both appear in the audit and are left out of the counted spend."""
    rows = [
        ("0.1", spend_memo("baspana-almaty", "Ерте төлем: нәтиже бекітілместен бұрын (mock)", proposal_id=1), BASE_HEIGHT + 62),
        ("0.4", spend_memo("baspana-almaty", "Шарбақ материалдары, ұсыныс қабылданбаған (mock)", proposal_id=3), BASE_HEIGHT + 104),
    ]
    return [_Raw(demo_txid(first_index + i), "out", _zec(a), m, h, height_time(h)) for i, (a, m, h) in enumerate(rows)]


class MockChain:
    """In-memory chain. Confirmations are derived from the current tip."""

    def __init__(self, *, tip: int = DEMO_TIP, fixtures: bool = True, flagged_spends: bool | None = None):
        self._tip = tip
        self._txs: list[_Raw] = _demo_raw() if fixtures else []
        if flagged_spends is None:
            flagged_spends = os.environ.get("MOCK_FLAGGED_SPENDS", "").strip().lower() in ("1", "true", "yes")
        if fixtures and flagged_spends:
            self._txs += _flagged_spend_rows(len(self._txs))
        self._n = len(self._txs)
        self.campaigns: list[Campaign] = [replace(c) for c in DEMO_CAMPAIGNS] if fixtures else []
        self.proposals: list[Proposal] = [replace(p) for p in DEMO_PROPOSALS] if fixtures else []
        self.viewing_key = DEMO_VIEWING_KEY
        self.birthday = DEMO_BIRTHDAY

    # --- ChainAdapter ----------------------------------------------------

    def tip_height(self) -> int:
        return self._tip

    def list_transactions(self, since_height: int | None = None) -> list[LedgerTx]:
        out = []
        for r in self._txs:
            h = r.block_height if r.block_height is not None and r.block_height <= self._tip else None
            if since_height is not None and h is not None and h < since_height:
                continue
            out.append(
                LedgerTx(
                    txid=r.txid,
                    campaign_slug=None,
                    direction=r.direction,  # type: ignore[arg-type]
                    amount_zat=r.amount_zat,
                    memo_raw=r.memo_raw,
                    donor_code=None,
                    note="",
                    block_height=h,
                    confirmations=0 if h is None else self._tip - h + 1,
                    seen_at=r.seen_at,
                    pool=r.pool,
                )
            )
        return out

    # --- test / demo controls ---------------------------------------------

    def add_tx(self, direction: str, amount_zat: int, memo: str, *, mined: bool = False, txid: str | None = None,
               pool: str = "") -> str:
        """Add a transaction to the mempool (or mine it at the current tip).

        ``pool`` is what a wallet reports for incoming value: "orchard", "ironwood" (both valid) or any
        other name, which the ledger flags instead of dropping."""
        self._n += 1
        tid = txid or demo_txid(f"extra-{self._n}")
        height = self._tip if mined else None
        self._txs.append(_Raw(tid, direction, amount_zat, memo, height, height_time(self._tip + 1), pool))
        return tid

    def add_donation(self, slug: str, donor_code: str, amount_zat: int, text: str = "", *, mined: bool = False,
                     pool: str = "") -> str:
        return self.add_tx("in", amount_zat, donation_memo(slug, donor_code, text), mined=mined, pool=pool)

    def add_spend(
        self, slug: str, amount_zat: int, receipt: str, *, mined: bool = False, proposal_id: int | None = None
    ) -> str:
        return self.add_tx("out", amount_zat, spend_memo(slug, receipt, proposal_id=proposal_id), mined=mined)

    def mine(self, blocks: int = 1) -> int:
        """Advance the tip; mempool transactions land in the first new block."""
        if blocks < 1:
            raise ValueError("blocks must be >= 1")
        first = self._tip + 1
        for r in self._txs:
            if r.block_height is None:
                r.block_height = first
        self._tip += blocks
        return self._tip

    def rewind(self, to_height: int) -> None:
        """Simulate a reorg: the tip drops; transactions above it return to the mempool."""
        self._tip = to_height
        for r in self._txs:
            if r.block_height is not None and r.block_height > to_height:
                r.block_height = None

    def drop(self, txid: str) -> None:
        self._txs = [r for r in self._txs if r.txid != txid]


def seed_demo(store, chain: MockChain | None = None) -> None:
    """Insert the demo campaigns and proposals into a store (idempotent)."""
    for c in (chain.campaigns if chain is not None else DEMO_CAMPAIGNS):
        store.upsert_campaign(c)
    for p in (chain.proposals if chain is not None else DEMO_PROPOSALS):
        store.upsert_proposal(p)
