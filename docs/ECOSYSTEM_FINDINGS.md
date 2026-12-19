# What we found while building on Zcash, and what we did about it

Ashyq Qor is a public fund that shows its books through a published viewing key. Building it
meant using testnet infrastructure, wallets and ZIP-321 links the way a real donor would. This
page lists what we ran into that affects other builders and real users, with the evidence, what
we did in this repository, and what is still open.

The ledger of everything our five tools found in wallets, libraries and specs, with before and after, is
[FINDINGS.md](FINDINGS.md); this page keeps the notes from building the fund itself.

Every claim below links to the source we read or the command we ran. Where we could not check
something, we say so. Dates are December 2026.

| # | Finding | Who it affects | Status |
|---|---|---|---|
| 1 | Unstoppable Wallet (Android) drops the `memo` of a ZIP-321 payment link, and ignores `req-` parameters | Anyone paying a memo-carrying link with Unstoppable | Fixed on our side (warnings, wallet list); fix for Unstoppable in upstream PR [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080), open (row U5 of [FINDINGS.md](FINDINGS.md)) |
| 2 | Wallet ZIP-321 parsers disagree on edge cases (empty values, unknown parameters, new address prefixes) | Anyone generating payment links | Fixed in this repository (we emit only what every parser accepts); not reported upstream |
| 3 | zecd's guidance treats a UFVK as a secret; a public fund has to publish one | Funds, charities, DAOs that want auditable books | Documented trade-off ("cost of transparency"); proposal in the draft ZIP |
| 4 | No shared format for auditable fund memos (donation, vote, proposal anchor, spend) | Wallets, explorers, auditors | Proposal: [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md) (draft, not submitted) |
| 5 | The fauzec.com testnet faucet confirmed a claim on a chain the public testnet servers do not follow | Testnet developers | Documented with txid and heights; not yet reported to the operator |
| 6 | Only one public testnet light server answered | Testnet developers | Documented; regtest stack as fallback |
| 7 | Testnet blocks come about every 23 s, not the 75 s target | Anything that turns hours into block heights on testnet | Fixed in this repository (measured block time) |
| 8 | zecd 0.10.x builds transactions NU8 testnet nodes reject | zecd users on testnet | Documented; we pin 0.11.0-rc1 by digest |
| 9 | Self-transfers carry meaningful memos and fees, and are easy to drop | Anyone building a ledger from a wallet's history | Fixed in this repository |
| 10 | Invalid UTF-8 in memos: ZIP 302 says report an error; we keep the row | Auditors comparing implementations | Known deviation in this repository, listed as an open question in the draft ZIP |

Security-sensitive issues in third-party software are not described on this page. If we find
one, we report it privately to the maintainers and list it here only as "reported privately"
once that is appropriate. At the time of writing there is no such item.

---

## 1. Unstoppable Wallet (Android) drops the ZIP-321 memo

**Evidence.** Read in `horizontalsystems/unstoppable-wallet-android`, branch `develop`, commit
`cceb960` (2026-12-16, still the head of `develop` when this page was written):

- `walletkit/src/main/java/io/horizontalsystems/walletkit/entities/AddressUri.kt`, lines 60-68:
  the recognised parameters are `amount`, `value`, `tx_amount`, `tx_description`, `label`,
  `message`, `blockchain_uid`, `token_uid`. There is no `memo`.
- Same file, lines 40-41: the `memo` property reads `tx_description` (a Monero parameter).
- `walletkit/src/main/java/io/horizontalsystems/walletkit/core/utils/AddressUriParser.kt`,
  around line 101: query keys that do not match one of those fields are skipped silently. There
  is no base64url decoding and no check for `req-` parameters.
- `walletkit/src/main/java/io/horizontalsystems/walletkit/modules/main/MainViewModel.kt`,
  lines 572-577: a `zcash:` deep link opens the send screen with address and amount only; no
  memo is passed, whatever the URI holds.
- `walletkit-chain-zcash/.../core/adapters/zcash/ZcashAdapter.kt`, line 98:
  `private val network: ZcashNetwork = ZcashNetwork.Mainnet`. The Android app cannot be pointed
  at testnet, so a testnet link cannot be tried in it at all.
- A search of the repository's issues for `zip321` returned nothing (GitHub search API,
  2026-12-17).

ZIP 321 ([spec](https://zips.z.cash/zip-0321)) defines `memo` as base64url without padding and
says: "If a parser does not recognize any variables which are prefixed with `req-`, it MUST
consider the entire URI invalid." Dropping an unrecognised plain parameter is allowed by the
letter of the spec ("SHOULD be ignored"), but `memo` is a parameter the spec defines.

**Impact on real users.** A donor scans a payment QR, sees the right address and amount, and
pays. The memo that tells the recipient what the payment is for (an order number, an invoice, a
donor code) is gone, and nothing on screen says so. For a merchant the payment cannot be matched
to an order; for a public fund the donation cannot be matched to a donor code, so it carries no
vote weight and the donor cannot find it later. The `req-` gap means a link that depends on a
feature the wallet does not know is paid anyway instead of being refused.

The iOS app (`master`, spot-checked) has a `memo` field in `AddressUri.swift`, but we did not
find base64url decoding in its parser, so the memo may appear as raw base64 text. We have not
checked this on a device.

**What we did.**
- Our links stay within what the memo-aware parsers accept (finding 2), and the page names
  wallets whose link parsers read the memo (Zingo, Zodl) instead of a generic "any Zcash
  wallet". We have not yet scanned our QR on a phone with each of them.
- The page shows the memo as text next to the QR with a copy button, so a donor whose wallet
  drops it can paste it by hand.
- A donation without a valid memo is not lost: it appears in the ledger as `other` with its real
  amount (`core/sync.py`), so the books still balance.

**Proposal for Unstoppable.** A small, self-contained change to `AddressUri.kt` and
`AddressUriParser.kt`: add a `memo` field for the `zcash` scheme, decode it as base64url without
padding (reject `+`, `/`, `=` and more than 512 bytes, as ZIP 321 requires), reject unknown
`req-` parameters, refuse `address.1=` style multi-recipient links explicitly rather than paying
the first recipient, and pass the memo through the deep-link path in `MainViewModel.kt`. Unit
tests in plain JUnit with the ZIP 321 examples and one of our `AQ1|...` memos (the same vector
our `core/zip321.py` tests use). **Status: submitted as upstream PR
[#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080) on 19 Dec, open.**

## 2. Wallet ZIP-321 parsers disagree on edge cases

**Evidence.** Sources read on 2026-12-17 (full table in
[infra/README.md](../infra/README.md#wallet-qr-compatibility-zip-321)):

- Zodl (Zashi) Android's Kotlin pre-check refuses `label=` with an empty value, which the ZIP 321
  grammar allows (`Zip321ParseUriValidationUseCase.kt`, org.zecdev.zip321 `ParserContext.kt`).
- Zingo mobile and Zingo PC accept only the five common parameter names and refuse a URI with any
  other parameter, while ZIP 321 says unrecognised parameters without `req-` "SHOULD be ignored"
  (`app/uris/parseZcashURI.ts`, `src/utils/uris.ts`). Zingo PC reads the amount with
  `parseFloat`, which accepts forms the ZIP grammar rejects.
- Zodl's URI pre-checks (Kotlin and Swift) know the `utest`, `ztestsapling`, `tm`, `t2`,
  `textest` prefixes only; librustzcash's `zcash_address` accepts the ZIP 316 revision 2
  `zutest`/`tutest` prefixes since 0.14.
- Zodl (3.22.0 Android / 3.7.2 iOS) and Zingo mobile take one recipient per link.

**Impact.** The same valid ZIP 321 link works in one wallet and fails in another, and the
failure is often a generic "invalid address" message. A developer who tests with one wallet
ships links that some donors cannot pay.

**What we did (fixed in this repository).** `core/zip321.py` emits only the intersection every
parser we read accepts: one recipient, lower-case parameter names, canonical amount, unpadded
base64url memo, no empty values (an empty `label=` used to be emitted; fixed, test
`tests/unit/test_zip321.py::test_empty_label_and_message_are_left_out`).
`core.zip321.wallet_compat_issues(uri)` lists what a wallet would refuse, and `infra/live.py`
refuses to pay a testnet link with any issue. Fund addresses stay on the `utest1...` encoding
until wallet pre-checks know the revision 2 prefixes.

**Status.** Our side fixed. Not reported to the wallets yet; the stricter-than-spec behaviour is
a design choice in some of them, so an issue would ask rather than claim a bug.

## 3. "Treat the UFVK as a secret" and public funds

**Evidence.** The zecd watch-only guide ([zecd.org](https://zecd.org/guide/watch-only.html))
says of the UFVK: "It cannot spend, but treat it as a privacy secret", "There is no way to revoke
a leaked UFVK short of moving all funds to a new seed", and that a watch-only data directory still
needs protection because "it contains the decrypted history". All three statements are correct.

**Impact.** For a personal or business wallet this is the right advice. For a fund that wants
anyone to check its books, publishing the full viewing key is the point: an incoming-only key
would hide every spend. Today a fund that follows the tooling's guidance cannot be audited, and a
fund that publishes its key finds no guidance on how to do it safely.

**What we did.** We publish the UFVK on purpose and say what it costs, in the README section
"The cost of transparency" and in [THREAT_MODEL.md](THREAT_MODEL.md): the key is permanent and
cannot be revoked; it shows all past and future activity of that account; use a dedicated
account that has never held anything private; the watch-only data directory holds the decrypted
history; the light server learns the watch-only wallet's IP and timing. Donor privacy does not
depend on the key staying secret: memos carry a random per-request code, never a name, and the
note field on the donation form says that everyone can read it and asks donors not to write
their name.

**Proposal.** Wallet and node documentation could add one paragraph for this case: "publishing a
viewing key on purpose" (dedicated account, birthday height next to the key, UFVK rather than
UIVK if spends must be visible, the key cannot be withdrawn later). The draft ZIP's privacy
section is written so it could serve as that text. **Status: proposal.**

## 4. No shared format for auditable fund memos

**Evidence.** ZIP 302 defines how a memo field is encoded (text, "no memo", arbitrary data), and
ZIP 321 how a memo travels in a link. Neither says what a memo means. Funds that publish a
viewing key today (ECC's "a charity may publish their viewing key" idea, earlier community
donation pages, memo scanners) each invent their own text, or use none.

**Impact.** An explorer or wallet cannot show "donation to campaign X" or "spend under proposal
3"; an auditor needs custom code per fund; a donor cannot check a vote with a tool the fund did
not write.

**What we did.** One memo grammar (`AQ1|...`) for donations, votes, proposal anchors and spends,
a vote-key hash chain so public donor codes cannot be used to vote by someone else, a tally that
is a pure function of chain rows, and an independent audit that recomputes everything from a
viewing key. We wrote it up as a ZIP-style draft with ABNF, tally rules and test vectors
generated by the code: [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md). The
vectors are checked by `tests/test_zip_draft_vectors.py`, so the draft cannot drift from the
code. **Status: draft, not submitted.**

## 5. The testnet faucet paid out on a fork

**Evidence.** The fauzec.com faucet API (`POST /api/v1/claim`) accepted a 1 TAZ claim to our
donor address on 2026-12-16 and reported txid
`4406a48e321535f55dc56df1f7f9b401d88afdca1a1eb79715d63f076a47888b` as `confirmed` at height
4,745,194. That transaction is not on the chain served by testnet.zec.rocks and shown by
testnet.cipherscan.app: their tip was at 4,752,9xx, and their block 4,745,194 was two days old
and held only a coinbase. The coins never arrived. Details in
[infra/README.md](../infra/README.md#testnet-funds).

**Impact.** A new developer follows the faucet, gets a "confirmed" txid, and waits for coins that
will never come, with nothing to tell them why. The faucet's one claim per address and per /24
subnet a day makes retrying slow.

**What we did.** A private regtest stack (`infra/regtest/run_regtest.py`, zebra 8.0.0) runs the
whole flow with no faucet; the testnet run waits for TAZ from another holder. The buildz.cash
developer toolkit lists another faucet (faucet.testnet.valargroup.dev), which we had not tried
when this was written.

**Status.** Documented here with txid and heights; not yet reported to the operator.

## 6. One working testnet light server

**Evidence.** On 2026-12-16: testnet.zec.rocks:443 worked; zaino.testnet.unsafe.zec.rocks:443
answered gRPC 404; lightwalletd.testnet.electriccoin.co:9067 timed out; testnet.lightwalletd.com
answered "unimplemented".

**Impact.** Every light-mode testnet app depends on one server for availability, and trusts it
to serve complete blocks (it cannot forge notes, but it could withhold them).

**What we did.** Documented the trust in the README; `ZECD_SERVER` can point at any other server
or the operator's own node; the regtest stack needs none. **Status: documented.**

## 7. Testnet block time is about 23 seconds

**Evidence.** `python infra/live.py status` measures the block time from the last 200 block
headers: 22.7 s on 2026-12-17 (tip 4,753,972), against the 75 s target spacing.

**Impact.** Code that converts "voting closes in 2 hours" into a block height with 75 s blocks
sets the deadline about three times too early on testnet (96 blocks instead of about 317).

**What we did.** `infra/live.py propose` derives deadlines from the measured block time (or an
explicit `--blocks N`), and the page shows "blocks left" next to any time estimate. **Status:
fixed in this repository.**

## 8. zecd 0.10.x and NU8

**Evidence.** Testnet runs NU8 (activation height 4,726,000, consensus branch id `0x42e13092`).
Transactions built by zecd 0.10.x were rejected by NU8 nodes; 0.11.0-rc1 works.

**Impact.** A developer with an older zecd sees sends fail on testnet for a reason that is not
obvious from the error.

**What we did.** The image is pinned by digest to 0.11.0-rc1 (`infra/README.md`, "Versions";
`tests/test_image_pins.py`). **Status: documented.**

## 9. Self-transfers carry memos and fees

**Evidence.** A fund pins a proposal's text on chain by sending a memo to its own address (an
"anchor"). A ledger built only from "money in" and "money out to someone else" loses that row:
the anchor becomes invisible and its fee disappears, so the published balance no longer equals
the wallet balance. Our own adapter had this bug (internal review item F-11,
[SECURITY_REVIEW.md](SECURITY_REVIEW.md)).

**Impact.** Any public-books tool built on wallet history can show a balance that does not match
the chain, and can miss facts the fund deliberately put on chain.

**What we did.** A pure self-transfer is one outgoing row of the fee with its memo, and never an
incoming row (so the fund cannot give itself vote weight).
Tests: `tests/test_chain_zecd.py::test_self_transfer_is_never_a_donation_but_its_fee_is_spent`,
`tests/unit/test_security_core.py::test_zecd_self_transfer_is_reported_as_fee_out_row`.
**Status: fixed in this repository**; the draft ZIP states the rule for other implementations.

## 10. Invalid UTF-8 in memos

**Evidence.** ZIP 302 ([spec](https://zips.z.cash/zip-0302)) says a text memo is decoded as UTF-8
"(if decoding fails then report an error)". `core/memo.py` (`memo_to_text`) decodes with
replacement characters instead.

**Impact.** Two auditors can disagree on an edge case. In our parser the structural fields
(prefix, campaign, donor code, markers) must be ASCII, so a broken byte there makes the memo
`foreign`; a broken byte in the free-text note keeps the donation and shows U+FFFD in the note.
We chose this so a donation is never dropped from the books because of a damaged note.

**Status.** Known deviation, stated in the draft ZIP with a test vector and listed there as an
open question.
