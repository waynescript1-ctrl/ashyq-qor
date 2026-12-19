# Reviewers drawn from a future block, opinions sealed until everyone has spoken

Two optional campaign rules for a fund with a review committee. Both use well-known patterns, implemented here from scratch: public randomness from the hash of a block that does not exist yet, and commit-then-reveal. Code: [core/draw.py](../core/draw.py) (the rule itself: `ReviewDrawRule` in [core/governance.py](../core/governance.py)). Tests: [tests/test_review_draw.py](../tests/test_review_draw.py), [tests/test_commit_reveal.py](../tests/test_commit_reveal.py). Memo grammar and test vectors: [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md) (`memo-review*`).

Both are off by default. Without them nothing changes: the run-2 audit gives `PASS: 8/8 checks`, `python -m tools club ccf --lang en` gives `AUDIT PASS 24/24`, and exports without the rule keep their bytes.

## 1. Reviewer draw (`review_draw`)

The rule names a committee (codes in the donor-code format, each with its own vote-key chain, [core/votekey.py](../core/votekey.py)), how many reviewers `k` each proposal gets, and a delay `d`:

```json
{"slug": "grants-q1", "review_draw": {"committee": ["05VA0QHP", "D2BXE6X9", "QKY61CPF", "RMKAVKJ9", "TNZTKPPY"], "k": 2, "delay": 6}}
```

1. The fund pins the proposal with its anchor memo `AQ1|slug|PROP|P<id>|<sha256>`, mined at block H (the first anchor counts; a later one does not move H).
2. Block H + d is mined. Its hash (as `getblockhash` prints it) is the seed. Nobody knew it at block H.
3. The proposal's `conflicted_codes` and `recipient_codes` are removed from the committee. Each remaining code gets the score `sha256("ashyq-qor/review-draw/1|<block hash>|<slug>|P<id>|<code>")`; the `k` lowest scores are the reviewers. Anyone recomputes this with the block hash alone:

```python
from core.draw import draw_reviewers
draw_reviewers("<hash of block H+d>", "grants-q1", 3, committee, 2, excluded=conflicted_and_recipient_codes)
```

4. A reviewer sends its opinion to the fund with its key, like a vote: `AQ1|slug|REVIEW|P<id>|<code>|approve|<level>.<key>` (or `veto`). Only the owner of the code's key chain can send it; the key level must rise, as for votes.

The audit (`python -m core.audit verify`, `python -m tools quarterly`) adds two lines per proposal of the campaign:

- **reviewers drawn from block hash**: the draw block, the start of its hash and the reviewers drawn. It passes while the draw block is not mined yet (nobody is drawn) and fails when the block is mined but its hash is not in the data, because then the draw cannot be recomputed.
- **review opinions only from drawn reviewers**: fails for an opinion of a committee member who was not drawn (`not_drawn`), who is excluded (`conflicted`), that was mined at or before the draw block (`before_draw`), on a proposal that is not pinned (`not_pinned`), or after the deadline (`late`). Such an opinion does not count. Memos anyone can send never fail the line: a code outside the committee (`not_committee`), a key that does not verify (`bad_key`), a key level that does not rise (`stale_key`, also when a vote or delegation of the code used that level), an unmined memo (`pending`). They are counted as "ignored".

A drawn reviewer's last opinion counts (earlier ones are `replaced`). The approve and veto counts are reported; they do not change the tally's status: what a fund does with a veto of its reviewers stays the fund's VETO memo (rule `zip1016`).

### Block hashes in the export

The offline audit reads chain rows from an export (`python -m core.audit export`). With the rule, the export also stores the campaigns' `review_rules` and `block_hashes`, `{"<height>": "<hash>"}`, for each draw block mined by the export's height; `--zecd` and `--ufvk` take them from the node (`getblockhash`). Exports without the rule have neither key. A block hash is public: compare it with any node or explorer. A changed hash in the file draws other reviewers, and the audit line prints the height and the hash, so the change shows (`tests/test_review_draw.py::test_tampered_block_hash_changes_the_draw_and_the_line_shows_it`). The fund file can declare the rule per campaign (`review_draw` next to `vote_rule`); `python -m tools quarterly --from-export FILE` takes it from the export or `--fund`.

## 2. Sealed opinions (`review_commit_reveal`)

Without sealing, the last reviewer to speak sees the others first. With

```json
"review_draw": {"committee": [...], "k": 2, "delay": 6, "review_commit_reveal": {"commit_blocks": 20, "reveal_blocks": 20}}
```

a drawn reviewer speaks twice (D = H + d):

1. **Commit**, mined in blocks D+1 .. D+`commit_blocks`: `AQ1|slug|RCOMMIT|P<id>|<code>|<sha256 hex>|<level>.<key>`, where the hash is of `AQ1-RC|<slug>|P<id>|<code>|<approve or veto>|<salt>` and the salt is 16 to 64 random letters and digits (`core.draw.commitment`). The first commitment of a code binds it.
2. The commit phase ends at the block of the last drawn reviewer's commitment, or at D+`commit_blocks` if one of them never commits.
3. **Reveal**, mined after that block and at most `reveal_blocks` later: `AQ1|slug|RREVEAL|P<id>|<code>|<opinion>|<salt>|<level>.<key>` (a higher key level than the commit).

The audit adds the line **sealed opinions revealed after the commit phase**. It fails for a reveal mined at or before the end of the commit phase (`reveal_early`; order inside one block is not visible with a viewing key, so the same block is early), after the window (`reveal_late`), one that does not open its own code's commitment (`reveal_mismatch`), a reveal with no commitment (`reveal_without_commit`), a commitment after the window (`commit_late`), and an open REVIEW memo (`unsealed`). Only `revealed` opinions count. Putting the code into the hashed string stops a reviewer from copying another reviewer's commitment and opening it with the other's salt (`tests/test_commit_reveal.py::test_attack_copying_another_reviewers_commitment`).

## Limits, honestly

- **A miner can withhold the draw block.** The miner who finds block H + d sees the draw first and can throw that block away and keep mining, at the cost of the block's reward, hoping the next hash at that height draws others. Nothing here stops it; it costs a reward per try and needs the attacker to be the one who finds that block. A beacon outside one miner's control (a drand round, several later blocks combined) would make this harder. Not done ([THREAT_MODEL.md](THREAT_MODEL.md), G14).
- **The fund can start over.** It can publish the same text again under a new proposal id and get a new draw. That is public (two ids, one text); the audit does not flag it.
- **A reviewer can commit and never reveal.** Commit-and-reveal cannot force an opening. Such codes are listed as `not_revealed` once the window has passed; they do not fail the audit.
- **A guessable salt breaks the seal.** The opinion has two values; a short or predictable salt lets anyone test both. The salt must be random.
- **One key chain per code.** Reviewer memos reveal keys of the code's chain like votes. The audit takes votes and delegations into account when it checks a reviewer memo's level, but the vote tally does not read reviewer memos, so a committee code should not also donate or vote.
- **Opinions are counted, not enforced.** The approve and veto counts are reported per proposal; the rule does not change a proposal's status or block a payout.
- **Not in the app yet.** The page, the bot and `/api/proposals` do not apply the rule; it is checked by `python -m core.audit` and `python -m tools quarterly`.
