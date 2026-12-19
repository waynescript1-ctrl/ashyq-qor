"""Set up your own open fund: python -m tools newfund [--name NAME ...] (docs/ADOPT.md)

Asks a few questions (or takes them as flags, for scripts and CI) and writes one folder:

* ``fund.json``      the campaign in the format the app loads (FUND_FILE), with draft proposals for the
                     chosen rule preset (``simple``: no voting; ``club``: members vote with their dues;
                     ``grants``: a grant round with a quorum, milestones and a conflict-of-interest field);
* ``README.md``      how donors pay, vote and check the books, in the chosen languages;
* ``VIEWING_KEY.md`` how to make the wallet and publish its viewing key (UFVK), step by step;
* ``donate-qr.html`` a printable QR page, only when an address is given;
* ``fund.ufvk.txt`` / ``fund.birthday.txt`` only when a viewing key / birthday height is given.

It never creates a wallet or a key, never asks for a seed or a spending key, and never touches the
network: an address is checked offline with core/address.py (checksum, network, takes memos), a viewing
key with core.address.classify_viewing_key.

  python -m tools newfund                                   # interactive
  python -m tools newfund --name "Paws of Almaty" --preset simple --network test --out funds/paws
  python -m tools newfund --name "Robotics club" --preset club --langs kk,ru --address utest1...
  python -m tools newfund --name "Community grants Q1" --preset grants --network main --ufvk uview1...
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from html import escape
from pathlib import Path
from typing import Any, Callable

from core import address as addr_mod
from core.governance import FINALITY_DEPTH, VOTE_AMOUNT_ZAT, check_disclosure, check_milestones
from core.memo import MemoError, donation_memo, spend_memo, validate_slug
from core.models import ZAT_PER_ZEC

LANGS = ("kk", "ru", "en")
NETWORKS = {"test": "test", "testnet": "test", "main": "main", "mainnet": "main"}
EXAMPLE_CODE = "7KQ2M9XD"  # the code in the docs' examples; a real donor gets a fresh one

# Rule presets use only proposal fields the app reads today (core/models.py Proposal):
# quorum_bps, disclosure_*, milestones, and the voting time given to `infra/live.py propose --hours`.
PRESETS: dict[str, dict[str, Any]] = {
    "simple": {
        "about": "a simple open fund: donations in, receipts out, no voting",
        "vote_hours": None, "quorum_bps": 0, "milestones": False, "disclosure": False,
    },
    "club": {
        "about": "a club: members pay dues and vote on each spend (weight = dues paid), quorum 50%",
        "vote_hours": 72, "quorum_bps": 5000, "milestones": False, "disclosure": True,
    },
    "grants": {
        "about": "a grant round: donors vote on each grant for a week, quorum 20%, paid in milestones, "
                 "with a conflict-of-interest disclosure",
        "vote_hours": 168, "quorum_bps": 2000, "milestones": True, "disclosure": True,
    },
}
DRAFT_ZAT = 10_000_000  # 0.1 of a coin: a placeholder the fund replaces


class FundError(ValueError):
    pass


# --- inputs ----------------------------------------------------------------------------


def slugify(name: str) -> str:
    """'Paws of Almaty!' -> 'paws-of-almaty'; non-Latin names give '' (then a slug must be given)."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:48].strip("-")


def parse_langs(value: str) -> list[str]:
    langs = [x.strip().lower() for x in str(value).replace(" ", ",").split(",") if x.strip()]
    bad = [x for x in langs if x not in LANGS]
    if bad or not langs:
        raise FundError(f"languages must be some of {', '.join(LANGS)} (got {value!r})")
    return list(dict.fromkeys(langs))


def parse_goal(value: str | None) -> int:
    if value in (None, ""):
        return 0
    try:
        zat = round(float(str(value).replace(",", ".")) * ZAT_PER_ZEC)
    except ValueError:
        raise FundError(f"goal must be a number of coins, like 5 or 0.5 (got {value!r})") from None
    if not 0 <= zat <= 21_000_000 * ZAT_PER_ZEC:
        raise FundError("goal must be between 0 and 21 000 000")
    return zat


def check_address(address: str, network: str) -> tuple[str, list[str]]:
    """'auto' or a shielded address of ``network`` that takes memos (offline check)."""
    a = (address or "auto").strip()
    if a == "auto":
        return a, []
    try:
        addr_mod.require_memo_capable(a, network)  # type: ignore[arg-type]
    except addr_mod.AddressError as e:
        raise FundError(f"address: {e}") from None
    return a, addr_mod.fund_use_warnings(a)


_SECRET_HINTS = ("secret", "xprv", "zxsk", "uskt", "usk1")


def check_ufvk(key: str, network: str) -> str:
    """A full viewing key of ``network``. Anything that looks like a spending key or a seed is refused
    without being written anywhere."""
    k = (key or "").strip()
    low = k.lower()
    if len(k.split()) >= 12 or low.startswith(_SECRET_HINTS):
        raise FundError("this looks like a seed phrase or a spending key: never give it to any tool. "
                        "Export the viewing key (UFVK, starts with uview) instead; see VIEWING_KEY.md")
    try:
        info = addr_mod.classify_viewing_key(k)
    except addr_mod.AddressError as e:
        raise FundError(f"viewing key: {e}") from None
    if info.kind != "ufvk":
        raise FundError(f"this is a {info.kind}, not a full viewing key: auditors need the UFVK "
                        "to see spends as well as donations")
    if info.network != network:
        raise FundError(f"viewing key is for {info.network}net, the fund is on {network}net")
    return k


# --- outputs ---------------------------------------------------------------------------


def _titles(cfg: dict[str, Any]) -> dict[str, str]:
    name = cfg["name"]
    return {f"title_{lang}": (cfg.get("titles") or {}).get(lang) or name for lang in LANGS}


def _drafts(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    rule = PRESETS[cfg["preset"]]
    if rule["vote_hours"] is None:
        return []
    d: dict[str, Any] = {
        "id": 1, "campaign_slug": cfg["slug"],
        "title_kk": "Бірінші ұсыныс (ауыстырыңыз)", "title_ru": "Первое предложение (замените)",
        "title_en": "First proposal (replace me)",
        "amount_zat": DRAFT_ZAT, "recipient": "who is paid and how to check them (replace me)",
    }
    if rule["quorum_bps"]:
        d["quorum_bps"] = rule["quorum_bps"]
    if rule["disclosure"]:
        for lang in LANGS:
            d[f"disclosure_{lang}"] = ""  # empty = "none declared"; write any tie to the recipient here
    if rule["milestones"]:
        d["milestones"] = [
            {"title_kk": "Бірінші кезең", "title_ru": "Первый этап", "title_en": "First milestone",
             "amount_zat": DRAFT_ZAT * 6 // 10},
            {"title_kk": "Екінші кезең", "title_ru": "Второй этап", "title_en": "Second milestone",
             "amount_zat": DRAFT_ZAT * 4 // 10},
        ]
    # the same checks the app's fund loader runs, so a generated draft always loads
    check_milestones(d.get("milestones"), d["amount_zat"])
    for lang in LANGS:
        check_disclosure(d.get(f"disclosure_{lang}"))
    return [d]


def fund_json(cfg: dict[str, Any]) -> dict[str, Any]:
    rule = PRESETS[cfg["preset"]]
    comment = (f"Made by python -m tools newfund, preset '{cfg['preset']}' ({rule['about']}), network "
               f"{cfg['network']}. Load it with FUND_FILE. address 'auto' = a fresh address of the fund's "
               "watch-only wallet.")
    if rule["vote_hours"]:
        comment += (f" 'drafts' are not shown until published: python infra/live.py propose --draft 1 "
                    f"--hours {rule['vote_hours']} sets the deadline and pins the text on chain.")
    doc: dict[str, Any] = {
        "_comment": comment,
        "campaigns": [{"slug": cfg["slug"], **_titles(cfg), "address": cfg["address"], "goal_zat": cfg["goal_zat"]}],
        "proposals": [],
    }
    drafts = _drafts(cfg)
    if drafts:
        doc["drafts"] = drafts
    return doc


T: dict[str, dict[str, str]] = {
    "pay_h": {"en": "How to give", "ru": "Как пожертвовать", "kk": "Қалай қайырымдылық жасауға болады"},
    "pay": {
        "en": "Open the fund's page or bot, choose \"{title}\" and pay the QR from any shielded Zcash wallet. "
              "The memo carries a fresh donor code, for example `{memo}`. Keep the code and the secret vote "
              "key the page shows: the code finds your gift in the public books, the key lets you vote.",
        "ru": "Откройте страницу или бота фонда, выберите «{title}» и оплатите QR из любого кошелька Zcash "
              "с защищёнными адресами. В memo будет новый код донора, например `{memo}`. Сохраните код и "
              "секретный ключ голосования со страницы: по коду вы найдёте свой платёж в открытых книгах, "
              "ключом голосуете.",
        "kk": "Қордың бетін немесе ботын ашып, «{title}» таңдаңыз да, QR-ды кез келген қорғалған Zcash "
              "әмиянынан төлеңіз. Memo-да жаңа донор коды болады, мысалы `{memo}`. Беттегі кодты және "
              "құпия дауыс кілтін сақтаңыз: код төлеміңізді ашық кітаптан табады, кілтпен дауыс бересіз.",
    },
    "vote_h": {"en": "How to vote", "ru": "Как голосовать", "kk": "Қалай дауыс беруге болады"},
    "vote": {
        "en": "When the fund publishes a proposal, open its card on the page, type your vote key and pay "
              "the vote QR ({vote} of a coin). Your weight is what your code gave to this campaign before "
              "the deadline. You can change your vote until the deadline; the last one counts. Votes are "
              "public with their donor code, not secret.",
        "ru": "Когда фонд публикует предложение, откройте его карточку, введите ключ голосования и оплатите "
              "QR голоса ({vote} монеты). Ваш вес — сколько ваш код дал этому сбору до дедлайна. Голос можно "
              "менять до дедлайна, считается последний. Голоса видны всем вместе с кодом донора, они не тайные.",
        "kk": "Қор ұсыныс жариялағанда, оның картасын ашып, дауыс кілтін енгізіп, дауыс QR-ын төлеңіз "
              "({vote} монета). Салмағыңыз — кодыңыздың осы жиынға мерзімге дейін берген сомасы. Мерзімге "
              "дейін дауысты өзгертуге болады, соңғысы саналады. Дауыстар донор кодымен бірге бәріне "
              "көрінеді, олар құпия емес.",
    },
    "check_h": {"en": "How to check the books", "ru": "Как проверить книги", "kk": "Кітапты қалай тексеруге болады"},
    "check": {
        "en": "The fund publishes its viewing key. Import it into your own wallet (watch-only) and you see "
              "every donation and every spend with its memo; or run the audit command below. Nobody can "
              "spend with this key.",
        "ru": "Фонд публикует ключ просмотра. Импортируйте его в свой кошелёк (только просмотр), и вы "
              "увидите каждое пожертвование и каждую трату с memo; или запустите команду проверки ниже. "
              "Тратить этим ключом нельзя.",
        "kk": "Қор қарау кілтін жариялайды. Оны өз әмияныңызға (тек қарау) импорттасаңыз, әр қайырымдылық "
              "пен әр шығынды memo-сымен көресіз; немесе төмендегі тексеру командасын іске қосыңыз. Бұл "
              "кілтпен ақша жұмсауға болмайды.",
    },
}


def readme(cfg: dict[str, Any]) -> str:
    rule = PRESETS[cfg["preset"]]
    slug, net = cfg["slug"], cfg["network"]
    coin = "ZEC" if net == "main" else "TAZ, test coins with no value"
    memo = donation_memo(slug, EXAMPLE_CODE)
    titles = _titles(cfg)
    vote = f"{VOTE_AMOUNT_ZAT / ZAT_PER_ZEC:g}"
    out = [f"# {cfg['name']}", "",
           f"An open fund made with `python -m tools newfund` (Ashyq Qor, docs/ADOPT.md). "
           f"Slug `{slug}`, network **{net}net** ({coin}), preset **{cfg['preset']}**: {rule['about']}.", ""]
    for lang in cfg["langs"]:
        out += [f"## {T['pay_h'][lang]} ({lang})", "", T["pay"][lang].format(title=titles[f'title_{lang}'], memo=memo), ""]
        if rule["vote_hours"]:
            out += [f"### {T['vote_h'][lang]}", "", T["vote"][lang].format(vote=vote), ""]
        out += [f"### {T['check_h'][lang]}", "", T["check"][lang], ""]
    out += ["## For the fund's keeper", "",
            "1. Make the wallet on your own machine and publish only its viewing key: `VIEWING_KEY.md`.",
            "2. Point the app at this folder's `fund.json` (`FUND_FILE`); `address: auto` gives the campaign a "
            "fresh address of the watch-only wallet. Run setup: `infra/README.md`.",
            "3. Every payment out carries a receipt memo, for example "
            f"`{spend_memo(slug, 'invoice 12, what was bought')}`. Write no names of private people there.",
            ""]
    if rule["vote_hours"]:
        p_memo = spend_memo(slug, "invoice 12", proposal_id=1, milestone=1 if rule["milestones"] else None)
        out += ["## Rules of this preset", "",
                f"- Voting time: {rule['vote_hours']} hours, turned into a deadline block height when you publish "
                f"a draft: `python infra/live.py propose --draft 1 --hours {rule['vote_hours']}`. The draft's "
                "text is pinned on chain by its SHA-256, so a later edit shows as `anchor_mismatch`.",
                f"- Quorum: {rule['quorum_bps'] / 100:g}% of the eligible weight must vote "
                f"(`quorum_bps: {rule['quorum_bps']}`), otherwise the result is `no_quorum`.",
                "- Weight is money: what a donor code gave to this campaign before the deadline.",
                f"- Pay only after the result is final (deadline + {FINALITY_DEPTH} blocks), with the proposal "
                f"in the memo: `{p_memo}`. An early, unapproved or too large payment is flagged in public.",
                ]
        if rule["disclosure"]:
            out.append("- `disclosure_kk/ru/en`: write any tie between the people deciding and the recipient; "
                       "empty shows as \"none declared\". It is part of the pinned text.")
        if rule["milestones"]:
            out.append("- `milestones`: tranches that add up to the amount; each payment names one (`M1`, `M2`), "
                       "a tranche paid past its amount is flagged `over_milestone`.")
        out += ["- Not in this preset (not built): a separate review period before voting, a veto by key "
                "holders, secret ballots. One spending key signs; a payment against the vote is flagged, "
                "not blocked.", ""]
    out += ["## Check it yourself", "",
            "From a clone of the Ashyq Qor repository, with this folder next to it. The audit starts a throwaway "
            "watch-only wallet from the published key; it needs a light server, not the fund's server.", "",
            "```bash",
            f"python -m core.audit verify --ufvk fund.ufvk.txt --birthday $(cat fund.birthday.txt) --fund fund.json"
            f"{' --network main' if net == 'main' else ''}",
            f"python -m tools export {slug} --format zip --ufvk fund.ufvk.txt --birthday $(cat fund.birthday.txt) "
            "--fund fund.json",
            "```", "",
            "## Limits (honest)", "",
            "- Amounts, memos and timing are public to everyone with the viewing key; donor addresses are not.",
            "- In a small fund the amount and the time of a gift can point to the person who gave it.",
            "- Votes are pseudonymous and weighted by money; one person with several codes counts as several voters.",
            ]
    if net == "main":
        out.append("- Mainnet: the app runs receive-only (docs/MAINNET.md); nothing of this kit has run on "
                   "mainnet yet. Spends are signed in your own wallet, never by the server.")
    else:
        out.append("- Testnet: the coins have no value. Move to mainnet with a new wallet, never the testnet seed.")
    if cfg.get("qr"):
        out += ["", "`donate-qr.html` is a printable sheet with the fund's address. A shared QR cannot carry a "
                "personal donor code: gifts through it count in the totals but give no vote and cannot be found "
                "by code. For that, donors use the page or the bot."]
    return "\n".join(out) + "\n"


def viewing_key_md(cfg: dict[str, Any]) -> str:
    net = cfg["network"]
    hrp = "uview1" if net == "main" else "uviewtest1"
    have = "is in `fund.ufvk.txt`" if cfg.get("ufvk") else "is not given yet"
    return f"""# The fund's viewing key ({net}net)

The viewing key (UFVK) lets anyone see this fund's donations and spends with their memos. It cannot
spend. The tool that made this folder never created a wallet or a key; the key {have}.

1. On your own computer (not a server, not a shared one), make a **new** wallet only for this fund, with
   a wallet you trust (zecd, Zingo, YWallet). A new seed, never one that held other money:
   the viewing key shows this wallet's whole history, forever. Note the block height now: the birthday.
2. Write the seed on paper. It never goes into this folder, git, a chat or a server.
3. Export the **full viewing key** (starts with `{hrp}`). With zecd: `zecd export-ufvk`.
4. Save it as `fund.ufvk.txt` and the birthday as `fund.birthday.txt` next to `fund.json`, or run
   `python -m tools newfund ... --ufvk {hrp}... --birthday N` again; the tool checks the key's checksum
   and network offline and refuses anything that looks like a seed or a spending key.
5. Start a watch-only wallet from the key on the server (`infra/README.md`; mainnet: docs/MAINNET.md)
   and publish the key next to the fund's page, so anyone can check.

A viewing key cannot be taken back. If it leaks before you meant to publish it, nothing can be stolen,
but the history is visible: move the money to a new wallet if that matters.
"""


def qr_page(cfg: dict[str, Any]) -> str:
    from core.qr import qr_svg
    from core.zip321 import payment_uri

    uri = payment_uri(cfg["address"], label=cfg["name"][:60])
    svg = qr_svg(uri, title=cfg["name"])
    net = "testnet: test coins only, no value" if cfg["network"] == "test" else "mainnet"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{escape(cfg['name'])}: donate</title>
<style>body{{font-family:system-ui,sans-serif;max-width:170mm;margin:12mm auto;color:#1b2333}}
.qr svg{{width:90mm;height:90mm}}code{{word-break:break-all;font-size:9pt}}small{{color:#4a5468}}
@media print{{a{{color:inherit;text-decoration:none}}}}</style></head><body>
<h1>{escape(cfg['name'])}</h1>
<p>Zcash, {escape(net)}. Scan with a shielded wallet.</p>
<div class="qr">{svg}</div>
<p><code>{escape(cfg['address'])}</code></p>
<p><small>This shared QR carries no donor code: a gift through it counts in the fund's public totals but gives
no vote and cannot be found later by code. For a personal code and vote key, use the fund's page or bot.
Amounts and memos are visible to everyone with the fund's viewing key; your wallet address is not.</small></p>
</body></html>
"""


def build(cfg: dict[str, Any]) -> dict[str, str]:
    """File name -> content. Pure: no disk, no network."""
    files = {"fund.json": json.dumps(fund_json(cfg), ensure_ascii=False, indent=1) + "\n",
             "README.md": readme(cfg), "VIEWING_KEY.md": viewing_key_md(cfg)}
    if cfg.get("qr"):
        files["donate-qr.html"] = qr_page(cfg)
    if cfg.get("ufvk"):
        files["fund.ufvk.txt"] = cfg["ufvk"] + "\n"
    if cfg.get("birthday") is not None:
        files["fund.birthday.txt"] = f"{cfg['birthday']}\n"
    return files


def make_config(*, name: str, slug: str | None = None, langs: str = "kk,ru,en", preset: str = "simple",
                network: str = "test", address: str = "auto", goal: str | None = None, ufvk: str | None = None,
                birthday: int | None = None, titles: dict[str, str] | None = None) -> dict[str, Any]:
    """Validate every answer; FundError names the first problem."""
    name = " ".join(str(name or "").split())
    if not name or len(name) > 120:
        raise FundError("name must be 1-120 characters")
    s = (slug or slugify(name)).strip().lower()
    if not s:
        raise FundError("give a slug (a-z, 0-9, '-'): the name has no Latin letters to make one from")
    try:
        validate_slug(s)
    except MemoError as e:
        raise FundError(str(e)) from None
    if preset not in PRESETS:
        raise FundError(f"preset must be one of {', '.join(PRESETS)}")
    net = NETWORKS.get(str(network).strip().lower())
    if net is None:
        raise FundError("network must be test or main")
    a, warnings = check_address(address, net)
    if birthday is not None and (isinstance(birthday, bool) or not isinstance(birthday, int) or birthday < 0):
        raise FundError("birthday must be a block height (a whole number)")
    cfg = {"name": name, "slug": s, "langs": parse_langs(langs), "preset": preset, "network": net,
           "address": a, "goal_zat": parse_goal(goal), "ufvk": check_ufvk(ufvk, net) if ufvk else None,
           "birthday": birthday, "titles": {k: " ".join(v.split()) for k, v in (titles or {}).items() if v},
           "warnings": warnings}
    cfg["qr"] = a != "auto"
    return cfg


def write(cfg: dict[str, Any], out: Path, *, force: bool = False) -> list[Path]:
    if out.exists() and any(out.iterdir()) and not force:
        raise FundError(f"{out} is not empty (use --force to overwrite the generated files)")
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for fname, text in build(cfg).items():
        p = out / fname
        p.write_text(text, encoding="utf-8", newline="\n")
        written.append(p)
    return written


# --- CLI -------------------------------------------------------------------------------


def _ask(prompt: str, default: str, read: Callable[[str], str]) -> str:
    ans = read(f"{prompt} [{default}]: " if default else f"{prompt}: ").strip()
    return ans or default


def interactive(a: argparse.Namespace, read: Callable[[str], str] = input) -> None:
    a.name = _ask("Fund name", a.name or "", read)
    a.slug = _ask("Slug (a-z, 0-9, -)", a.slug or slugify(a.name), read)
    a.langs = _ask("Languages (kk,ru,en)", a.langs, read)
    a.preset = _ask("Rules: simple | club | grants", a.preset, read)
    a.network = _ask("Network: test | main", a.network, read)
    a.address = _ask("Shielded address, or auto (the watch-only wallet gives one)", a.address, read)
    a.goal = _ask("Goal in coins (0 = none)", a.goal or "0", read)
    a.ufvk = _ask("Viewing key uview... (empty = later; never a seed)", a.ufvk or "", read) or None


def main(argv: list[str] | None = None, read: Callable[[str], str] = input) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools newfund", description=__doc__.split("\n\n")[0])
    ap.add_argument("--name", help="fund name (with it, nothing is asked)")
    ap.add_argument("--slug", help="campaign slug for memos (default: from the name)")
    ap.add_argument("--langs", default="kk,ru,en", help="languages of the README: kk,ru,en")
    ap.add_argument("--preset", default="simple", choices=list(PRESETS))
    ap.add_argument("--network", default="test", help="test | main")
    ap.add_argument("--address", default="auto", help="shielded address of the fund, or auto")
    ap.add_argument("--goal", help="goal in coins")
    ap.add_argument("--ufvk", help="the fund's full viewing key (public); never a seed or spending key")
    ap.add_argument("--birthday", type=int, help="block height the wallet was made at")
    for lang in LANGS:
        ap.add_argument(f"--title-{lang}", help=f"campaign title in {lang} (default: the name)")
    ap.add_argument("--out", help="output folder (default: fund-<slug>)")
    ap.add_argument("--force", action="store_true", help="write into a folder that is not empty")
    ap.add_argument("--interactive", action="store_true", help="ask even when --name is given")
    a = ap.parse_args(argv)
    if a.interactive or not a.name:
        if not a.interactive and not sys.stdin.isatty():
            print("newfund: no --name and no terminal to ask in; pass the answers as flags (--help)", file=sys.stderr)
            return 2
        try:
            interactive(a, read)
        except EOFError:
            print("newfund: input ended before every answer was given", file=sys.stderr)
            return 2
    try:
        cfg = make_config(name=a.name, slug=a.slug, langs=a.langs, preset=a.preset, network=a.network,
                          address=a.address, goal=a.goal, ufvk=a.ufvk, birthday=a.birthday,
                          titles={lang: getattr(a, f"title_{lang}") for lang in LANGS})
        out = Path(a.out or f"fund-{cfg['slug']}")
        files = write(cfg, out, force=a.force)
    except FundError as e:
        print(f"newfund: {e}", file=sys.stderr)
        return 1
    for w in cfg["warnings"]:
        print(f"warning: {w}")
    print(f"{cfg['preset']} fund '{cfg['name']}' ({cfg['network']}net, slug {cfg['slug']}) in {out}:")
    for p in files:
        print(f"  {p.name}")
    print("Next: VIEWING_KEY.md (make the wallet yourself), then README.md. No wallet, key or network was used.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
