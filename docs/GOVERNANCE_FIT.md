# Governance and coordination: what exists, what does not

How the governance ideas for Zcash voting map onto this repository. "Not yet" means not built.

| Idea | What we have |
|---|---|
| Voting UI in Kazakh and Russian | The page and the bot in kk / ru / en ([web/i18n.js](../web/i18n.js), [bot/texts.py](../bot/texts.py)); `python -m tools i18n` checks every key exists in all three |
| Comparing proposals and spending | Page `#/c/<slug>/compare`: proposals side by side (amount, yes / no weight, turnout, disclosure, milestones spent against approved, flagged payments) and spending over time; works on the demo and the run-2 replay ([CLUB_VOTING.md](CLUB_VOTING.md#compare-page)) |
| Independent results dashboard | `python -m core.governance proposals.json` recounts every tally from your own watch-only wallet; `python -m tools verify` and the auditor pack checked in the browser ([VERIFY_IN_BROWSER.md](VERIFY_IN_BROWSER.md), [INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)) |
| Grant milestones and expenditure | Proposal `milestones` (tranches adding up to the amount); a spend memo `AQ1\|slug\|OUT\|P<id>\|M<n>\|receipt` is counted per milestone, flags `over_milestone`, `unknown_milestone` ([core/governance.py](../core/governance.py), [tests/unit/test_governance_milestones.py](../tests/unit/test_governance_milestones.py)). `infra/live.py spend` does not take a milestone yet: build the memo with `spend_memo(..., milestone=n)` |
| Membership voting for local communities | Partly: members are the donors of one campaign (a donor code with a counted donation). Weight is money, not one member one vote; with equal dues it is one member one vote (`python -m tools club demo`, demo data) |
| Participatory budgeting | Partly: donors approve or reject each proposal; `python -m tools club budget` (demo data) funds approved proposals from the top by yes weight until one budget runs out, with a fixed tie rule. The split is computed by the tool, not enforced on chain |
| Conflict-of-interest disclosure | Proposal `disclosure_kk/ru/en`, shown on the card in kk / ru / en ("none declared" when empty), part of the anchored digest, so a silent edit shows as `anchor_mismatch` (same test file) |
| Self-dealing (forum thread "Does Coinholder Voting enable self-dealing?") | Partly: proposal `recipient_codes`, the donor codes the recipient declares as their own, pinned in the anchored digest; their votes are flagged `self_vote` and summed apart, and the campaign rule `exclude_self_votes` keeps them out ([below](#self-dealing-large-holders-check-my-vote)). Undeclared codes cannot be detected |
| Large holders | Partly: campaign rule `weight_cap_zat`, the most weight one donor code gives. It caps a code, not a person |
| "Did my vote count?" | `python -m tools myvote CODE --campaign SLUG` and the panel "Check my vote" on the campaign page: donations, each vote's key level, counted or not and why. Only the public donor code, never the vote-key seed |
| Treasury coordination with FROST | Not yet. Spends are checked against approved, final proposals (`not_approved`, `before_deadline`, `before_finality`, `over_amount`), but one spending key signs; the FROST plan is in [FUTURE_FROST.md](FUTURE_FROST.md) |

## The four starter steps (Student Club Voting)

1. **Create a proposal.** Add a draft (title in kk / ru / en, amount, recipient, optional `quorum_bps`, `disclosure_*`, `milestones`) to the fund file, then `python infra/live.py propose --draft 1`: it sets the deadline height and pins the text hash on chain (`AQ1|slug|PROP|P1|<sha256>`). Offline: `python -m tools demo` has P1 to P3.
2. **Check eligibility.** The page `#/c/<slug>/vote/<id>` asks for the vote key, derives the donor code in the browser and asks `POST /api/voting` for its weight per campaign; zero weight means "cannot vote here".
3. **Collect votes.** The page turns the vote into a ZIP-321 QR (0.0001 ZEC with the vote memo); from a wallet script: `python infra/live.py vote --donor A --proposal 1 --choice yes`.
4. **Tally.** The page shows it live; anyone recounts it with `python -m core.governance proposals.json` against their own import of the fund's viewing key (`--mock` for the demo chain), or `python -m tools verify`.

## ZIP 1016 in small

Zcash's Coinholder-Controlled Fund (ZIP 1016) runs grant rounds every quarter: a proposal is public for 30 days before voting, a vote needs an absolute quorum (420,000 ZEC on mainnet) and a simple majority, the Key-Holder Organizations can veto, and a missed milestone can trigger a new vote; ZIP 1014 asks grant recipients to report every quarter. The same rules, on one fund's memos, behind one optional campaign rule `zip1016`: a campaign without it is tallied exactly as before (VETO and RPT memos and due heights change nothing; the run-2 audit still gives `PASS: 8/8 checks`):

| ZIP rule | Our rule | Where tested | What is different or not done |
|---|---|---|---|
| Quarterly rounds | `python -m tools club ccf` runs one round (DEMO DATA): four proposals, one deadline | [tests/test_quarterly.py](../tests/test_quarterly.py) | A round is a set of proposals with the same deadline; nothing schedules the next quarter |
| 30-day public review before voting | Campaign rule `zip1016` with `review_until`: a vote mined at or below it is `voted_before_review_end`, not counted, and flags the proposal | [tests/test_zip1016_rules.py](../tests/test_zip1016_rules.py) `::test_votes_in_the_review_window_do_not_count` | The window is in blocks (8 in the demo), one per campaign, not per proposal |
| Absolute quorum, 420,000 ZEC on mainnet | `Zip1016Rule(quorum_zat=...)`: yes + no + abstain weight must reach it, else `no_quorum`; replaces `quorum_bps` | `::test_absolute_quorum_and_simple_majority` | Weight is a donor code's donations to the campaign, not ZEC held; the demo quorum is 0.08 ZEC |
| Simple majority | Yes weight above no weight (a tie is rejected); `abstain` counts only toward the quorum | same test | Without this rule or `VoteRule(abstain=True)` an abstain memo is not a vote (as before); the page and the bot offer only yes / no |
| Key-Holder Organizations can veto | The fund sends `AQ1\|slug\|VETO\|P<n>\|<sha256 of the reason>` (outgoing, visible with the viewing key): status `vetoed`; a spend mined after it is flagged `vetoed` and not counted | `::test_veto_from_the_fund_blocks_the_proposal_and_later_spends`, `::test_veto_only_counts_when_the_fund_sends_it` | One spending key vetoes, not several organizations (FROST plan: [FUTURE_FROST.md](FUTURE_FROST.md)); the reason text is published elsewhere, only its hash is on chain |
| Milestones; a missed one can trigger a new vote | Milestone `due_height` inside the anchored text; the fund pins the recipient's report with `AQ1\|slug\|RPT\|P<n>\|M<k>\|<sha256 of the report>`. A spend for M(k+1) before a block with the report of Mk is `paid_without_report` (not counted); no report by the due height is `milestone_overdue` | `::test_payment_before_the_report_is_flagged`, `::test_missing_report_after_the_due_height_is_overdue` | The new vote is a new proposal, by hand; the report's content is not checked, only that its hash was pinned in time |
| ZIP 1014: report every quarter | `python -m tools quarterly --from H --to H`: incoming, decisions, payouts, milestone reports, flags and the audit, as `.md` and `.csv`; the same rows give the same bytes | [tests/test_quarterly.py](../tests/test_quarterly.py) | Written by anyone with the viewing key, not by the recipient |

Not done yet: the app (`/api/proposals`), the page, the bot and `python -m core.audit` use the default rules, and the page has no labels for the rule's statuses and flags (`ZIP1016_ONLY` in `core/governance.py`). The `zip1016` rule is passed to `core.governance.tally_all(..., rules={slug: Zip1016Rule(...)})` explicitly, as `tools/club.py` and `tools/quarterly.py` do. VETO and RPT rows are fees the fund pays itself; the app's sync does not assign them to a campaign, so they count in the fund's spent total, not the campaign's.

## Self-dealing, large holders, check my vote

Two optional rules per campaign, `core.governance.VoteRule`, passed as `tally_all(..., vote_rules={slug: VoteRule(...)})`. A campaign without one, and a proposal without `recipient_codes`, is tallied exactly as before: the run-2 tally and the demo tally keep the same bytes (`tests/test_selfvote.py`), and the run-2 audit still gives `PASS: 8/8 checks`.

| Pain point | Our rule | Where tested | Limit |
|---|---|---|---|
| A recipient votes for their own grant | Proposal `recipient_codes` (declared by the recipient, inside the anchored digest). Their votes carry `self_vote` and the tally adds `self_votes` (yes, no, voters) shown apart on the card; with `VoteRule(exclude_self_votes=True)` they get the status `self_vote`, do not count, and their weight leaves the eligible weight | [tests/test_selfvote.py](../tests/test_selfvote.py) | Codes are pseudonymous: a code the recipient does not declare looks like any donor's. The rule makes a declared conflict visible and enforceable, not an undeclared one |
| One large holder decides | `VoteRule(weight_cap_zat=N)`: one code gives at most N zatoshi of weight; the vote row keeps `capped_from_zat`; the eligible weight and a `quorum_bps` quorum use the capped weights | [tests/test_weightcap.py](../tests/test_weightcap.py) | It limits one code, not one person: donating through several codes gets around it (`::test_known_limit_splitting_donations_across_codes_bypasses_the_cap`) |
| A donor cannot tell whether their vote counted | `python -m tools myvote CODE --campaign SLUG` (demo chain, or `--from-export FILE`; `--exclude-self-votes`, `--weight-cap-zat N`) and the panel "Check my vote" on the campaign page: donations, each vote's proposal and key level, counted or not, and why not (`replaced`, `pending`, `late`, `stale_key`, `bad_key`, `no_weight`, `voted_before_review_end`, `self_vote`, `capped`) | [tests/test_myvote.py](../tests/test_myvote.py) | Takes only the donor code, which is already public in every memo; a pasted vote key is refused. The page computes the answer in the browser from what it already shows |

Not done yet: like `zip1016`, the app (`/api/proposals`), the bot and `python -m core.audit` use the default rules, and the fund file has no field for a campaign's `VoteRule`. `recipient_codes` is read wherever proposals are loaded with `core.governance.load_proposal` (audit exports, proposals files), not yet from the app's store.

## For, against, abstain; conflicts; delegation

ZCG votes are for / against / abstain, members with a conflict step aside, and coinholders may hand their vote to someone they trust. Each is an optional rule; a campaign without it is tallied exactly as before (run-2 and demo tally bytes unchanged, `tests/test_selfvote.py`; run-2 audit `PASS: 8/8 checks`).

| Item | Our rule | Where tested | Status and limits |
|---|---|---|---|
| For / against / abstain | `yes` is "for", `no` is "against"; readers also take the words `for` and `against` (senders keep writing `yes` / `no`, so older readers see the same votes). `VoteRule(abstain=True)`: an abstain vote is counted and shown (`abstain_zat`, `abstain_voters`), never toward the majority (approved = for > against, a tie is rejected); the quorum is for + against, plus abstain with `abstain_in_quorum=True`. The tally card shows the abstain line, the vote list says "abstain", `python -m tools quarterly --abstain [--abstain-in-quorum]` and `python -m tools myvote --abstain` apply it | [tests/test_governance_choices.py](../tests/test_governance_choices.py), vectors `memo-vote-choice*` in [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md) | Done in the tally, the report and the CLI. The page's vote button and the bot still offer only yes / no, and the app does not pass a `VoteRule` yet, so on the live page abstain stays "no vote" |

## Ballot secrecy, eligibility, double votes

A shielded payment alone gives none of these. What this design gives, and what it does not:

- **Who sees a vote.** Everyone. A vote is a memo `AQ1|slug|VOTE|P<id>|<donor code>|<yes/no>|<level>.<key>` to the fund, and the fund publishes its viewing key, so every holder of that key (in practice any auditor or visitor) reads each vote with its donor code and weight. The page shows the code cut to 4 characters; `/api/proposals` returns it in full. Votes are **pseudonymous, not secret**.
- **Donor identity.** Hidden from the public and from the fund: a shielded payment does not show the sender's address, so only the donor code links votes to donations ([PRIVACY.md](../PRIVACY.md)). A donor who tells the bot their code (`/mycode`) links it to a Telegram chat for the bot operator.
- **Eligibility.** A donor code with a confirmed donation to the proposal's campaign mined at or below the deadline, and a vote key that hashes forward to that code ([core/votekey.py](../core/votekey.py)). Codes that never received a donation are rejected as `no_weight`. Votes and spends give no weight.
- **Weight.** The sum of the code's donations to that campaign up to the deadline, in zatoshi. This is rule by money: whoever gives more weighs more.
- **Double votes.** One counted vote per donor code per proposal: in chain order (height, then txid) the last counted vote wins and earlier ones become `replaced` (`tests/unit/test_governance.py::test_demo_tallies`). A copied or replayed key must use a higher level than any key already seen for that code, otherwise `stale_key` (`::test_copied_key_is_ignored`). One person with several codes gains no weight (weight is money), but does count as several voters.
- **Coercion.** No resistance: the voter holds the key and the vote is public, so they can prove how they voted. Changing the vote before the deadline does not help against someone who checks after it.
- **The operator.** Sees every vote like everyone else, plus when each donor code was requested. It cannot forge a vote (no key) or change a proposal's anchored text unnoticed, but with the spending key it can pay against the result; such spends are flagged and not counted.

## Other Zcash voting work

- **valargroup/vote-sdk** is a Cosmos SDK chain for coinholder voting: Halo2 proofs of note ownership, ElGamal-encrypted ballots added up homomorphically, threshold decryption by validators, and nullifiers against double voting. It gives ballot secrecy and private eligibility, which we do not; we found no separate tally-auditor repository and judge it only from its README.
- **zcash-agora** (nikkolasg) counts people: one passport, one anonymous ballot via ZKPassport, ballots sealed until the close by a drand time-lock, and a public log anyone recounts. Its polls are advisory, a companion to coinholder polls.
- **Ashyq Qor** is smaller and different in scope: one fund's donors decide that fund's spending, on plain Zcash memos with no new chain and no zero-knowledge circuit. Its strength is the link from vote to payment (anchored text, flagged spends, milestones) that anyone with the viewing key recounts; its weakness is public, money-weighted votes.
