# Treasury coordination with FROST: 2 of 3 treasurers authorize each payout

**What is built:** three treasurers hold shares of one RedPallas key (FROST, distributed key generation).
A payout of an approved proposal goes out only with two of their signatures over exactly that payout:
fund, proposal, milestone, amount, recipient, and a digest of the decision that proves the proposal passed.
One signer, a different amount or recipient, an authorization for another proposal, the same
authorization a second time, or a proposal that was vetoed: refused. The audit lists the authorization
of every payout.

**On chain, since 20 Dec 2026 (testnet):** two testnet transactions whose spend authorization signature IS a
2-of-3 FROST RedPallas signature of three treasurers: no key that could sign alone exists for that address.
`bc032ad9…679b` (treasurers 1 and 3, block 4765727) and `3766a1d6…4bbe` (treasurers 2 and 3, block 4765730);
`python -m tools frost spend-check` checks both offline ([below](#on-chain-spend-2-of-3-frost-signs-the-transaction)).
**What is still one key:** the fund wallet of the live runs (zecd) holds a whole spending key; its payouts, run 6
included, are gated by FROST in our software, not by the chain. The FROST address is a separate testnet account,
funded with 0.0006 TAZ for this proof; the fund has not moved its balance there.

The demo below runs on DEMO DATA (MockChain), with keys made fresh in a temporary folder and deleted at the end.
On Zcash testnet the same check gated a real payout in [live run 6](LIVE_RUN_6.md): `infra/live.py spend` refused
it without an authorization, with one treasurer's signature and with a wrong amount (no transaction sent), and sent
it with two treasurers' authorization; `python -m core.audit verify --frost` shows that authorization next to the
payout's txid.

```
python infra/live.py frost-keygen --dir infra/secrets/frost-run6 --campaign klub-r6   # once: shares stay in secrets
python infra/live.py frost-sign --proposal 7 --signers 1,2 --dir infra/secrets/frost-run6 --out auth.json
python infra/live.py spend --proposal 7 --receipt "invoice 61: robot kit" --frost auth.json
python -m core.audit verify --from-export docs/runs/live-run-6.export.json --require-anchor --frost docs/runs/live-run-6.fund.json
```

## Reproduce in under 2 minutes

Needs Rust (`cargo`, from [rustup.rs](https://rustup.rs)) for the signer; the check itself is Python.

```
python -m tools frost build        # cargo build --release --locked in tools/frost (about 30 s the first time)
python -m tools frost demo         # the round, the payouts, the audit, eight attempts: "FROST checks 8/8"
python -m tools club ccf --frost   # the same ZIP 1016 round with the FROST step, also --lang kk / ru
python -m pytest -q tests/test_frost_auth.py
```

Measured on Windows 11: build 30 s from a clean target folder, demo 1 s. Without cargo, `frost demo` prints
`SKIP` and the tests that need the signer skip; the pure-Python checks still run against a recorded
authorization (`tests/fixtures/frost/authorization.json`, public data only).

## The flow

```
  donors vote (memos)          three treasurers                         the fund's wallet
  ─────────────────            ────────────────                         ─────────────────
  P4 anchored, votes,    ┌──►  DKG once: share-1, share-2, share-3
  deadline, final tally  │     (each in its own file; group key public)
          │              │
          ▼              │
  decision digest ───────┘
  sha256(anchored text,         spend message (8 lines, below)
  anchor txid, status,    ───►  treasurer 2: round 1 (nonce commitments)
  final, yes/no/abstain)        treasurer 3: round 1
                                coordinator: signing package + randomizer
                                treasurers 2, 3: round 2 (signature shares)
                                aggregate ──► one RedPallas signature
                                               │
                                               ▼
                      core.frost_auth.require_payout_authorization
                      ├─ proposal approved and final (own tally)
                      ├─ message == exactly this payout
                      ├─ signature valid under rk = group key + alpha*B
                      ├─ at least 2 of 3 named signers
                      └─ authorization not used before
                                               │ ok
                                               ▼
                      payout sent, receipt "grant P4 M1 FROST:<16 hex>"  ──► one wallet key signs the tx
                                               │
                                               ▼
                      audit: every payout → its FROST:<id> → the same checks (core.frost_auth.audit_payouts)
```

The message the treasurers sign (one line per field, UTF-8):

```
ashyq-qor payout authorization v1
network: mock
fund: community-fund
proposal: P4
milestone: M1
amount_zat: 2000000
recipient: grantee-4
decision: <sha256 of the decision>
```

The decision digest (`core.frost_auth.decision_digest`) covers the anchored proposal text
(`proposal_digest`), the anchor txid, the status, whether the result is final, the deadline and the yes, no
and abstain weight. A veto after signing changes the status and so the digest: the old authorization no
longer matches. Each treasurer's signer recomputes the tally from their own watch-only wallet before signing;
the coordinator's word is not used.

## What is in the repository

| Part | Where | What it does |
|---|---|---|
| Signer | [tools/frost/src/main.rs](../tools/frost/src/main.rs), [Cargo.lock](../tools/frost/Cargo.lock) | `keygen` (DKG, frost-core `keys::dkg` part 1 to 3), `sign` (round 1, round 2, aggregate; refuses fewer than the threshold), `lone` (what one treasurer can sign alone, for the tests), `verify`, `basepoint`. Crates: `reddsa` 0.5.1 with feature `frost` (`reddsa::frost::redpallas`, re-randomized FROST), `frost-core` 0.6.0, `frost-rerandomized` 0.6.0, pinned in `Cargo.lock`, built with `--locked` |
| Payout check | [core/frost_auth.py](../core/frost_auth.py) | `require_payout_authorization` raises `PayoutRefused` with every reason; `check_authorization`; `audit_payouts`; RedPallas verification in pure Python (Pallas arithmetic, BLAKE2b-512 with personalization `Zcash_RedPallasH`, `rk = vk + alpha*B`), independent of the Rust code |
| Round with the check | [tools/club.py](../tools/club.py) `CcfRound(treasurers=...)` | each milestone payout is signed by a different pair (1+2, 2+3, 1+3), checked, then sent; step 10 of the output lists every payout's authorization (kk / ru / en) |
| Demo | [tools/frost_cmd.py](../tools/frost_cmd.py) | `python -m tools frost build|demo` |
| Tests | [tests/test_frost_auth.py](../tests/test_frost_auth.py) | listed below |

The signature the treasurers produce is an ordinary Orchard spend-authorization signature: the signer
checks it with `reddsa::VerificationKey<orchard::SpendAuth>` (no FROST code), and the Python check gets the
same answer. The randomizer is published with the authorization so anyone can recompute `rk` from the
group key. (In an Orchard spend the randomizer stays private to keep spends unlinkable; here the
authorization is meant to be public and linked.)

## Tests

`tests/test_frost_auth.py`, 24 tests. Without Rust:

- `test_rust_frost_signature_verifies_in_python`: a 2-of-3 signature made by the signer verifies in Python
- `test_one_signer_is_refused_even_if_it_claims_two`: one share's signature fails, also when it lists two signers
- `test_any_other_spend_is_refused`: amount, recipient, proposal, milestone, fund, network or decision changed: refused (7 cases)
- `test_other_group_key_and_reuse_are_refused`: another group key, the same authorization twice, none, a flipped signature byte
- `test_gate_refuses_a_proposal_that_did_not_pass`: rejected, approved but not final, vetoed
- `test_decision_digest_changes_with_the_tally`, `test_auth_word_in_a_receipt`, `test_message_is_one_line_per_field`
- `test_pallas_basepoint_and_encoding_round_trip`, `test_fixture_holds_no_secret_share`, `test_cargo_lock_pins_the_zf_crates`

With the signer (skipped when cargo is not installed; it builds with `--locked`):

- `test_keygen_writes_one_share_per_treasurer_and_a_public_group`
- `test_rust_and_python_agree`: the Rust `verify` and the Python check agree on a valid and a changed message; 1 signer refused; same basepoint
- `test_ccf_round_pays_only_with_two_of_three`: the ZIP 1016 round with the check, audit still 24/24, three payouts authorized by pairs 1+2, 2+3, 1+3
- `test_payout_check_refuses_every_wrong_attempt`: the eight attempts of `frost demo` (seven refused, one allowed)
- `test_audit_flags_a_payout_without_authorization`: a payout naming an unknown authorization fails, one authorization pays once
- `test_key_folder_is_deleted_after_the_run`, `test_no_key_material_is_tracked`

## Konclave: what we follow and where we differ

[Konclave](https://github.com/ZecHub/zechub/tree/main/Hackathon/2026/Konclave) (ZecHub hackathon 2026, and the
grant application [Konclave: taking the viewing key off the coordinator](https://forum.zcashcommunity.com/t/grant-application-konclave-taking-the-viewing-key-off-the-coordinator/58165))
is a FROST vault for ordinary treasurers: DKG across members' devices, a member proposes a payment or a
payroll, the others approve, each device checks the payment against what was approved before signing, and the
vault signs an Orchard transaction with FROST. Its README reports a 2-of-3 FROST-signed payment on mainnet.

| | Konclave | Here |
|---|---|---|
| Key generation | DKG on members' devices, short code compared out of band | DKG (frost-core `keys::dkg`), three parties in one process for the demo; no out-of-band check |
| Who decides | the members themselves approve (quorum t of n) | donors vote; treasurers only execute an approved, final proposal and may refuse |
| What is signed | the transaction (sighash), so the chain enforces t of n | an authorization message naming the payout; the chain does not enforce it |
| What a signer checks | the payment matches what members approved | the payout matches the anchored proposal, its final tally, the milestone and the amount |
| Viewing key | held by the coordinator service today; the grant moves it to a member's computer | public by design (the fund publishes its UFVK), so there is nothing to hide from the coordinator |
| On chain | mainnet FROST-signed spend | two testnet spends from a separate 2-of-3 account; the fund wallet of the live runs still signs with one key |

We follow: t of n with DKG, the signer checks before it signs, the coordinator is not trusted for the tally,
one transaction per approved payout with a memo that names it. We differ on purpose: the decision comes from
a donor vote, and the authorization is a public record tied to that vote, so the audit can show it for every
payout. We do not do: device sessions, a relay, payroll, recovery.

## On-chain spend: 2 of 3 FROST signs the transaction

`tools/frost_spend` (Rust: `orchard 0.17` with `unstable-frost`, `pczt 0.11`, `zcash_client_backend 0.26`,
`zcash_client_sqlite 0.24`, `reddsa 0.5.2` FROST RedPallas, `frost-rerandomized 3.0`):

1. `keygen`: DKG 2 of 3 (`part1` to `part3`). The group verifying key is the Orchard spend validating key `ak`
   (negated to even y, as Orchard needs). `nk` and `rivk` come from a viewing seed: view access, not spend access.
   The UFVK and the address are built from `(ak, nk, rivk)`; the matching `ask` is never formed anywhere.
2. `init`, `sync`: a zcash_client_sqlite wallet holding only that viewing key, synced over lightwalletd
   (`testnet.zec.rocks`).
3. `send --to ADDR --zat N --signers 1,3`: proposal, PCZT, Halo 2 proof; for each real spend the PCZT gives the
   sighash and the randomizer `alpha` already bound into the action's `rk` and its proof; the chosen treasurers run
   FROST round 1 and round 2 with that `alpha`, the coordinator aggregates, checks the signature under
   `rk = ak + [alpha]G` with Orchard's verifier, puts it into the PCZT; the transaction is extracted (proof and
   signatures checked again) and broadcast through lightwalletd.
4. `check --receipt F [--raw F]`: fetches the mined transaction (or reads its saved bytes), checks it hashes to the
   txid, and that each spend's on-chain `rk` equals `ak + [alpha]G` and its on-chain signature is the FROST one.

```
python -m tools frost spend-check                       # offline, Python only: both spends PASS
python -m tools frost spend check --receipt docs/runs/frost-spend-testnet.json --raw docs/runs/frost-spend-testnet.rawtx.hex
python -m tools frost spend keygen | init | sync        # keys in infra/secrets/frost_spend (gitignored)
python -m tools frost spend send --to <utest1...> --zat 20000 --signers 2,3
```

| txid (testnet, Ironwood pool, V6) | signers | block | spent | to | fee |
|---|---|---|---|---|---|
| `bc032ad96c4bb87867d7f3716bd449542e48ab819f77ffc5775935929cff679b` | 1 and 3 | 4765727 | the 60 000 zat note funded by `7fb17c50803eefd065b256c36501ad41206aee7e6e7f79d92d388711de51e40b` (donor wallet) | 30 000 zat back to the donor wallet | 2 000 zat |
| `3766a1d628355facdcc2b5d871a2e0b79ee892d240e2f4d42aab4f2ec7f44bbe` | 2 and 3 | 4765730 | the 28 000 zat change of the first | 20 000 zat to the donor wallet | 2 000 zat |

A second, separate 2-of-3 group holds a grant milestone in escrow (fund, grantee, arbiter seat): two more spends,
one by fund + grantee and one by an arbiter drawn from a future block hash + the fund, [ESCROW.md](ESCROW.md);
`spend-check` checks them too.

Receipts with the sighash, `alpha` and signature of each spend: [runs/frost-spend-testnet.json](runs/frost-spend-testnet.json),
[runs/frost-spend-testnet-2.json](runs/frost-spend-testnet-2.json); the mined transactions' bytes next to them
(`*.rawtx.hex`). Explorer: `https://testnet.cipherscan.app/tx/<txid>`. Tests: `tests/test_frost_spend.py` (a changed
alpha, signature or sighash, another group key, or a signature that is not in the transaction fails), and the Rust
unit tests in `tools/frost_spend` (any pair signs, one treasurer cannot, the group key is the FVK's `ak`).

What this proves and what it does not:

- Proven: the chain accepted spends whose only authorization is a signature under the FROST group key; the
  address has no single spending key; two different pairs of treasurers spent from it.
- Publishing `alpha` links each spend to the group key on purpose (the fund is public by design). A private fund
  would not publish the receipts.
- Not done: the three DKG parties ran in one process on one machine, so for this proof one computer held all
  three shares. With real treasurers each runs its part on its own device and round-2 packages travel encrypted.
  The fund wallet of the live runs still holds a whole key; moving the fund to the FROST account, and running the
  payout checks of `core/frost_auth.py` against the sighash instead of our authorization text, are the next step.
- An independent implementation of the same flow on the same crates exists in another project
  (github.com/mmoldabe-dev/QOR, `zcash-svc/spike-frost`, no licence published); we read it for the approach and
  wrote ours separately.

What the signer here would keep in that design: the same checks before signing (approved, final, this
recipient, this amount, not more than approved in total), run by each treasurer from their own watch-only
wallet; only the message changes from our authorization text to the transaction's sighash.

## Failure cases

| Case | Effect in the fund wallet (FROST in our software) | Effect on the FROST account (FROST on chain) |
|---|---|---|
| One treasurer unreachable or loses their share | the other two still authorize | the same; refresh the shares before a second loss |
| Two treasurers lose their shares | no new authorization; the wallet key can still pay, and the audit flags it | the money is stuck |
| Coordinator compromised | it can ask for bad payouts; honest treasurers refuse; it cannot sign | the same |
| Two treasurers collude | they can authorize a payout against the vote; the tally still flags it | the same |
| The fund operator skips the check | the payout has no valid `FROST:` authorization and the audit shows it | not possible: the wallet key does not exist |
| Someone replays an authorization | refused: it names one proposal, milestone, amount and recipient, and pays once | the sighash binds it to one transaction |

## Versions and limits

- `frost-core` 0.6.0 is the release the NCC Group audit covered; re-randomized FROST was not covered by that audit (frost.zfnd.org). `reddsa` 0.5.1 is the last published `reddsa` with the `frost` feature; the ZF demo uses newer code from git.
- Keygen runs the three DKG parties in one process for the demo. With real treasurers, each runs `part1` to `part3` on their own machine and the round-2 packages travel encrypted to each recipient.
- The signer list in an authorization is what the coordinator says; the proof is the signature, which only a threshold of shares can make.
- The check is used by `club ccf --frost` and `frost demo` on the MockChain, and on testnet by `infra/live.py spend` once the fund file's FROST record covers the campaign (live run 6, below).
