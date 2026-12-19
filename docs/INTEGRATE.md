# Integrate Ashyq Qor

Three ways to use this repository today, each with exact steps and the smallest piece of code you need:
a **wallet** that shows and sends fund memos, a **grant program** that runs a round in the open, and a
**charity or club** that keeps its books in the open. How the parts fit: [ARCHITECTURE.md](ARCHITECTURE.md).
What is not ready: [the last section](#not-ready-for-production).

## Install

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
python -m pip install -e .                        # the library and the CLI: standard library only
python -m pip install -e ".[server]"              # + the API and the page (FastAPI, uvicorn, qrcode)
python -m pip install -e ".[all]"                 # + the Telegram bot
ashyq --help                                      # the same commands as python -m tools
ashyq-audit verify --from-export docs/runs/live-run-2.audit.json --fund docs/runs/live-run-2.fund.json
```

The library is `core/api_public.py`; import only from it. Its names are stable for `API_VERSION` 1.x and
are tested on their own in `tests/test_public_api.py`; `tests/test_packaging.py` checks that the library and
`ashyq --help` work with no third-party package installed. For exact, pip-audited versions of the server
dependencies use `python -m pip install -r requirements.txt` first. The package is not on PyPI; its top-level
packages are named `core`, `api`, `bot`, `tools`, so keep it in its own virtual environment.

```python
from core.api_public import (parse_memo, donation_memo, vote_memo, spend_memo, anchor_memo, veto_memo,
                             report_memo, payment_uri, parse_uri, proposal_digest, load_proposal, evaluate,
                             verify, newfund_files, row, Zip1016Rule, generate_vote_seed, donor_code_for_seed,
                             vote_key_at)
```

## a. A wallet (Zashi, Unstoppable, Zingo, Ywallet, ...)

Goal: a user pays a fund's ZIP 321 link and sees "donation to campaign X, code Y" or "vote yes on
proposal N" instead of raw text, and can check that a proposal's text is pinned on chain. No new
cryptography, no server of ours: memos and links only.

**1. Keep the memo of a ZIP 321 link.** A fund's link is `zcash:<address>?amount=<ZEC>&memo=<base64url>`.
Decode `memo` (base64url without padding, ZIP 321), show it on the confirmation screen and send it. Never
pay without it: the memo is the only thing that ties the payment to the donor code. What we changed in
Unstoppable Wallet for this: [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080)
(read `memo`, `label` and `message` from `zcash:` links) and
[#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081) (remove an unused memo
decoder), both open; before and after: [UNSTOPPABLE_FIXES.md](UNSTOPPABLE_FIXES.md). In ZIP 321 itself:
[zcash/zips#1604](https://github.com/zcash/zips/pull/1604) (a wrong value in the multi-asset example),
open. The full list of link rules: [wallet recommendations](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#wallet-recommendations-for-zip-321-links-with-memos).

**2. Recognise the memo kinds.** Port the reader in
[Reading a memo](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#reading-a-memo-normative-more-tolerant-than-the-grammar)
(about 80 lines; it never fails, anything unknown is `foreign`) and run the
[test vectors](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#test-vectors): the `aq1-*` and `memo-*` JSON blocks are exact
strings with the expected fields. Here they run against the Python code in `tests/test_memo_vectors.py` and
`tests/test_zip_draft_vectors.py`; copy the blocks into your wallet's test suite. In Python:

```python
(pay,) = parse_uri(link)                    # address, amount_zat, memo (bytes), label, message
m = parse_memo(pay.memo)                    # never raises
if m.kind == "donation":
    title = f"Donation to {m.campaign_slug}, code {m.donor_code}"
elif m.kind == "vote":
    title = f"Vote {m.choice} on proposal P{m.proposal_id}"
else:
    title = None                            # show the raw text only; always show it anyway
```

**3. Send a donation or a vote from the wallet.** A donation is any amount with
`donation_memo(slug, donor_code)`. The donor code comes from a vote-key seed the donor keeps
(`generate_vote_seed()`, `donor_code_for_seed(seed)`; the derivation and a known-answer vector,
seed `0123456789ABCDEF` gives code `05VA0QHP`, are in [CONTRACT.md](../CONTRACT.md#vote-keys-corevotekeypy)).
A wallet that stores the seed like any other secret can vote without the fund's page: 0.0001 ZEC
(`VOTE_AMOUNT_ZAT`) to the campaign address with
`vote_memo(slug, proposal_id, code, "yes", level, vote_key_at(seed, level))`, where `level` is higher than any
level this code used before (0 for its first vote; a level already used is `stale_key`). Without stored seeds, open the fund's
page: it builds the same link in the browser.

**4. Read proposal anchors.** The fund pins each proposal's text by sending itself
`AQ1|<slug>|PROP|P<id>|<sha256>`. With the fund's published UFVK imported as watch-only (with its birthday
height), the wallet sees that outgoing memo and can compare it with the proposal the fund publishes
(`GET /api/proposals/<id>`, field `proposal`):

```python
p = load_proposal(published["proposal"])
m = parse_memo(outgoing_memo)
pinned = m.kind == "anchor" and m.proposal_id == p.id and m.text == proposal_digest(p)
```

The digest is SHA-256 over the proposal's canonical JSON ([spec](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#proposals-and-anchors)).
Only the first confirmed anchor of a proposal counts; a later edit shows as `anchor_mismatch`.

**5. Say who can read it.** A payment to a fund that published its viewing key has a public amount and
memo. Tell the donor before they type a name into the note.

**Minimal code surface:** a ZIP 321 parser that keeps `memo`; the memo reader (one function, string
splitting); optionally SHA-256 + PBKDF2 for vote keys and SHA-256 over canonical JSON for anchors.

## b. A grant program (a ZIP 1016-style round)

Goal: donors to a round decide each grant; review window, quorum, veto, milestone payments and reports
are on chain and anyone recounts them. Rules in detail: [GOVERNANCE_FIT.md](GOVERNANCE_FIT.md#zip-1016-in-small);
the demo round: `python -m tools club ccf`.

**1. Make the round's files** (no keys, no network):

```bash
ashyq newfund --name "Community grants Q1" --slug grants-q1 --preset grants --network main \
    --ufvk uview1... --birthday 3150000 --out funds/grants-q1
```

`--preset grants` gives a week of voting, a 20% quorum (`quorum_bps` 2000), milestones and a
conflict-of-interest field per proposal. Make the fund wallet yourself on an offline machine; publish only
its UFVK and birthday ([VIEWING_KEY.md of the example](../infra/examples/grant-round/VIEWING_KEY.md)).

**2. Run the watch-only server** with that folder ([Deploy with Docker](#deploy-with-docker)): the page shows
the round, every donation, vote and payment, and the live tally.

**3. Publish each proposal.** Move a draft into `proposals` of `fund.json` with its `deadline_height`,
`amount_zat`, `recipient`, `milestones` (adding up to the amount, each with an optional `due_height`),
`disclosure_*` and the `recipient_codes` the applicant declares as their own. The API then gives the
proposal's `anchor_memo`; send it from the fund wallet to its own address. That pins the text: any later
edit is flagged. On testnet, `python infra/live.py propose --draft 1 --hours 168` does both steps.

**4. Review window, quorum, majority.** The round's rule is `Zip1016Rule(quorum_zat, review_until)`: votes
mined at or below `review_until` do not count (`voted_before_review_end`), yes + no + abstain weight must
reach `quorum_zat` (absolute, in zatoshi of donations to the round), yes must beat no. At about 75 seconds a
block, 30 days of review is 34,560 blocks after the proposal is published.

**5. Veto.** The key holder sends `veto_memo(slug, proposal_id, sha256_of_reason)` from the fund wallet and
publishes the reason text: status `vetoed`, and a later payment under it is flagged and not counted.

**6. Pay in milestones, against reports.** Each tranche is
`spend_memo(slug, "invoice 7", proposal_id=1, milestone=1)`. Before paying milestone k+1 the fund pins the
recipient's report of milestone k with `report_memo(slug, 1, k, sha256_of_report)`; a payment without it is
`paid_without_report`, a missed `due_height` is `milestone_overdue`, a tranche over its amount
`over_milestone`.

**7. Recount and report every quarter**, from your own watch-only wallet:

```bash
ashyq-audit export --zecd --fund funds/grants-q1/fund.json --out q1.json
ashyq quarterly --from-export q1.json --from 3150000 --to 3260000 --zip1016 500000000:3184560 --out reports/q1
```

That writes `.md` and `.csv`: incoming, decisions, payouts, milestone reports, flags and the audit; the same
rows give the same bytes, so anyone with the UFVK reproduces them. In code, the same count:

```python
tallies = evaluate(proposals, rows, tip, zip1016={"grants-q1": Zip1016Rule(quorum_zat=500_000_000, review_until=3_184_560)})
books = verify(rows, ["grants-q1"], proposals, tip)       # books["ok"], books["checks"]
```

**What the program publishes:** the UFVK and birthday; `fund.json` (proposals with disclosures,
milestones, recipient codes); the rule's `quorum_zat` and `review_until`; veto reasons and milestone
reports (their hashes are on chain); the export file (it carries `rows_sha256`) and the quarterly report.
**What it keeps:** the fund wallet's seed and spending key (offline); the zecd RPC password and any
inference API key (server only). Voters keep their own vote-key seeds; the program never sees them.

**Today the ZIP 1016 rule is applied by the CLI and the library, not by the page.** The page, the bot and
`/api/proposals` count with the default rules (relative quorum, no review window), and the fund file has
no field for the rule yet. Publish the rule's parameters and treat the quarterly report as the result.

## c. A charity or a club

Goal: donations in, receipts out, all public through one viewing key; for a club, members vote on spends.
The ten-minute version: [ADOPT.md](ADOPT.md).

1. **Files:** `ashyq newfund --name "Paws of Almaty" --slug paws-almaty --preset simple --goal 5 --out funds/paws`
   (a charity, no voting) or `--preset club` (members vote with their dues, quorum 50%, 72 hours). Try the
   club cycle on demo data first: `python -m tools club demo`.
2. **Wallet:** make it yourself, publish the UFVK and birthday, never the seed.
3. **Server:** [Deploy with Docker](#deploy-with-docker) with `FUND_JSON`, `FUND_UFVK`, `FUND_BIRTHDAY` pointing
   at the folder, `CHAIN=zecd`, `--profile watch`; add `--profile bot` for Telegram.
4. **Donors** get a QR with a fresh donor code from the page or the bot; a printable poster:
   `python -m tools poster <slug> --url https://your.page`.
5. **Spend** from the fund wallet with a receipt memo: `AQ1|paws-almaty|OUT|invoice 12, 40 kg of food`
   (`spend_memo`); in a club, name the approved proposal (`proposal_id=`) and pay only after the result is
   final (deadline + 10 blocks), or the payment is flagged.
6. **Publish books every month:** `ashyq-audit report --zecd --month 2026-12 --out reports` (CSV, JSON,
   SHA256SUMS), and the auditor pack anyone rebuilds: `python -m tools export <slug> --format zip`.

**Minimal code surface:** none. Configuration files, a wallet you already use, and the Docker stack.

## Deploy with Docker

`infra/docker/` holds the app image (installs this package, runs `ashyq-api`), a compose file and an
example of its settings, `infra/docker/.env.example`, with no secret in it.

```bash
cp infra/docker/.env.example infra/docker/.env                                  # then edit; git-ignored
docker compose -f infra/docker/docker-compose.yml config                        # check: needs only the Docker CLI
docker compose -f infra/docker/docker-compose.yml up --build                    # app on CHAIN=mock (DEMO DATA)
docker compose -f infra/docker/docker-compose.yml --profile watch up --build    # + watch-only zecd; set CHAIN=zecd
docker compose -f infra/docker/docker-compose.yml --profile bot up --build      # + Telegram bot; set BOT_TOKEN
```

| Service | What | Holds |
|---|---|---|
| `app` | API and page on one port, `127.0.0.1:8000` by default (put a TLS reverse proxy in front and set `TRUSTED_PROXIES`) | the public fund files, a SQLite file in a volume; read-only root file system, no capabilities |
| `zecd-watch` (`--profile watch`) | a zecd wallet made on first start from the UFVK and birthday; RPC reachable only inside the compose network | the viewing key; no seed, cannot spend |
| `bot` (`--profile bot`) | the Telegram bot, talking to `app` | the bot token |

For mainnet, copy `infra/zecd/watch.mainnet.example.toml`, point `WATCH_CONFIG` at the copy, set
`ZCASH_NETWORK=mainnet`, and read [MAINNET.md](MAINNET.md) first. The image has not been built and run yet:
the compose file is checked by `docker compose config` and
the image by `tests/test_packaging_docker.py`; the base images are pinned by digest
(`tests/test_image_pins.py`). Without Docker: `python -m pip install -e ".[server]"`, then `ashyq-api`
with the same environment variables ([infra/README.md](../infra/README.md)).

## Not ready for production

Said plainly, so nobody finds out the hard way:

* **No fund has run on mainnet.** Donations, votes, anchors and spends ran on the public testnet and on
  regtest ([LIVE_RUN.md](LIVE_RUN.md)). The receive-only mainnet steps for paid reports are written
  ([MAINNET.md](MAINNET.md)) but no real ZEC has been received by this code, and the page still says
  "testnet" in its header.
* **No external security audit.** [SECURITY_REVIEW.md](SECURITY_REVIEW.md) is our own review. Do not hold
  amounts you could not lose until someone independent has read `core/`, `api/` and the memo spec.
* **One spending key.** The vote is a public mandate, not a lock: the key holder can pay against it, and the
  payment is flagged, not stopped. Shared custody with FROST is a design note, not code
  ([FUTURE_FROST.md](FUTURE_FROST.md)). The same key sends vetoes, so a ZIP 1016 veto here is one holder,
  not several organisations.
* **No ballot secrecy.** Votes are pseudonymous and public with their donor code and weight; a voter can
  prove how they voted, so nothing resists coercion. Weight is money given to the fund, not coins held;
  one person with several codes counts as several voters
  ([GOVERNANCE_FIT.md](GOVERNANCE_FIT.md#ballot-secrecy-eligibility-double-votes)).
* **Rules not in the app yet.** The ZIP 1016 rule (review window, absolute quorum, veto, reports) and
  `VoteRule` (self-vote exclusion, weight cap) work in the library and the CLI; the page, the bot and
  `/api/proposals` use the default rules.
* **Interfaces.** The HTTP API has no version prefix; the package is not on PyPI and its top-level names
  are generic. Rely on `core/api_public.py` and the memo spec, which are versioned.
* **Backends.** Only zecd has an adapter; zallet and a direct lightwalletd client are not built
  ([ARCHITECTURE.md](ARCHITECTURE.md#swapping-the-chain-backend)).
* **Wallets.** No wallet shows `AQ1` memos as donations or votes today; the Unstoppable and ZIP 321 pull
  requests above are open, not merged.
* **Receipts are self-reported.** The chain proves a payment and its memo, not what was bought.
