# The club's anonymous vote: blind-signed tokens in shielded memos

The club now has two voting modes, and keeps both.

- **Pseudonymous** (since run 2, `core/governance.py`): a vote memo names the member's donor code, the choice and the weight. Anyone with the fund's viewing key sees how each code voted. Good for a fund whose donors want their mandate on record.
- **Anonymous** (this page, `core/anonvote.py`): the member proves the right to vote once, to the issuer, and gets a voting token the issuer signs *without seeing it* (an RSA blind signature, [RFC 9474](https://www.rfc-editor.org/rfc/rfc9474)). The ballot memo carries only the token and its signature. Nobody, the issuer included, can tell which member cast which ballot from what the protocol records.

On the page: `#/club` has a switch "Pseudonymous | Anonymous"; `#/club/anon` shows the live round below (kk / ru / en).

## How it works

| Step | Who | What | Where |
|---|---|---|---|
| 1. Round | issuer | makes a 2048-bit RSA key; the proposal's text names the key's sha256 and the first height at which ballots count; the text is pinned on chain by the usual anchor memo `AQ1\|slug\|PROP\|P<id>\|<sha256>` | fund file key `anon_rounds`, chain |
| 2. Token | member | picks 32 random bytes `token`, prepares `msg = "AQ1-anon-token\|<slug>\|R<id>\|" + token` with a random 32-byte prefix, blinds it: `Blind(pk, prefix \|\| msg)` | member's device |
| 3. Issue | issuer | checks the member's vote key (the same hash-chain proof as a pseudonymous vote, `core/votekey.py`) and confirmed dues to the campaign, signs the blinded message, logs `{code, level, key, sha256(blinded)}`; refuses a second token, a code without dues, a key level any published log has already shown (`stale_key`), and anything at or after the window's first height | off chain; the log is published in the fund file |
| 4. Unblind | member | `Finalize`: removes the blinding and checks the signature (RSASSA-PSS) | member's device |
| 5. Ballot | member | sends 0.0001 ZEC to the fund with the memo `AQ1\|slug\|AVOTE\|R<id>\|P<pid>\|<choice>\|<b64url prefix+token>\|<b64url signature>` (465 bytes of the 512), at a random height inside the window (`send_height`) | chain |
| 6. Count | anyone | a ballot counts if the signature verifies under the round's key, it was mined after issuance closed and by the deadline, and its nullifier `sha256("AQ1-anon-null\|slug\|R<id>\|P<pid>\|" + token)` was not counted before | `python -m tools anonvote page`, `python -m tools retally anon` |

The variant is **RSABSSA-SHA384-PSS-Randomized**, the one RFC 9474 recommends, written in plain Python (`core/blindsig.py`, `hashlib` and integer arithmetic, no new package). All four test vectors of RFC 9474 Appendix A pass byte for byte, encoded message, blinded message, blind signature and final signature (`tests/test_rfc9474_vectors.py`, vectors parsed from the RFC text into `tests/rfc9474_vectors.json`). The separate recount verifies signatures with its own RSASSA-PSS code and checks it against the RFC vector too.

Rows whose pool is only `transparent` carry no ballot (a transparent output has no memo on chain). Statuses of a ballot: `counted`, `double_vote` (the token's nullifier already counted in an earlier block), `conflict` (the same nullifier twice in one block with different choices: none counts, because a viewing key shows no order inside a block), `token_reused` (in a round with several proposals, a token's ballot on another proposal mined after the block of its first counted ballot: the token was public on chain by then, so anyone could have copied it; a member votes on all proposals of a round in one block), `bad_signature` (forged, or signed by another key), `too_early` (mined before issuance closed), `late` (after the deadline), `unknown_round`, `wrong_proposal`, `malformed`. A rejected ballot does not use its nullifier up. If more ballots count than tokens were logged, the round is flagged `more_ballots_than_tokens` and an approval becomes `flagged`.

**Weight.** One token, one vote: with equal dues, one member one vote. Weighted rounds are supported by issuing one token per `unit_zat` of dues (`tokens_for`, capped by `max_tokens`); each token is a separate ballot, so a member with three tokens casts three ballots, ideally at three random heights. Another way is one issuer key per weight class (a ballot under the "weight 5" key counts five); we did not build that one, because the class itself would narrow down who voted.

**Against linking by time.** Tokens are issued only below the window's first height and a ballot mined before it is `too_early`, so every token exists before any ballot can count: the order of issuance says nothing about the order of ballots. Each voter sends at a uniformly random height in the window (`core.anonvote.send_height`); tests check the spread and that the issuance order does not predict the ballot order (`tests/test_anonvote.py`, the two `test_timing_*` tests). The live round used the same function to schedule its ballots.

## The live rounds on testnet (20 Dec 2026)

Two rounds on Zcash testnet with the project's own wallets (the fund `fund2`, its watch-only twin that holds only the published viewing key [infra/fund2.ufvk.txt](../infra/fund2.ufvk.txt), and the shared donor wallet), 20 Dec 2026, export at block 4765310. Ten members (ten donor codes, `M1` to `M10`) paid 0.001 TAZ dues each to the campaign `klub-anon`; each got one token per round from that round's own issuer key.

- **R1**: issuer key sha256 `670fae0f496df135…`, 10 tokens to 10 members, ballots counted from block 4765083 to 4765152; 9 counted; P10 'A 3D printer for the club': yes 6, no 3 -> **approved**.
- **R2**: issuer key sha256 `4b95ed0ae6f7af68…`, 10 tokens to 10 members, ballots counted from block 4765156 to 4765305; 10 counted; P11 'The club's summer camp': yes 4, no 6 -> **rejected**.

In all: **19 counted ballots, 9 rejected attempts** (`double_vote` 2, `bad_signature` 3, `too_early` 1, `late` 2, `malformed` 1), every one a transaction below. The ballots were sent at heights drawn by `send_height` inside each window (round 1's last ones closer together than drawn, because the shared donor wallet holds its change for a few blocks after each send; round 2's at the drawn heights). In round 2 a second ballot with a counted token and a valid round-1 token were refused too (`double_vote`, `bad_signature`: the round id is inside the signed message). Which ballot is whose is not recorded anywhere in the repository; the members' list and the ballot list share no field.

Record of every step, the issuance logs and the two commands' output: [runs/anon-vote-2026-12-20.txt](runs/anon-vote-2026-12-20.txt). Export: [runs/anon-vote.export.json](runs/anon-vote.export.json) (`python -m core.audit export --zecd` from the watch-only wallet); fund file with both rounds and their issuance logs: [runs/anon-vote.fund.json](runs/anon-vote.fund.json); the page's data: [club/anon.json](club/anon.json).

```
python -m tools anonvote page --check    # the count by core.anonvote = docs/club/anon.json
python -m tools retally anon             # separate code: RETALLY ANON PASS
python -m core.audit verify --from-export docs/runs/anon-vote.export.json --require-anchor   # the fund's books with the ballots in them
```

| # | round | what | txid | block | choice | status |
|---|---|---|---|---|---|---|
| 1 | - | dues, 10 outputs in one tx (read as one row: credited to one member) | [`e99c5a9420eebd2d…`](https://testnet.cipherscan.app/tx/e99c5a9420eebd2d04086c60055ee337cc48fddbe054bda4cafd2055d0808155) | 4765058 | - | see below |
| 2 | R1 | anchor of P10 (fund -> fund; text names key and window) | [`514faed753770359…`](https://testnet.cipherscan.app/tx/514faed75377035939aba0954a17337e2d3560378ed468364630dc23986dbb83) | 4765063 | - | pinned |
| 3 | - | dues M2 `XAWXZF0N` | [`40daab668d03ce18…`](https://testnet.cipherscan.app/tx/40daab668d03ce188b930c87af8b3c20432303be64129b1fc920a39384bcf89c) | 4765068 | - | paid |
| 4 | - | dues M3 `D48KQM4Z` | [`48d59e54a43f0956…`](https://testnet.cipherscan.app/tx/48d59e54a43f0956f3ab9e38e7ca182326d2fca8e4c6b8f50cf44eb270d0c749) | 4765068 | - | paid |
| 5 | - | dues M1 `R4BSM57D` | [`8ca0feee9ffc6e59…`](https://testnet.cipherscan.app/tx/8ca0feee9ffc6e59e3dc7299da7d69ef0745427158b5490b784705c1efd36559) | 4765068 | - | paid |
| 6 | - | dues M4 `AH7SY68A` | [`abce503291d3e22d…`](https://testnet.cipherscan.app/tx/abce503291d3e22d8c058698400bb20b193e9ec471fba05c7637c202cb6adba1) | 4765068 | - | paid |
| 7 | - | dues M5 `M55CSJV5` | [`112f40d8bc9d743f…`](https://testnet.cipherscan.app/tx/112f40d8bc9d743fbbb27a494b7102afc4acce38dc2b29a3f6ebbd5405f7d429) | 4765069 | - | paid |
| 8 | - | dues M6 `TA638XV7` | [`243cfa69d7ca99b5…`](https://testnet.cipherscan.app/tx/243cfa69d7ca99b59a9cf90970fa8af42eccef9e4b23481ed67c949df5ec6a7b) | 4765069 | - | paid |
| 9 | - | dues M9 `YN1VZ3C9` | [`5ff948d4159d1adb…`](https://testnet.cipherscan.app/tx/5ff948d4159d1adbb0c9f8dfcc93ac7fa47507b9d7b2ebc7992d4239a6b82771) | 4765069 | - | paid |
| 10 | - | dues M8 `DTTWWFPH` | [`7503ee7007858f94…`](https://testnet.cipherscan.app/tx/7503ee7007858f94c2eae9bb7803ff22ac868b00535b21e415bc14023ba4520b) | 4765069 | - | paid |
| 11 | - | dues M10 `M498G4NT` | [`7e22672d24492f88…`](https://testnet.cipherscan.app/tx/7e22672d24492f8846b27642ec394731c681547504a51c8f7d20a68cac6fb374) | 4765069 | - | paid |
| 12 | R1 | **attack**: valid token, before issuance closed | [`8ead677087ee112a…`](https://testnet.cipherscan.app/tx/8ead677087ee112ac3a8e651626c48f0bd4d40c1b71436d3db0b51858d223ca9) | 4765070 | yes | `too_early` |
| 13 | R1 | ballot | [`4a38d1659352e1fe…`](https://testnet.cipherscan.app/tx/4a38d1659352e1fed7a0d6f38f279f97d5641c597385bd774ffeba1b9013e504) | 4765088 | no | `counted` |
| 14 | R1 | ballot | [`5d5503dd0f8fb10a…`](https://testnet.cipherscan.app/tx/5d5503dd0f8fb10ac23f7d113aaa84d401262a8e9518df5895af89e17aa55c8d) | 4765092 | yes | `counted` |
| 15 | R1 | **attack**: signature cut short | [`d942547f4c1503e3…`](https://testnet.cipherscan.app/tx/d942547f4c1503e33b1956babf4df813219345b7b62a04b1ff50202e6d16569a) | 4765100 | no | `malformed` |
| 16 | R1 | ballot | [`d7c5964ea6b5a43a…`](https://testnet.cipherscan.app/tx/d7c5964ea6b5a43aaf5ebb4012dc2164409975039cb0ec2e391543a96d5f4484) | 4765115 | yes | `counted` |
| 17 | R1 | ballot | [`fc778463ec393c74…`](https://testnet.cipherscan.app/tx/fc778463ec393c74f57c904927fbff4dd50402fccfc30fe7c279830596c84154) | 4765120 | yes | `counted` |
| 18 | R1 | ballot | [`e33c14f6ec5e2238…`](https://testnet.cipherscan.app/tx/e33c14f6ec5e2238e55fc36fd332bfa2b99ee313f38e2d20e7dd61f9c325fb6f) | 4765132 | yes | `counted` |
| 19 | R1 | ballot | [`ea4a92b3245ac243…`](https://testnet.cipherscan.app/tx/ea4a92b3245ac2435616a7c68bb7edff79a36006c9ef09d063418e8b6edaa211) | 4765136 | no | `counted` |
| 20 | R2 | anchor of P11 (fund -> fund; text names key and window) | [`ba3125864a3aa5fc…`](https://testnet.cipherscan.app/tx/ba3125864a3aa5fc8957ddff810207ea52002597a8917e96342f856d8ee6eb81) | 4765137 | - | pinned |
| 21 | R1 | ballot | [`6a7d360d0eb3e923…`](https://testnet.cipherscan.app/tx/6a7d360d0eb3e923bf1ef360664fefba14ce5f14e05fbd6fa6ee691ce568018e) | 4765138 | no | `counted` |
| 22 | R1 | **attack**: a counted token again, other choice | [`0842f5a867b78115…`](https://testnet.cipherscan.app/tx/0842f5a867b78115e73ac13fe787448765c797fa03dd5a603d18cc4454d04534) | 4765143 | yes | `double_vote` |
| 23 | R1 | ballot | [`880be8bd420b5efb…`](https://testnet.cipherscan.app/tx/880be8bd420b5efb5dc8ccb421b380d7c8dafe706ebd85fa3d27849122952c18) | 4765146 | yes | `counted` |
| 24 | R1 | ballot | [`010ee64a68b0626a…`](https://testnet.cipherscan.app/tx/010ee64a68b0626adbc160d1ca6e7040910d6a553db54649c7b608a590c6926c) | 4765148 | yes | `counted` |
| 25 | R1 | **attack**: random signature | [`ebd7e8b0fdc3280d…`](https://testnet.cipherscan.app/tx/ebd7e8b0fdc3280d7a8f9b89963ce76ecc74b0bccc08a3460dbf1f8f7b483757) | 4765150 | no | `bad_signature` |
| 26 | R1 | **attack**: token signed with the attacker's own RSA key | [`49376f19cab5e762…`](https://testnet.cipherscan.app/tx/49376f19cab5e762c80f342e8745b4316a3443f738980f3bf5b0c16e5f0f96f5) | 4765153 | no | `bad_signature` |
| 27 | R1 | **attack**: valid token after the deadline | [`1e63ffdf531a1f3d…`](https://testnet.cipherscan.app/tx/1e63ffdf531a1f3d2fef9c7240365c47eb907a6dc3e687ce5e09bfe4309384c1) | 4765154 | no | `late` |
| 28 | R2 | ballot | [`49bd146a4414f063…`](https://testnet.cipherscan.app/tx/49bd146a4414f063907002a9b89413215bc4f0283bdcfc1d6fa1148db16274f0) | 4765160 | no | `counted` |
| 29 | R2 | ballot | [`80b487bd1cc47ed3…`](https://testnet.cipherscan.app/tx/80b487bd1cc47ed3a57de1778bae486b3171a7ad8aa2c87a34b969e3c699ff0f) | 4765165 | no | `counted` |
| 30 | R2 | ballot | [`6d294dd431b4c413…`](https://testnet.cipherscan.app/tx/6d294dd431b4c413c01bc8aa73f8d0b37f8d77102468d6267a8938b7052b7d22) | 4765169 | no | `counted` |
| 31 | R2 | ballot | [`3daf89b04dc7d9fe…`](https://testnet.cipherscan.app/tx/3daf89b04dc7d9fe8033204d4a5444a8e57cd669bc7ebc594101e1237405b61c) | 4765184 | yes | `counted` |
| 32 | R2 | **attack**: a counted token again, other choice | [`ea14ce0caad24b6e…`](https://testnet.cipherscan.app/tx/ea14ce0caad24b6eceffd57ee7e810715d8f98b6be3b738ae4790410401231cf) | 4765189 | no | `double_vote` |
| 33 | R2 | ballot | [`22d112473536e18b…`](https://testnet.cipherscan.app/tx/22d112473536e18b595801e364433697a69c2b337d5a69fa48d64409c91b09a5) | 4765195 | no | `counted` |
| 34 | R2 | ballot | [`6499abcdc7bc3f53…`](https://testnet.cipherscan.app/tx/6499abcdc7bc3f530ec298f99919d505a8714cef130d1be27a8033a68ed84671) | 4765203 | yes | `counted` |
| 35 | R2 | ballot | [`54e9ab864a9f70f2…`](https://testnet.cipherscan.app/tx/54e9ab864a9f70f249f0af79cd1b10c312e72357196d45e90de07be115bfc866) | 4765207 | no | `counted` |
| 36 | R2 | **attack**: a valid round-1 token in round 2 | [`04467716c149dc17…`](https://testnet.cipherscan.app/tx/04467716c149dc178794bbb30245af7b9df7779e11d19b9842c4924eeb8818d5) | 4765211 | no | `bad_signature` |
| 37 | R2 | ballot | [`e298e750bbb7fb91…`](https://testnet.cipherscan.app/tx/e298e750bbb7fb919d903295c4eed536ae608ed3462152881151fcb033fd010d) | 4765245 | no | `counted` |
| 38 | R2 | ballot | [`9acf47ab8fb3edb4…`](https://testnet.cipherscan.app/tx/9acf47ab8fb3edb420982d8f6e029c27490b66cc54cfae867aeee5e4d274a7b2) | 4765256 | yes | `counted` |
| 39 | R2 | ballot | [`ec0dd0b4b085b18d…`](https://testnet.cipherscan.app/tx/ec0dd0b4b085b18d7f657ce1a5789173599f4f5028128a96a8fce73471c7778e) | 4765261 | yes | `counted` |
| 40 | R2 | **attack**: valid token after the deadline | [`9586b2a4546c57a5…`](https://testnet.cipherscan.app/tx/9586b2a4546c57a5b5842e60ba3d066c6beea9edeb581daf9c0cb03705490999) | 4765309 | yes | `late` |

Round 2 was set up while round 1 was still open, under its own key. Its tokens were first issued with each member's key at level 1, which round 1's public log had already shown: anyone could have copied it and asked for a token. Before any round-2 ballot those tokens were thrown away and issued again at level 2; `core.anonvote.issue` now refuses a level a published log has shown (`stale_key`), and both recounts flag a key level used twice.

## Pseudonymous vs anonymous vs VoteZ vs Dauys

VoteZ (EpocliptiX1/Zcash-Vote) and Dauys (Natalidae/dauys-osi) are two other Zcash voting projects of the same weekend. The columns for them come from their READMEs (VoteZ at commit `06af495`, see [COMPARE_VOTEZ.md](COMPARE_VOTEZ.md); Dauys from its README and demo-polls record of 20 Dec 2026); we did not run their code.

Where they are stronger, plainly: VoteZ proves membership in zero knowledge with no issuer at all in Path B and encrypts choices to the end; Dauys keeps ballots sealed in a separate box until the close and publishes a register of handed-in tokens, which catches an issuer that signs extra tokens. Where ours is stronger: the audited signature suite with its official test vectors, a recount by code that shares nothing with the app, more live attempts that were refused, and the result tied to the same fund's money rules (pseudonymous mode; anonymous results are not yet read by the spend audit).

| | Ours, pseudonymous | Ours, anonymous | VoteZ (Path A, Groth16) | Dauys (blind RSA passes) |
|---|---|---|---|---|
| **Who is hidden from whom** | Nothing about the vote is hidden from viewing-key holders: code, choice, weight are in the memo. The chain shows only shielded outputs | Which member cast which ballot is hidden from everyone, the issuer included; choices are public to viewing-key holders, unlinked to members | Which registered wallet cast a ballot is hidden (ZK membership proof); choice and weight of each ballot are public | Which apartment cast a ballot is hidden (blind passes); ballots sealed until close in a separate ballot box |
| **What the organizer sees** | Everything a viewing key shows, during the vote | Who got a token (code, key, sha256 of the blinded message) and, as any viewing-key holder, the ballots and the running count; never which token is whose | The registrar sees who joined, their balance history, and can leave ballots out | The chair sees who got a pass; its server makes the ballot box and could open it before the close (their README) |
| **What the chain shows** | Shielded outputs only; memos to viewing-key holders | The same; the memo has no member code | Testnet payments of proof of control, one refund | Shielded memos to a ledger address and a per-poll box |
| **Signature scheme** | none (hash-chain vote keys) | RSABSSA-SHA384-PSS-Randomized, RFC 9474, all 4 official test vectors pass | Groth16, single-party dev trusted setup | Textbook RSA full-domain hash (their README: "not the audited RFC 9474 suite") |
| **Double vote** | last vote of a code counts; copied key is `stale_key` | nullifier per token and proposal; second is `double_vote`, same-block conflict voids both | nullifier, first counts | first ballot per token counts |
| **Recount by anyone** | `python -m core.audit verify` from the viewing key | `python -m tools retally anon` (separate code, no project import), with your own wallet: `--ufvk infra/fund2.ufvk.txt` | browser recount from `snapshot.json`, `ballots.json` | two viewing keys after the close, `cli/audit.mjs` |
| **Weight** | money given (dues) | one token one vote; N tokens per dues unit if the round allows | balance at a snapshot | one apartment one vote |
| **Result moves money** | yes: payouts must cite an approved proposal | not yet: the spend audit reads the pseudonymous tally only, so a payout of an anonymously approved proposal would be flagged | no | no |
| **Live on testnet** | runs 2 to 6 | two rounds, 19 counted ballots, 9 rejected attempts, every txid listed | 3 wallets (Path A) | three polls of 4 counted ballots each (their demo-polls record); poll 3: a second vote and a forged ballot rejected inside the window, poll 2: two rejected as late |

### Attacks and what holds

| Attack | Pseudonymous | Anonymous (ours) | Notes |
|---|---|---|---|
| Second ballot with the same token | n/a (new key level replaces) | rejected `double_vote` (live: tx in the table) | first counted ballot wins |
| Forged signature, a token signed with the attacker's own key, or a valid token of another round | n/a | rejected `bad_signature` (live: all three) | RSASSA-PSS verify under the round's pinned key; the round id is inside the signed message |
| Ballot before issuance closed, after the deadline, broken memo | `late` / ignored | rejected `too_early`, `late`, `malformed` (live: all three) | |
| Timing: issuer matches "token issued at t" to "ballot at t+1" | n/a | blocked: no ballot counts before issuance closes; voters send at random heights | the issuer still sees *when* each member asked for a token |
| Issuer colludes with a network observer | n/a | shielded ballots carry no sender address; a viewing key holder sees memo, amount, height. A ballot sent from a wallet whose funding is transparent, or by a light client whose IP the server logs, can be linked by that metadata | use a wallet funded by shielded notes; send through another network path |
| One address for two actions (dues and ballot from the same wallet) | n/a | the fund cannot see sender addresses of shielded payments, so the memo alone does not link them; but a member's own wallet history does: whoever sees that wallet (its owner, a seized phone) sees both | in this run all came from one test wallet: it shows the protocol, not separate people |
| Issuer signs extra tokens for itself | n/a | detected only if counted ballots exceed logged tokens; with turnout below 100 % up to (tokens − ballots) extra ballots go unseen | not solved |
| Vote buying / coercion | a vote key can be shown | a token can be shown (receipt) | not solved in any of the four |
| A key level shown in one round's public log reused for the next round's token | n/a | refused `stale_key`; the audit flags a level used twice | found while setting up round 2, fixed before any round-2 ballot (below) |

### What is not solved

- **The running count is public.** Ballots go to the fund's address, whose viewing key is published, so anyone sees the count while voting is open. Dauys hides ballots until the close in a separate box; we did not build a sealed box. Combined with the pseudonymous mode's `secret_ballot` rule (commit-reveal) this could be closed later.
- **Issuer stuffing up to the unused tokens** (above). A public register of handed-in tokens before voting opens (as Dauys does with a Merkle root) would close it; not built.
- **The issuer knows who asked for a token and when.** It learns membership and turnout of the issuance step, not the vote.
- **Receipts.** A member can prove a ballot by showing the token. No receipt-freeness.
- **Not constant time.** `core/blindsig.py` uses Python integers; fine for an issuer signing a club's tokens offline, not for a public signing service.
- **Payouts.** `core.audit` checks spends against the pseudonymous tally only; it does not read anonymous results yet, so a payout of P10 would be flagged as not approved. The fund's books still pass with the ballots in them (`python -m core.audit verify --from-export docs/runs/anon-vote.export.json --require-anchor`).
- **One wallet.** The live round's members are labels of one test wallet: it proves the protocol and the recount on chain, not unlinkability between real people.

## One thing we found

The first attempt paid all ten members' dues in one transaction with ten outputs, each with its own memo. A viewing key's wallet lists such a transaction as one row with one memo (`core/chain_zecd.py`, `entries_to_ledger`), so all 0.01 TAZ was credited to one member (M7), and the issuer correctly refused the other nine (`no_dues`). The dues were paid again one transaction each ([anon-vote-2026-12-20.txt](runs/anon-vote-2026-12-20.txt)). A fund that accepts batched payments would need per-output rows; until then one payment per memo.

## Commands

```bash
python -m tools anonvote demo            # the whole protocol offline, DEMO DATA
python -m tools anonvote page            # the live round from its export -> docs/club/anon.json (--check: compare only)
python -m tools retally anon             # the same round counted by separate code, PASS/FAIL per line
python -m pytest -q tests/test_rfc9474_vectors.py tests/test_anonvote.py tests/test_anon_round.py
```

How the live round was run: `infra/anon_live.py` (setup, issue, ballot with `--attack`, export, status); members' seeds, tokens and the issuers' private keys stay in the gitignored secrets folder under `infra/`, never in the repository.
