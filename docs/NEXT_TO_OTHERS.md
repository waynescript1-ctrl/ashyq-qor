# Ashyq Qor next to similar public projects

Where Ashyq Qor stands next to thirteen public Zcash projects that do fund governance, voting, charity
collections, escrow, treasury audit or paid AI over Overpay. Read from each project's README on its default branch
on 20 Dec 2026 (commit in the list at the end). **We did not run their code and did not re-check their txids on
chain**; every cell about another project is what its README says. Deeper pages for two of them:
[COMPARE_VOTEZ.md](COMPARE_VOTEZ.md), [COMPARE_ZBOND.md](COMPARE_ZBOND.md).

**How to read a cell.**

- **yes (link)**: the README (or, for us, a file in this repository) gives something a reader can check: a txid, a
  saved run, a command with its expected output.
- **claims, not verified**: the README says it works but gives no txid, record or run to check.
- **no**: the README does not claim it, or says it is not built.

## Fund governance, voting, charity and audit

| | **Ashyq Qor** | [VoteZ](https://github.com/EpocliptiX1/Zcash-Vote) | [ZSA Voting](https://github.com/solvetony/zsa-voting) | [Dauys](https://github.com/Natalidae/dauys-osi) | [QOR](https://github.com/mmoldabe-dev/QOR) | [ZBOND](https://github.com/c00lca75/zbond) | [ashyq-zcash](https://github.com/doni9977/ashyq-zcash) | [VEILCARE](https://github.com/zhanpi1991-hub/VELICARE) | [LedgerProof Z](https://github.com/makkentoshi/ledgerproof-z) |
|---|---|---|---|---|---|---|---|---|---|
| **Private donor** (no sender on chain) | yes: shielded donations, a donor is a code, not an address ([THREAT_MODEL.md](THREAT_MODEL.md#who-sees-what)) | n/a (voters, not donors) | n/a | n/a | no: each member has a deposit address and the fund shows who gave how much, by design | n/a (two parties of a deal) | yes: donation tx 8ecf527a… | claims, not verified (payment confirmation is operator-attested) | n/a |
| **Public books from a viewing key** | yes: the fund's viewing key is published; anyone recounts with the audit command or in the browser ([LIVE_ROUND.md](LIVE_ROUND.md)) | no (ballots are public, money is not in scope) | no | yes: ledger and ballot-box viewing keys published after the close (its docs/demo-polls.md) | no: history is for members | no: deals stay private to the two parties, by design | yes: UFVK on the page, donation and spend txids (6d389827… spend with memo) | no: a hash-chained audit log, not a viewing key | yes: the auditor reads a viewing-key wallet; real testnet wallet in its examples/testnet |
| **Members or donors vote** | yes: donor vote weighted by confirmed donations, live quarterly round, 11 txs, AUDIT PASS 14/14 ([LIVE_ROUND.md](LIVE_ROUND.md)) | yes: weighted by a snapshot balance; saved testnet runs (YES 7 / NO 5; YES 2 / NO 2) | yes: ZSA-token weighted; demo token MULTI on the ZSA testnet | yes: one vote per apartment; real testnet polls listed in its docs/demo-polls.md | claims, not verified (vote then sign; txids "in the signing document", not in the README) | no (an appeal vote is built and tested, not run live) | no | no | no |
| **The vote moves or binds money** | yes: a payout must name an approved, final proposal and milestone, or it is flagged and not counted ([LIVE_ROUND.md](LIVE_ROUND.md)) | no | no | no (a decision record, no payout) | claims, not verified (an approved proposal is signed as a transfer) | n/a | no | no | no |
| **Ballot unlinkable to the voter** | yes, two optional modes: blind-signed tokens in shielded memos, live on testnet ([ANON_VOTE.md](ANON_VOTE.md#the-live-rounds-on-testnet-20-dec-2026)); choices sealed by commit-reveal until the deadline ([LIVE_RUN_4.md](LIVE_RUN_4.md)). The default vote is pseudonymous | yes: a ZK membership proof (Path A), encrypted shares (Path B) | no (a signed vote with a balance proof; anonymity not claimed) | yes: blind-signed passes, a ballot box nobody reads until the close | no | n/a | n/a | no | n/a |
| **ZK proof in the ballot** | **no**: hashes and blind RSA signatures, no zero-knowledge circuit | **yes: Groth16 in the browser, and Halo2 on real testnet notes with a 3-of-5 threshold tally. Ahead of us** | **yes: Halo2 historical ZSA balance proof. Ahead of us** | no (blind RSA, like our anonymous mode) | no | n/a | no | no (SD-JWT selective disclosure, "not zero-knowledge") | no |
| **FROST or threshold spend on chain** | yes: two spends signed 2 of 3 by FROST, txids bc032ad9… and 3766a1d6… ([FROST.md](FROST.md#on-chain-spend-2-of-3-frost-signs-the-transaction)). The fund's own wallet still signs with one key | no (a threshold key for decrypting the tally, not for spending) | no | no | claims, not verified: members' browsers make the key and sign on their own devices. **If verified, ahead of us: our three seats ran on one machine** | **yes: FROST 2-of-3 safe, five deals on testnet, refund tx 59a99f33…; each party signs on its own device. Ahead of us** | no (one wallet) | no | n/a |
| **Escrow with an arbiter** | yes: a milestone in a 2-of-3 safe, arbiter drawn from a block hash named in advance, txs 096d93d6… and a1ba5f2e… ([ESCROW.md](ESCROW.md)) | no | no | no | no | **yes, and more: sealed arbiter seat, stakes, appeals, a live web app ([COMPARE_ZBOND.md](COMPARE_ZBOND.md)). Ahead of us** | no | no | no |
| **Checks a treasurer's report line by line** | yes: `report-check` matches a CSV, Markdown or JSON report against every outgoing payment; a padded report against the 9 testnet payouts gets 1 AMOUNT DIFFERS, 1 NOT ON CHAIN, 1 UNREPORTED SPEND ([REPORT_CHECK.md](REPORT_CHECK.md)) | no | no | no | no | no | no | no | **yes: CSV report against outgoing payments, hidden 0.015 TAZ caught on a real testnet wallet, 20 tricks and 600 random treasuries in its evals, more than our tests** |
| **Mainnet** | yes: four paid-report sales, three written by a model via Overpay, txs [5161a2d6…](https://cipherscan.app/tx/5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a), [1bbac18f…](https://cipherscan.app/tx/1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620), [c9ec1c0e…](https://cipherscan.app/tx/c9ec1c0ed871300e9a76a8de12054dd0f3b5a9bd9549ab945ef72371821de8f4) and [7d34a476…](https://cipherscan.app/tx/7d34a476ca78139e7a3810b643d7a10917b6f43fcea774baf423eccaea2f7682) ([MAINNET.md](MAINNET.md)); no fund on mainnet yet | no (testnet) | no (ZSA is not on mainnet) | no | no | no: the wallet works on mainnet, "no mainnet deal has run live yet" | no | no | no |
| **Hosted app a stranger can use** | no: the site is a static replay of recorded testnet data; the live service runs on the author's machine | no (local) | no (local + browser extension) | no (local) | no (Docker, local) | **yes: zbond.cc on testnet. Ahead of us** | no (local) | no (local) | no (local, by design) |
| **Tests** | yes: <!--n:tests_passed-->2563<!--/n--> pytest tests, PASS/FAIL per line | yes: 24 | yes: 12 + 3 + 3 + 3, and 3 browser end-to-end | yes: 14 | claims, not verified (count not given) | yes: many Rust suites plus browser walks, total not given | claims, not verified (count not given; runs in CI) | yes: 16 pytest + Vitest | yes: evals (20 tricks, 600 random treasuries) + pytest |
| **kk / ru / en** | yes: page and bot texts in all three (web/i18n.js), [#/no-crypto](https://ashyq-qor.pages.dev/#/no-crypto) | no (en) | no (en) | **yes: RU / KZ / EN** | no (en; amounts in tenge) | no (en) | no (README in ru) | no (en) | no (en) |

## Paid AI over Overpay

| | **Ashyq Qor** | [zatrun](https://github.com/i-oeng/zatrun) | [ZecDesk](https://github.com/duesenbek/zecdesk) | [ShieldAI](https://github.com/adosjan/ShieldAI) | [Veilbrief](https://github.com/peri-ml/veilbrief) | [Qalyp Proof](https://github.com/gennadiy0041/zcash-build-weekend-kz) |
|---|---|---|---|---|---|---|
| **What it sells** | a plain-words report on a fund's audit, fact-checked against the audit's numbers | model inference from GPU owners or Overpay, per job | private document review behind HTTP 402 | contract review | a brief of a document redacted in the browser | sealed bidding rounds, plus an AI review of a request for proposals |
| **ZEC in, Overpay inference out, live** | yes: first mainnet sale tx 5161a2d6…, report delivered 15 s later for 0.4466 cents of AI; sales 3 and 4 (c9ec1c0e…, 7d34a476…) also model via Overpay, 0.4852 and 0.2887 cents ([OVERPAY.md](OVERPAY.md)) | yes: testnet job tx 5636a2cf…, Overpay charged about $0.00002 | claims, not verified: an Overpay order id with $0.01 cost, no Zcash txid | no (no live run in the README) | no: the payment was detected (tx 70b6ee29…), Overpay rejected the inference (outage) | claims, not verified ("a recorded real answer", in its docs, not read here) |
| **Mainnet payment** | yes: four sales, 0.004 ZEC in, 1.22 cents of AI ([MAINNET.md](MAINNET.md#the-books-after-4-sales)) | no | no | no | no ("not tested") | no |
| **Agent pays by itself (HTTP 402 / MCP)** | yes: 402 + MCP tools, pinned address, cap, no double pay; tx c21c12e0…, 402 to 200 in 60 s ([AGENT_402.md](AGENT_402.md)) | **yes, and more: an agent market over MCP with several providers, the cheapest under a price cap, prepaid credit (jobs in about 2 s), many testnet txids. Ahead of us** | claims, not verified (buyer agent shown with a simulate flag; no txid) | no | no | no |
| **When Overpay is down** | yes: 5 models in turn, then the checked template; the second mainnet sale was delivered that way ([runs/overpay-outage-2026-12-20.txt](runs/overpay-outage-2026-12-20.txt)) | yes: retry after a model failure (tests) | no | no (one order, no automatic retry) | yes: 4 recorded rejected attempts, alternating models; no delivery | claims, not verified (a fallback model setting) |
| **Earned ZEC reloads Overpay credits** | partly: order and ZIP 321 link are automatic, a person signs on mainnet ([ADOPTER_VALUE.md](ADOPTER_VALUE.md#a-fund-in-kazakhstan-monthly-cost-in-tenge)) | no (its README: testnet earnings cannot pay the Overpay bill) | **claims, not verified: an automatic treasury reload with daily caps, tested against a mocked wallet. Further than ours if it runs** | no | no (design only) | no |
| **Revenue next to AI cost** | yes: public books per order, 0.50 cents of AI on average ([runs/unit-economics-2026-12-20.txt](runs/unit-economics-2026-12-20.txt), [#/books](https://ashyq-qor.pages.dev/#/books)) | yes: 6 jobs sold for 0.0009 TAZ against $0.00011 of Overpay credit | claims, not verified ($0.25 price against $0.01 cost) | claims, not verified (cost shown per report) | claims, not verified (costs "author-reported, no committed log") | claims, not verified (an earnings command) |
| **Hosted app** | no (static replay; the paid service runs on the author's machine) | no | no | no | no | **yes: a public testnet server. Ahead of us** |
| **Tests** | yes: <!--n:tests_passed-->2563<!--/n--> | yes: 20 | yes: 6 | claims, not verified (count not given) | yes: 14 Python modules + 1 JS file | **yes: about 260, plus 2 browser and 3 live** |
| **kk / ru / en** | yes | no (en; models answer in Kazakh) | no | no | no | no |

## Where we lead

- **Money follows the vote, and anyone recounts it.** No other project here ties a donor vote to the spends of the
  same fund and recounts both from one viewing key; the voting projects (VoteZ, ZSA Voting, Dauys) decide, and stop
  there. Seven testnet live runs and a quarterly round, with txids.
- **Mainnet.** Ours is the only project in both tables with a mainnet payment that delivered a product: four sales, three written by a model via Overpay (sales 3 and 4 bought by the project owner).
  Our txid check: <!--n:txids_onchain-->184 of 184 found on chain (180 testnet, 4 mainnet)<!--/n--> ([runs/txids-2026-12-20.txt](runs/txids-2026-12-20.txt)).
- **Overpay outage handled end to end.** Veilbrief recorded the same outage and could not deliver; we delivered a
  paid mainnet order during it, with the rejections recorded.
- **Breadth in one fund.** Pseudonymous, sealed and blind-signed votes, FROST spends, escrow with a drawn arbiter,
  paid reports bought by people and by an agent, in kk / ru / en, with the largest stated test count here.

## Where we trail

- **Ballot cryptography.** VoteZ (Groth16 and Halo2, a 3-of-5 threshold tally) and ZSA Voting (Halo2 balance
  proofs) have zero-knowledge proofs; we have none. Our anonymous mode uses blind RSA, as Dauys does.
- **Real multi-party custody.** ZBOND and QOR (by its README) have each party sign on its own device in an app; our
  FROST seats and our escrow ran on one machine, and the fund's own wallet signs with one key.
- **A product strangers can use today.** ZBOND (zbond.cc) and Qalyp Proof have hosted apps; ours is a static
  replay plus a service on the author's machine.
- **Agent market.** zatrun lets an agent pick among providers, under a price cap, and run jobs in about 2 s on
  prepaid credit; our agent buys one kind of report from one seller.
- **Report reconciliation (now done).** LedgerProof Z checks a treasurer's free-form report against every outgoing
  payment and catches the hidden one. We now do too: `python -m tools report-check REPORT` reads a CSV, Markdown or
  JSON report and gives each line MATCHED, AMOUNT DIFFERS, NOT ON CHAIN, DUPLICATE CLAIM or UNREPORTED SPEND against
  the fund's 9 real testnet payouts; a padded report is caught with one of each of the first three verdicts and the
  hidden payment ([REPORT_CHECK.md](REPORT_CHECK.md)). Their eval set (20 tricks, 600 random treasuries) is larger
  than our tests.
- **Self-funding.** ZecDesk claims an automatic reload of Overpay credits from earned ZEC; ours stops at a link a
  person signs on mainnet.

## Sources

READMEs at these commits (20 Dec 2026): VoteZ `06af495`, ZSA Voting `7d76247`, Dauys `ac824da`, QOR `f805fc3`,
ZBOND `aefd030`, ashyq-zcash `f122b50`, VEILCARE `6c48f61`, LedgerProof Z `e3741d4`, zatrun `5fed696`,
ZecDesk `7b52a3f`, ShieldAI `aa97d19`, Veilbrief `9aa3a37`, Qalyp Proof `f51e2f0`. A README can be wrong or
change after this date; open the project to check.
