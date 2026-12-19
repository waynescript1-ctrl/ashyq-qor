```
ZIP: Unassigned
Title: Memo Formats for Publicly Auditable Funds
Owners: Ashyq Qor contributors
Status: Draft (not submitted)
Category: Standards / Wallet
Created: 2026-12-17
License: MIT
Discussions-To: not yet opened
```

# Memo Formats for Publicly Auditable Funds

## Terminology

The key words "MUST", "MUST NOT", "SHOULD", "SHOULD NOT" and "MAY" are to be interpreted as
described in BCP 14 [RFC 2119, RFC 8174] when, and only when, they appear in all capitals.

- **Fund**: one Zcash account (one spending key) that receives donations for one or more
  campaigns and publishes its Unified Full Viewing Key (UFVK, ZIP 316).
- **Campaign**: a named purpose inside a fund, identified by a **slug**.
- **Donor code**: 8 Crockford base32 characters that a donor puts in a donation memo. It names a
  donation, not a person.
- **Vote key seed**: 16 Crockford base32 characters (80 bits) known only to the donor. The donor
  code is derived from it.
- **Proposal**: a spend the fund asks its donors to approve, with a deadline block height.
- **Anchor**: a memo the fund sends to itself that pins a proposal's text by its SHA-256 digest.
- **Row**: one transaction as the fund's viewing key shows it, in one direction: txid,
  direction (`in` or `out`), amount in zatoshi, block height (or none if unmined),
  confirmations, memo.
- **Tip**: the height of the most recent block the reader has seen.

## Abstract

This proposal defines a text format for Zcash memos sent to and from a fund that publishes its
viewing key: donations, spends (optionally under a proposal and one of its milestones), votes and
proposal anchors, plus two service memos that buy a plain-language report or a pre-vote brief. It
defines how donor codes are derived from a secret vote key so that public codes cannot be used to
vote by anyone else, and how anyone holding the viewing key computes the same tally. It gives
wallet recommendations for ZIP 321 payment links that carry such memos, privacy and security
considerations, a reference implementation and test vectors.

## Motivation

A shielded fund that publishes its UFVK lets anyone see every donation and every spend with its
memo, while the donors' own addresses and balances stay private. That is useful only if the memos
mean the same thing to every reader. Today each project invents its own text, so explorers and
wallets cannot show "donation to campaign X" or "spend under proposal 3", and an auditor needs
custom code per fund.

A shared format lets a donor check their own donation in any wallet that imports the key, lets an
explorer label rows, and lets two independent auditors get the same totals and the same vote
result from the same chain data. Voting needs one more piece: donor codes are public to every key
holder, so a vote must prove knowledge of something that is not public. A hash chain over a
secret seed does this without any new cryptography on chain.

Zcash's own development funding shows the same gap at a larger scale. ZIP 1014
(https://zips.z.cash/zip-1014) asks Dev Fund recipients for quarterly reports and conflict-of-interest
disclosure, but gives them no on-chain format. ZIP 2001 (https://zips.z.cash/zip-2001) created the
lockbox as a value pool with no way to withdraw, and ZIP 1015 (https://zips.z.cash/zip-1015) directs
12% of the block subsidy into it while stating that no disbursement mechanism is defined. ZIP 1016
(https://zips.z.cash/zip-1016) proposes a coinholder-controlled fund with votes, a review period, a
quorum, a key-holder veto and milestone payments, and ZIP 271 (https://zips.z.cash/zip-0271) moves the
lockbox balance to a 2-of-3 multisig. In all of them the link from a decision to a payment, and from a
payment to its milestone, is kept off chain. This draft is a small, memo-level piece of that link that
any fund can use today: a proposal's text pinned by hash, votes that anyone can recount, and spends
that name the proposal and the milestone they pay. It does not replace coinholder voting or
multisig custody.

The format is implemented in the Ashyq Qor project and exercised end to end on a private regtest
chain with real zecd wallets. Its known problems and open choices are listed under Open questions.

## Requirements

- Every memo MUST fit in one 512-byte memo field (ZIP 302) as UTF-8 text.
- A reader MUST NOT raise or stop on any memo: unknown or malformed memos are classified, not
  rejected.
- Two readers that follow this document MUST classify every memo identically, byte for byte;
  in particular, Unicode look-alikes MUST NOT produce a valid structural field.
- The tally MUST be a pure function of the fund's rows, the published proposals and the tip
  height, so anyone holding the viewing key can recompute it.
- A donor's vote MUST NOT be castable by someone who only knows the donor code, and a vote seen
  on chain MUST NOT be reusable by someone else.
- Nothing in a memo identifies a person unless the donor writes it there.

## Specification

### Memo encoding

An AQ1 memo is a UTF-8 string of at most 512 bytes. It is placed in the memo field as a ZIP 302
text memo: the UTF-8 bytes, padded with zero bytes to 512 bytes. Its first byte is `A` (0x41),
so it is always a text memo in ZIP 302 terms.

In a ZIP 321 payment link the memo is carried in the `memo` parameter as base64url without
padding of the same UTF-8 bytes (without the zero padding), as ZIP 321 requires.

### Versioning

The prefix `AQ1` names the format and its version. A future change that an AQ1 reader would
misread MUST use a different prefix (for example `AQ2`). AQ1 readers classify memos with any
other prefix as `foreign`. Adding a new marker (a new third field) is also a breaking change for
older readers (they would try to read it as a donor code and fail, giving `foreign`), which is
the safe outcome.

### Grammar (canonical form written by senders)

ABNF per RFC 5234, with `%s"..."` for case-sensitive strings (RFC 7405). Senders MUST produce
exactly this form.

```abnf
aq1-memo     = donation / spend / vote / anchor / deleg

donation     = prefix SEP slug SEP donor-code SEP [ text ]
spend        = prefix SEP slug SEP %s"OUT" SEP [ proposal-ref SEP [ milestone-ref SEP ] ] text
vote         = prefix SEP slug SEP %s"VOTE" SEP proposal-ref SEP donor-code SEP choice SEP level "." vote-key
anchor       = prefix SEP slug SEP %s"PROP" SEP proposal-ref SEP digest
deleg        = prefix SEP slug SEP %s"DELEG" SEP donor-code SEP ( donor-code / %s"none" ) SEP level "." vote-key
                                                     ; the two codes differ; "none" revokes

prefix       = %s"AQ1"
SEP          = %x7C                                  ; "|"

slug         = slug-end [ 0*46slug-mid slug-end ]   ; 1 to 48 characters
slug-end     = %x61-7A / DIGIT                       ; a-z 0-9
slug-mid     = slug-end / "-"

donor-code   = 8crockford
vote-key     = 16crockford
crockford    = DIGIT / %x41-48 / %x4A-4B / %x4D-4E / %x50-54 / %x56-5A
                                                     ; 0-9 and A-Z without I L O U:
                                                     ; 0123456789ABCDEFGHJKMNPQRSTVWXYZ

proposal-ref = %s"P" proposal-id
proposal-id  = %x31-39 0*8DIGIT                      ; 1 .. 999999999, no leading zero
milestone-ref = %s"M" %x31-39 [ DIGIT ]              ; M1 .. M99, only after a proposal-ref

choice       = %s"yes" / %s"no" / %s"abstain"           ; yes = for, no = against
level        = "0" / ( %x31-39 0*2DIGIT )            ; no leading zero; valid levels are 0..64

digest       = 64( DIGIT / %x61-66 )                 ; SHA-256, lower-case hex

text         = word *( SP word )                      ; single spaces, no leading or trailing space
word         = 1*text-char
text-char    = <any Unicode scalar value except U+0000 and characters for which
                Python's str.isspace() is true, encoded as UTF-8>
```

Additional rules for senders:

- The whole memo MUST be at most 512 bytes of UTF-8.
- A donation always has four fields: the separator before an empty note is still written
  (`AQ1|slug|CODE|`).
- `text` (the donation note or the spend receipt) MAY contain `|`; readers split only at the
  first three separators. A spend's receipt MUST NOT be empty.
- A spend without a proposal reference MUST NOT have a receipt that starts with `P` or `p`
  followed by digits, optional spaces or tabs, and `|`: readers would take it as a proposal
  reference. (The reference generator does not refuse such a receipt yet; see Open questions.)
- When a note or receipt is too long, a sender MAY cut it at a UTF-8 character boundary so the
  memo fits; it MUST NOT cut the structural fields.
- The structural fields (prefix, slug, markers, donor code, proposal reference, choice, level,
  vote key, digest) are plain ASCII.

Reviewer memos (optional campaign rule `review_draw`, below) are a separate grammar. They are
incoming memos like votes, and a reader that does not know them reads them as `foreign`:

```abnf
review-memo  = review / r-commit / r-reveal
review       = prefix SEP slug SEP %s"REVIEW" SEP proposal-ref SEP donor-code SEP opinion SEP level "." vote-key
r-commit     = prefix SEP slug SEP %s"RCOMMIT" SEP proposal-ref SEP donor-code SEP digest SEP level "." vote-key
r-reveal     = prefix SEP slug SEP %s"RREVEAL" SEP proposal-ref SEP donor-code SEP opinion SEP salt SEP
               level "." vote-key
opinion      = %s"approve" / %s"veto"
salt         = 16*64( DIGIT / ALPHA )                  ; chosen at random by the reviewer
```

The `r-commit` digest is SHA-256, in lower-case hex, of the ASCII string
`"AQ1-RC|" slug "|" proposal-ref "|" donor-code "|" opinion "|" salt`. Readers take these memos with
the same tolerance as votes (spaces and tabs around fields, case of the prefix, marker, slug, code,
opinion, digest and key), but the salt is compared byte for byte; anything else is not a reviewer memo.

Dispute memos (optional campaign rule `dispute_window`, below) are a separate grammar too: incoming
memos that reveal a vote key, read as `foreign` by a reader that does not know them:

```abnf
dispute-memo = dispute / resolve
dispute      = prefix SEP slug SEP %s"DISPUTE" SEP proposal-ref SEP donor-code SEP reason SEP level "." vote-key
resolve      = prefix SEP slug SEP %s"RESOLVE" SEP proposal-ref SEP donor-code SEP decision SEP seal-ref SEP
               level "." vote-key
reason       = %s"not_delivered" / %s"poor_quality" / %s"over_paid" / %s"wrong_recipient" /
               %s"false_report" / %s"conflict" / %s"other"
decision     = %s"uphold" / %s"reverse"
seal-ref     = %s"MOR1:" 64HEXLC ":" 64HEXLC / %s"none"   ; Mör seal txid : SHA-256 of the reasoning
HEXLC        = DIGIT / %x61-66
```

Readers take them with the same tolerance as votes (spaces and tabs around fields; case of the
prefix, marker, slug, code, reason, decision, `MOR1`, hex and key); hex is compared in lower case.
A `resolve` with `none` is a valid memo that names no seal. Anything else is not a dispute memo.

A spend's receipt MAY end with the seal of the last reporting period's public outputs (optional
campaign rule `payout_needs_period_seal`, below). It is the receipt's last word, written by the sender
in lower-case hex; it is part of `text` for every other reader:

```abnf
sealed-text  = [ text SP ] period-seal               ; the receipt of a spend that cites a period seal
period-seal  = %s"SEAL:" 64HEXLC ":" 64HEXLC          ; Mör seal txid : Merkle root of the period's manifest
```

A reader takes the reference only from the last word of the receipt (after a space, a tab, or the `|`
that ends a `milestone-ref`), case-sensitive (`SEAL` upper-case, hex lower-case), with trailing spaces
ignored; a `SEAL:` word anywhere else, in upper-case hex, or of the wrong length is ordinary text. It
takes 135 bytes (with its space), so a spend under a proposal that cites it still has at least 309
bytes for the receipt. A sender that cuts a long receipt cuts the text before it, never the seal word.

Size bounds that follow from the grammar, with a 48-character slug and a 9-digit proposal id:
a vote memo is at most 102 bytes (106 with `abstain`), a delegation 97 bytes, an anchor 133 bytes,
a dispute 117 bytes, a resolution 244 bytes; a donation leaves at least 450 bytes for
the note and a spend under a proposal at least 444 bytes for the receipt.

### Reading a memo (normative, more tolerant than the grammar)

Readers accept small variations people make when they type a memo by hand. A reader MUST apply
these steps in order and MUST give the result stated. "Trim" means removing leading and trailing
U+0020 and U+0009 only; "Unicode trim" means removing leading and trailing characters for which
`str.isspace()` is true.

1. **Field bytes to text.** Given the 512 memo field bytes: if the first byte is 0xF5 or higher,
   the memo is not text (ZIP 302); the result is `empty`. Otherwise remove trailing zero bytes and
   decode UTF-8. (The reference implementation replaces invalid sequences with U+FFFD; see
   Open questions.)
2. Unicode-trim the text. If nothing is left, the result is `empty`.
3. If the text is longer than 512 bytes of UTF-8 it did not come from a memo field; the result
   is `foreign`.
4. Split the text at the first three `|` into at most four parts. If there are fewer than three
   parts, or any of the first three parts contains a non-ASCII character, the result is
   `foreign`.
5. The trimmed first part, upper-cased, MUST be `AQ1`; otherwise `foreign`.
6. The trimmed second part, lower-cased, is the slug; it MUST match `slug`; otherwise `foreign`.
7. The trimmed third part is the marker. The fourth part, Unicode-trimmed, is the rest (empty if
   there is no fourth part).
8. **Spend.** If the marker upper-cased is `OUT`: if the rest matches
   `[Pp] proposal-id *(SP/HTAB) "|" *(SP/HTAB) receipt`, the result is a spend under that
   proposal with that receipt (Unicode-trimmed); otherwise a spend with the rest as receipt
   (which MAY be empty when read). A milestone is not a separate field for this step: it stays at
   the start of the receipt and is read by the tally (Spends under a proposal).
9. **Vote.** If the marker upper-cased is `VOTE`: the rest MUST be ASCII and split at every `|`
   into exactly four trimmed fields: a proposal id with an optional `P`/`p`; a donor code
   (normalised as in step 11); a choice, in any case: `yes` or `for` (read as `yes`), `no` or
   `against` (read as `no`), or `abstain`; and, after upper-casing,
   `1*3DIGIT "." 16crockford` (level 0..999, the key itself is not normalised). Otherwise
   `foreign`.
10. **Anchor.** If the marker upper-cased is `PROP`: the rest MUST be ASCII and split at every
    `|` into exactly two trimmed fields: a proposal id with an optional `P`/`p`, and exactly 64
    lower-case hex digits (upper-case hex is `foreign`). Otherwise `foreign`.
10a. **Delegation.** If the marker upper-cased is `DELEG`: the rest MUST be ASCII and split at every
    `|` into exactly three trimmed fields: a donor code (normalised as in step 11); either `none` in
    any case (a revocation) or a second donor code, normalised, different from the first; and the
    level and key as for a vote. Otherwise `foreign`.
11. **Donation.** Otherwise the marker is read as a donor code: upper-case it, map `I` and `L`
    to `1` and `O` to `0`, remove `-` and spaces. The result MUST be 8 Crockford characters, or
    9 where the 9th is the Crockford check symbol of the first 8 (below) and matches. Otherwise
    `foreign`. The rest is the note (MAY be empty, and the fourth field MAY be missing).

Readers SHOULD keep the exact memo text for display and audit, and SHOULD show the note and
receipt with control, format (including bidi and zero-width), surrogate, private-use and
unassigned characters (Unicode categories Cc, Cf, Cs, Co, Cn) removed and whitespace collapsed.

### Donor codes and their alphabet

Crockford base32: `0123456789ABCDEFGHJKMNPQRSTVWXYZ` (no `I`, `L`, `O`, `U`). A code has 8
characters (40 bits). When a donor code is generated without a vote key (no voting), it MUST be
drawn from a cryptographically secure random source and MUST NOT be derived from any identifier
of the donor. With voting it is derived from the vote key seed (next section).

Optional check symbol for printed codes: interpret the 8 characters as a big-endian base-32
number `v`; the check symbol is `(CROCKFORD + "*~$=U")[v mod 37]`. A reader that accepts a 9th
character MUST verify it.

A sender SHOULD use a fresh code for every payment request. Reusing a code links the donations
that share it (Privacy considerations).

### Vote keys: a hash chain over a secret seed

```
crockford(b)   big-endian base32 of the bytes b (len(b)*8 divisible by 5), Crockford alphabet
seed           16 Crockford characters (80 random bits), kept by the donor only
step(k)        = crockford( SHA-256( "AQ1-vote-step|" || ASCII(k) )[0..10) )      -> 16 chars
key(seed, j)   = step^(64 - j)(seed)                     for j = 0 .. 64  (CHAIN_LEN = 64)
donor_code     = crockford( PBKDF2-HMAC-SHA256( P = ASCII(key(seed, 0)),
                                                S = "AQ1-donor-code",
                                                c = 100000, dkLen = 5 ) )          -> 8 chars
```

`key(seed, 64)` is the seed itself, and `step(key(seed, j)) = key(seed, j - 1)`. A vote at level
`j` reveals `key(seed, j)`. Anyone verifies it by computing `step^j` of the revealed key and
checking that its PBKDF2 output is the donor code. Going from level `j` to `j + 1` requires a
SHA-256 preimage, so a revealed key cannot be turned into a fresh one. Each donor can vote up to
65 times (levels 0..64) across all proposals.

The seed SHOULD be generated on the donor's device and SHOULD NOT be sent to any server; a
service that builds vote links needs only the key being revealed. The seed MAY be shown as
`XXXX-XXXX-XXXX-XXXX`; readers of a typed key apply the same normalisation as for donor codes
(upper case, `I`/`L` to `1`, `O` to `0`, no `-` or spaces) before use.

### Proposals and anchors

A proposal has the fields `id` (positive integer), `campaign_slug`, `title_kk`, `title_ru`,
`title_en`, `amount_zat`, `recipient`, `deadline_height`, `created_at`, and optionally
`quorum_bps` (0..10000), `disclosure_kk`, `disclosure_ru`, `disclosure_en` (a conflict-of-interest
statement, at most 600 characters each) and `milestones` (a list of at most 12 objects with
`title_kk`, `title_ru`, `title_en` and `amount_zat`, adding up to `amount_zat`). The title fields are the reference implementation's three languages; a
different deployment would change the field set, and with it every digest (Open questions).

Its digest is the lower-case hex SHA-256 of the UTF-8 bytes of its canonical JSON: all fields
except `created_at`, and without each of `quorum_bps`, `disclosure_*` and `milestones` when it is 0
or empty (so digests of proposals written before these fields existed do not change); keys sorted; separators `", "` and
`": "`; non-ASCII characters written as themselves, not escaped. (This is Python's
`json.dumps(doc, sort_keys=True, ensure_ascii=False)`.)

The reference implementation also reads two optional lists of donor codes, each entering the digest
only when not empty: `recipient_codes` (codes the recipient controls) and `conflicted_codes` (codes of
voters or committee members with a declared conflict of interest on this proposal). Votes of those
codes are flagged, and a fund MAY declare a campaign rule that does not count them.

The fund anchors a proposal by sending `AQ1|<slug>|PROP|P<id>|<digest>` to an address of its own
account. Only rows in the `out` direction count as anchors (anyone can send an `in` row with any
memo, but only the spending key creates an outgoing transaction). Among confirmed outgoing
anchors for a (slug, id), in chain order (block height, then txid), the first one is **the anchor**
and it binds: the text, and so the deadline inside it, is the one it pins. A later anchor with the same
(slug, id) is a re-pin: a reader MUST NOT use it for the text or the deadline and SHOULD report it
(an error if its digest differs from the first, a warning if it is the same), so a fund cannot change
what donors voted on by pinning another text later. Flags: `not_anchored` (none), `anchor_mismatch`
(the first anchor names a different digest than the published text), `anchored_late` (the first
anchor was mined above `deadline_height`). A fund SHOULD anchor before voting opens.

### Rows and directions

A reader MUST classify memos by direction:

- `donation`, `vote` and `deleg` memos count only on `in` rows.
- `spend` and `anchor` memos count only on `out` rows.
- Any other combination, a `foreign` or `empty` memo, or a slug the fund did not publish is
  `other`: the amount still counts in the totals, but the row gives no vote weight and no
  proposal link.
- The amount of a row is what the chain shows: for `in`, the sum of the notes the account
  received in that transaction; for `out`, everything that left the account including the fee.
  It is never the amount a payment link asked for.
- A transaction the account sends only to itself (such as an anchor) MUST appear as one `out` row
  whose amount is the fee and whose memo is the memo sent, and MUST NOT appear as an `in` row.
  Otherwise the fund could give its own codes vote weight, and the published balance would not
  match the wallet.

### Tally rules

Inputs: the published proposals, all rows of the fund's account, and the tip height. A row is
**confirmed** when it has a block height and at least one confirmation.

**Weight.** The weight of a donor code for proposal P is the sum of the amounts of confirmed
`in` rows with a `donation` memo naming P's campaign and that code, mined at a height
`<= P.deadline_height`. Votes, spends and donations to other campaigns give no weight.

**Order.** Vote rows are processed in order of (block height, txid), where txid is the
lower-case hex string as the wallet reports it; unmined rows come last. A `deleg` row reveals a key
in the same way, so for steps 1 to 5 below it is a vote row too (its content is the delegate
instead of a proposal and a choice); it never gets a status from step 6 on.

**Vote status.** For each vote row in order, the first matching status applies:

1. `pending` - the row is not confirmed.
2. `no_weight` - the code has no confirmed donation in any campaign (checked before the slow key
   check, so junk votes are cheap to reject).
3. `bad_key` - `verify(key, level, code)` fails (level outside 0..64 fails too).
4. `stale_key` - `level` is not greater than the highest level of any earlier verified vote of
   this code, on any proposal (replay protection).
5. From here on the vote's level becomes the code's highest verified level, even if the vote
   does not count below.
6. `unknown_proposal` - no published proposal has this id.
7. `wrong_campaign` - the memo's slug differs from the proposal's campaign.
8. `late` - mined above `deadline_height`.
9. `no_weight` - the code's weight for this proposal is 0.
10. `counted` - otherwise. An earlier `counted` vote of the same code on the same proposal
    becomes `replaced`: one code, one vote per proposal, the last one wins.

**Result.** `yes_zat` and `no_zat` are the sums of the weights of the counted votes by choice
(`yes` is "for", `no` is "against").
`eligible_zat` is the total weight of all codes for the proposal's campaign at height
`min(tip, deadline_height)`. With `quorum_bps > 0`,
`quorum_zat = ceil(eligible_zat * quorum_bps / 10000)`.

- `open` while `tip < deadline_height`.
- Otherwise: `no_votes` if no vote was counted; else `approved` if `yes_zat > no_zat`, else
  `rejected`; then `no_quorum` if `yes_zat + no_zat < quorum_zat`.
- **Abstain.** By default an `abstain` vote is not a vote: it gets no status and changes nothing
  except the code's key level (step 5). A fund MAY declare a campaign rule under which abstain is
  a vote: then it is `counted` like the others and summed as `abstain_zat`, never toward the
  majority (`approved` still needs `yes_zat > no_zat`), and toward the quorum only if the rule
  says so (`yes_zat + no_zat + abstain_zat < quorum_zat` is then `no_quorum`). The words `for`
  and `against` are accepted from hand-typed memos; senders write `yes` and `no` so that readers
  of the earlier text of this draft read the same votes.
- **Delegation (optional campaign rule).** Without the rule a `deleg` row hands nothing over; its
  key still raises the code's level (step 5), so a revealed key cannot be reused in a vote. With it,
  for a proposal P: among the `deleg` rows of P's campaign that passed steps 1 to 5 and were mined
  at or below `P.deadline_height`, the last one of each code decides (`none` removes it; rows above
  the deadline change nothing for P). The delegator's weight (capped like its own vote would be) is
  added to the delegate's own `counted` vote on P, if there is one; a `counted` vote of the
  delegator on P overrides its delegation; weight handed to a delegate never moves on to the
  delegate's own delegate (one level, no chains). A delegate that has no weight of its own counts
  only with delegated weight.
- A reader MAY require an anchor: then an `approved` proposal without an anchor, or with
  `anchor_mismatch` or `anchored_late`, becomes `not_anchored`.
- **Finality.** The result is `finalized` once `tip >= deadline_height + 10`. Before that a
  reorganisation can still change it; readers MUST roll back rows above a lower tip and recount.

**Spends under a proposal.** An `out` row with memo `OUT|P<id>|...` is listed under
proposal `<id>`. It is flagged `wrong_campaign` if its slug differs from the proposal's
campaign, `before_deadline` if the proposal is still `open`, and `not_approved` if the proposal
ended in any status other than `approved`. A spend under an approved proposal is flagged
`before_deadline` if mined at or below `deadline_height`, and `before_finality` if mined at or
below `deadline_height + 10` (an unmined spend counts as mined at tip + 1): it was paid before
the result was final. Unflagged confirmed spends add up to `spent_zat`;
if `spent_zat > amount_zat` the proposal is flagged `over_amount`.

**Milestones.** If the receipt of a spend under a proposal matches
`[Mm] %x31-39 [DIGIT] *(SP/HTAB) "|" *(SP/HTAB) note`, the spend names milestone `n` and its note is
the rest. A milestone number above the proposal's number of milestones is flagged
`unknown_milestone` and not counted (this check comes right after `wrong_campaign`). An unflagged
confirmed spend adds to its milestone's `spent_zat` as well; if any milestone's `spent_zat` exceeds
its `amount_zat` the proposal is flagged `over_milestone`. `M0`, three digits, or `M<n>|` without a
proposal reference are not milestones: they stay part of the receipt. Flags record what happened;
the chain cannot stop a fund from spending.

**Sealed milestone reports (optional campaign rule `milestone_needs_seal`).** A fund MAY declare that
a milestone payout counts only after the milestone's report was sealed with a time-stamping memo of
the Mör format (`MOR1|<root>|B<n>`, a Merkle root over document commitments, sent by a sealer wallet).
The spend's receipt then names the seal as a word of its own, in lower-case hex:
`MOR1:<seal txid>:<document commitment>`, for example
`AQ1|slug|OUT|P1|M1|MOR1:975cd7e7...c080:33c31e74...d6fa report`. It uses 134 of the receipt's bytes;
the first such word counts. Under the rule, a reader holding the Mör proof file of that commitment and
the sealer's seal transactions (txid, height, memo) MUST flag a milestone payout
`paid_without_sealed_report`, and not count it, unless: the proof's path rebuilds its root from the
commitment (RFC 9162 inclusion proof); the proof names the same seal txid; that transaction's memo is
`MOR1|<that root>|B<proof size>`; it was mined at a height below the payout's; and no other
(proposal, milestone) was paid earlier, in chain order, against the same commitment. The check comes
after `paid_without_report`. Without the rule the word is ordinary receipt text. The seal list is the
sealer's export; a reader who does not trust it confirms the txid and height with the sealer's
viewing key. Reference: `core/audit_seal.py`, [SEALED_MILESTONES.md](SEALED_MILESTONES.md).

**Reviewer draw and sealed opinions (optional campaign rule `review_draw`).** A fund MAY publish, per
campaign, a committee (a list of codes, each with its own vote-key chain), a number `k` and a delay
`d` >= 1. A proposal's pin height H is the height of its first anchor. Its reviewers are drawn from
the hash of block H + d, written as nodes print it (`getblockhash`, 64 hex characters, compared in
lower case): codes of the proposal's `conflicted_codes` and `recipient_codes` are removed first; each
remaining committee code gets the score SHA-256 of the ASCII string
`"ashyq-qor/review-draw/1|" block-hash "|" slug "|" proposal-ref "|" donor-code`; the `k` codes with
the lowest scores (ties by code) are drawn. A reviewer memo counts only if its key passes the vote-key
rules for its code (votes, delegations and reviewer memos of a code share one chain: the level MUST
be above every level of the code in earlier blocks; in one block only the highest level can count, and
none if that level appears with different content). Readers MUST ignore, without failing anything,
reviewer memos of codes outside the committee and memos whose key does not pass. For an
authenticated committee code a reader MUST flag: `conflicted` (an excluded code), `not_pinned` (no
anchor), `before_draw` (mined at or below H + d), `not_drawn`, and, without commit and reveal, `late`
(after the deadline). Without commit and reveal, a drawn reviewer's last `review` counts.
With `review_commit_reveal` (`commit_blocks` c > 0 and `reveal_blocks` r > 0) only `r-commit` and
`r-reveal` count: a `review` is `unsealed`; a commit mined above H + d + c is `commit_late`; the first
commit of a code binds it (later ones are `duplicate`). The commit phase ends at the highest block of
the drawn reviewers' first commits if every drawn reviewer committed by H + d + c, else at
H + d + c. A reveal is `reveal_without_commit` with no commit of its code, `reveal_early` when mined at
or below the end of the commit phase (order inside a block is not visible with a viewing key),
`reveal_late` when above that end + r, and `reveal_mismatch` when it does not open its own code's
commitment. A commitment never opened is listed, not flagged. Nobody, the fund included, knows the
hash of H + d when the anchor is sent, and a later anchor of the same proposal does not move H. The
miner of block H + d can withhold a found block and try again, at the cost of its reward (see
[THREAT_MODEL.md](THREAT_MODEL.md)). Reference: `core/draw.py`, [REVIEW_DRAW.md](REVIEW_DRAW.md).

**Disputes after a payout (optional campaign rule `dispute_window`).** A fund MAY publish, per
campaign, a window of `blocks` >= 1, a committee (codes, each with its own vote-key chain) and a
threshold: `threshold_bps` of the weight that could dispute and/or an absolute `threshold_zat`. A
payout is a spend under a proposal that the tally counted (no flag), mined at height h. A `dispute`
memo counts for the proposal's latest payout whose window h+1 .. h+`blocks` holds its block, if its key
passes the vote-key rules (votes, delegations, disputes and resolutions of a code share one chain) and
its code has weight: confirmed donations to the campaign mined at or below h, capped by the campaign's
per-code cap if any. Only the first counted dispute of a code per payout counts (`duplicate` after
it). Readers MUST ignore, without failing anything, disputes of codes without weight (`not_donor`),
mined in no payout's window (`late`, `no_payout`), or whose key does not pass. When the counted weight
reaches max(`threshold_zat`, ceil(eligible weight × `threshold_bps` / 10 000), 1), the eligible weight
being every code's capped weight at h, the payout is `disputed` from that block. A later payout of the
same proposal mined in a block after that one, while the dispute is open, MUST be flagged
`paid_during_dispute` and not counted. A `resolve` memo counts only from a committee code whose key
passes, mined after the block in which a payout of the proposal became disputed; it closes the
earliest such open dispute. Its `seal-ref` MUST name a Mör seal of the written reasoning that checks
as for `milestone_needs_seal` (inclusion path to the root, the root in that seal transaction's memo,
the seal mined below the resolution); otherwise it is `unsealed`, flagged, and closes nothing. A
resolution by a committee code in the proposal's `conflicted_codes` or `recipient_codes` is
`conflicted`, flagged, and closes nothing. `uphold` lifts the hold for payouts in later blocks;
`reverse` keeps every later payout of the proposal flagged `paid_after_reverse`. The tally's status,
votes and earlier payouts are never changed by disputes; they are added next to them. Reference:
`core/disputes.py`, [DISPUTES.md](DISPUTES.md).

**Payouts cite the last period seal (optional campaign rule `payout_needs_period_seal`).** A fund MAY
publish, per campaign, its reporting periods: a label and the block heights `from`..`to` (inclusive,
not overlapping) that its quarterly report covers, the report being named
`quarterly-<from>-<to>.md`. At the end of a period the fund seals the period's public outputs as one
Mör batch (one memo `MOR1|<root>|B<n>`) and publishes a manifest: each file's SHA-256, salted
commitment, Merkle proof, the root, the seal txid and its block, plus the sealer's exported seal
list. Under the rule every spend of the campaign (under a proposal or not) mined at a height h above
the `to` of some period MUST end its receipt with `SEAL:<seal txid>:<root>` of the last period
whose `to` is below h, and a reader MUST flag it `paid_without_period_seal` (a spend under a proposal
is then not counted; the check comes after `paid_without_sealed_report`) unless: the txid and root are
those of that period's manifest (another period's seal is `other_period`, a seal of no period
`wrong_seal`, another root `root_mismatch`); every file of the manifest matches its bytes and its
proof rebuilds the root, and the period's quarterly report is among them; the seal list holds that
txid with the memo `MOR1|<root>|B<leaves>`, mined at the manifest's block, above `to`; the seal was
mined below h (`sealed_after_payment`); and every earlier period is sealed the same way below h
(`earlier_period_unsealed`). A spend at or below the first period's `to` needs no seal. The periods
are declared by the fund, not read from the seals, so a period that was never sealed still ends.
Without the rule the word is ordinary receipt text. The seal list is the sealer's export; a reader
who does not trust it confirms the txid and height with the sealer's viewing key. Reference:
`core/audit_seal.py` (`PeriodSeals`), [SEALING.md](SEALING.md#payouts-cite-the-last-seal).

**Vote payment.** A vote is a shielded payment to a fund address with the vote memo. The
reference implementation asks for 10 000 zatoshi. The tally does not depend on the vote's
amount; its coins are part of what the fund received.

### Wallet recommendations for ZIP 321 links with memos

These are recommendations for any wallet; they are not specific to AQ1.

1. **Never drop a memo silently.** A wallet that cannot carry the `memo` of a link SHOULD refuse
   the link or show a clear warning before the payment, not pay without it. A memo is often the
   only way the recipient can match the payment.
2. **Show the decoded memo before sending**, as text, on the confirmation screen, distinct from
   the address and the label. If the memo is not valid UTF-8 or not a ZIP 302 text memo, say so.
3. **Do not render control, bidi or zero-width characters** from a memo or label as formatting.
   Show them escaped or drop them, so a memo cannot disguise what it says.
4. **Keep the memo editable only on purpose.** If the user edits a memo that came from a link,
   show that it no longer matches the request.
5. **Refuse what you do not support**, as ZIP 321 requires for `req-` parameters; and refuse
   multi-recipient links (`address.1=`) explicitly rather than paying only the first recipient.
6. **Say who can read it.** For a payment to an address whose owner has published a viewing key,
   the memo and amount are public. A wallet MAY recognise an `AQ1|` memo and show "donation to
   campaign X, code Y" or "vote yes on proposal N", but MUST still show the raw text.
7. **Senders of links** SHOULD use one recipient, lower-case parameter names, a canonical amount,
   unpadded base64url, and no empty `label=`/`message=`, since some wallets refuse these even
   where ZIP 321 allows them.

### Service memos: paid report and pre-vote brief

A service that sells a plain-language report of a fund's books (or a brief of one proposal before a
vote) is paid to its own shielded address with one of these memos. They are not AQ1 fund memos:
they contain no `|`, so an AQ1 reader classifies them as `foreign` and they never count as a
donation or a vote of any campaign.

```abnf
service-memo = report / brief
report       = %s"AQ1" SP %s"RPT" SP slug SP lang SP nonce
brief        = %s"AQ1" SP %s"BRF" SP slug ":" proposal-ref SP lang SP nonce
lang         = %s"kk" / %s"ru" / %s"en"
nonce        = 10crockford                           ; 50 random bits, one per quote
```

Reading: decode the memo field as in step 1 above and Unicode-trim it. The text MUST be ASCII and
at most 120 characters, and MUST match, case-insensitively, `AQ1`, the word `RPT` or `BRF`, and
three more fields, all separated by one or more spaces or tabs. Then: the target is lower-cased; for
`BRF` it MUST be `slug ":" ["P"/"p"] proposal-id`, for `RPT` it MUST be a `slug`; the language is
lower-cased and MUST be `kk`, `ru` or `en`; the nonce is upper-cased with `I` and `L` mapped to `1` and
`O` to `0` and MUST then be 10 Crockford characters. Anything else is not a service memo. The amount
asked for in the reference implementation is 100 000 zatoshi; how underpayment, top-ups and repeats
of a nonce are handled is service policy, not part of this format.

## Privacy considerations

**What a published UFVK reveals.** Anyone holding the fund's UFVK sees, for that account, forever
and including the past: every received note (amount, block height, memo), every outgoing note
(amount, recipient address and memo, recovered with the outgoing viewing key), fees and timing.
A UFVK cannot be revoked; the only way to stop future visibility is to move the money to a new
account. The data directory of a watch-only wallet holds this decrypted history. A fund MUST
therefore use a dedicated account that has never held private activity, and SHOULD publish the
birthday height next to the key so auditors scan from the right place.

**What it does not reveal.** Donors' addresses, balances and other transactions. A donation
shows that some shielded note of that amount arrived with that memo, not who sent it. A
viewing-key holder also cannot prove who sent a payment.

**Linkability of donor codes.**
- Codes from different seeds are unlinkable to each other. A donor who reuses a code (or a
  seed) links those donations publicly.
- A vote links its code's donations to a choice, and its level hints at how many times that
  code has voted before.
- Amount and timing can identify a donor in a small fund, or to anyone who knows when and how
  much they gave. Senders SHOULD tell donors that the note is public and SHOULD NOT suggest
  writing a name.
- A service that issues codes (web page, bot) learns request timing and network metadata. It
  SHOULD NOT store any link between a code and a person, and SHOULD generate the seed on the
  donor's device.

**Light servers.** A watch-only wallet in light mode reveals its IP and timing to the server. An
auditor who wants to avoid that runs their own node.

## Security considerations

- **Forged votes.** Donor codes are public to every key holder, so a vote has to reveal a key of
  the code's hash chain. Brute-forcing a different base key that maps to a 40-bit code costs
  about 2^40 PBKDF2 evaluations of 100 000 iterations each. That is acceptable for testnet
  amounts; for mainnet a longer code or a memory-hard function SHOULD be considered.
- **Replay.** A revealed key is accepted once: later votes of the code need a higher level. A
  copy of a vote seen in the mempool can be mined in the same block and win the txid order once;
  the donor recovers by voting again at the next level, which the copier cannot produce.
- **Fund edits a proposal.** The anchor pins the digest on chain before voting; mismatches and
  late anchors are flagged.
- **Fund ignores the vote.** Votes are a public mandate, not a multisig: a spend against the
  result is flagged (`not_approved`, `over_amount`), not prevented. Binding spends needs
  threshold custody (for example FROST) outside this format.
- **Fund votes for itself.** Self-transfers never become `in` rows, so the fund cannot create
  weight by paying itself. It can still donate from another wallet like anyone else.
- **Delegation.** A `deleg` memo needs the delegator's key, like a vote, so a public code cannot be
  delegated by someone else, and a copy of it in the same block cancels it (the donor recovers at the
  next level). A delegate that votes twice counts once (one vote per code); a delegation mined after
  the deadline does not change that proposal. A delegate is trusted with the weight: delegation makes
  vote buying cheaper to check, because a delegate's vote is public. A delegate's total weight is not
  capped by a per-code cap.
- **Reviewer draw.** The draw uses a block that does not exist when the proposal is pinned, so the
  fund cannot choose it; the miner of that block can withhold it, at the cost of its reward. A fund
  that re-publishes a proposal under a new id after an unwelcome draw gets a new draw, in public. A
  reviewer can commit and then never reveal (a commit-and-reveal scheme cannot force an opening);
  readers list such commitments. Reviewer codes SHOULD NOT be used to donate or vote, because a
  reviewer memo and a vote of the same code share one key chain.
- **Disputes.** A dispute needs the donor's key, so nobody disputes with someone else's weight;
  the threshold is weight, so many tiny donations do not hold a payout cheaply. A committee that never
  resolves leaves the hold in place and visible in every audit; nothing forces it to act, and nothing
  forces the fund to respect the hold (a payout during it is flagged, not prevented).
- **Spam.** Votes are memos anyone can send. Codes without any confirmed donation are rejected
  before the PBKDF2 check; key checks SHOULD be cached.
- **Confusables.** Structural fields are ASCII only, so a full-width `Ａ`, a Kelvin sign or a
  dotless `ı` never produce a valid field after case folding.
- **Oversized or truncated memos.** A text longer than one memo field is `foreign`. A wallet
  that truncates a memo produces `foreign` or a shorter note, never a different code.
- **Self-reported receipts.** The chain proves that a spend happened, its amount and its memo,
  not what was bought. A future version MAY carry a hash of the receipt document.
- **Reorganisations.** Results are final only after `deadline_height + 10`; readers recount
  after a rollback.
- **Slugs are per fund.** A slug means something only inside one fund's account; the same slug
  in another fund's memo is unrelated.

## Reference implementation

In this repository (MIT):

| Part | File |
|---|---|
| Memo grammar, reading, donor codes, check symbol | `core/memo.py` |
| Abstain, conflicts of interest, delegation (optional campaign rules) | `core/governance.py` (`VoteRule`, `conflicted_codes`, `_apply_delegations`) |
| Vote-key hash chain and PBKDF2 donor codes | `core/votekey.py` (Python), `web/votekey.js` (browser, same vectors) |
| Proposal digest, tally, anchors, spends under proposals | `core/governance.py` |
| Row classification by direction | `core/sync.py` (`classify_tx`), `core/chain_zecd.py` (self-transfers) |
| ZIP 321 links, base64url memo, wallet compatibility checks | `core/zip321.py` |
| Independent audit from viewing-key rows | `core/audit.py` |
| Milestones of a spend under a proposal | `core/governance.py` (`_MILESTONE_RE`, `tally_all`) |
| Reviewer draw, reviewer memos, commit and reveal (optional campaign rule `review_draw`) | `core/draw.py`, rule `ReviewDrawRule` in `core/governance.py` |
| Disputes after a payout, sealed resolutions (optional campaign rule `dispute_window`) | `core/disputes.py`, rule `DisputeRule` in `core/governance.py`, memos `dispute_memo`, `resolve_memo`, `parse_dispute_memo` in `core/memo.py` |
| Service memos (paid report, pre-vote brief) | `core/paid_report.py` (`report_memo`, `brief_memo`, `parse_paid_memo`) |
| A new fund's configuration (campaign, presets) | `tools/newfund.py` ([ADOPT.md](ADOPT.md)) |

Commands:

```bash
pytest tests/test_zip_draft_vectors.py          # the aq1-* vectors on this page, against core/
pytest tests/test_memo_vectors.py               # the memo-* vectors (milestones, service memos)
pytest tests/test_review_draw.py tests/test_commit_reveal.py   # the memo-review* vectors, draw, commit, reveal
pytest tests/test_disputes.py                    # the memo-dispute* vectors, disputes, hold, sealed resolutions
pytest tests/unit/test_memo.py tests/unit/test_governance.py tests/unit/test_zip321.py
python -m tools redteam                          # forged, replayed, late, confusable and oversized memos
python -m core.audit verify --mock               # recompute totals and tallies from rows only
```

## Test vectors

Generated with the reference implementation (`core.memo`, `core.votekey`, `core.governance`,
`core.zip321`) and checked by `tests/test_zip_draft_vectors.py`, which reads the blocks below
from this file. One JSON object per line.

`aq1-encode`: a sender function, its arguments, the memo it produces, its UTF-8 length, and the
ZIP 321 `memo` parameter value.

`aq1-parse`: a memo (text, or `memo_hex` of the bytes, zero-padded to `pad_to`) and what a reader
gets. Fields not listed are empty. `repeat_x` appends that many `x` to `memo`; `text` `x*N` means
N times `x`.

`aq1-votekey`, `aq1-verify`: the hash chain for a published test seed (never use it for real).

`aq1-digest`: a proposal, its digest and its anchor memo.

`aq1-check-symbol`: Crockford check symbols.

`memo-milestone`: a spend memo, what an AQ1 reader gets, and the milestone the tally reads from its
receipt (`milestone` absent: not a milestone; `note`: the receipt without the milestone label).
Checked by `tests/test_memo_vectors.py`.

`memo-vote-choice-encode` and `memo-vote-choice`: three-way votes (for / against / abstain): what a
sender writes for each word, and what a reader gets (`choice` is always `yes`, `no` or `abstain`).
Checked by `tests/test_memo_vectors.py`.

`memo-deleg-encode` and `memo-deleg`: delegation memos as the sender writes them (`null`: revoke)
and what a reader gets (`delegate` null: a revocation). Checked by `tests/test_memo_vectors.py`.

`memo-review-encode` and `memo-review`: reviewer memos as the sender writes them (the commit's
`args` hold `<commitment>`, replaced by the digest of `commit_of`) and what a reviewer-memo reader gets
(`review_kind` null: not a reviewer memo). An AQ1 fund reader gets `foreign` for every one of them.
`memo-review-draw`: a block hash, a committee, `k`, the excluded codes and the codes drawn, with each
code's score. Checked by `tests/test_review_draw.py`.

`memo-dispute-encode` and `memo-dispute`: dispute and resolution memos as the sender writes them (a
`null` seal writes `none`) and what a dispute-memo reader gets (`dispute_kind` null: not a dispute
memo; `word`: the reason or the decision; `seal`: the seal field). An AQ1 fund reader gets `foreign`
for every one of them. Checked by `tests/test_disputes.py`.

`memo-period-seal-encode` and `memo-period-seal`: spends that cite the seal of the last period
(`spend_memo(..., period_seal=[txid, root])`) and what a reader takes as the reference (`seal` null:
the receipt cites no period seal; the memo is an ordinary spend either way). The seal is the fund's
real 2026-Q4 seal ([seals/2026-Q4/manifest.json](seals/2026-Q4/manifest.json)). Checked by
`tests/test_period_seal.py`.

`memo-service-encode` and `memo-service`: service memos as the sender writes them, and what a
service reader gets (`result` null: not a service memo; `aq1_kind`: what an AQ1 fund reader gets for
the same text). Checked by `tests/test_memo_vectors.py`.

```json aq1-encode
{"fn": "donation_memo", "args": ["baspana-almaty", "7kq2-m9xd", ""], "kwargs": {}, "memo": "AQ1|baspana-almaty|7KQ2M9XD|", "bytes": 28, "zip321_memo": "QVExfGJhc3BhbmEtYWxtYXR5fDdLUTJNOVhEfA"}
{"fn": "donation_memo", "args": ["baspana-almaty", "7KQ2M9XD", "  for   the\nshelter "], "kwargs": {}, "memo": "AQ1|baspana-almaty|7KQ2M9XD|for the shelter", "bytes": 43, "zip321_memo": "QVExfGJhc3BhbmEtYWxtYXR5fDdLUTJNOVhEfGZvciB0aGUgc2hlbHRlcg"}
{"fn": "donation_memo", "args": ["auyl-mektep", "05VA0QHP", "Мысықтарға сәлем"], "kwargs": {}, "memo": "AQ1|auyl-mektep|05VA0QHP|Мысықтарға сәлем", "bytes": 56, "zip321_memo": "QVExfGF1eWwtbWVrdGVwfDA1VkEwUUhQfNCc0YvRgdGL0pvRgtCw0YDSk9CwINGB05nQu9C10Lw"}
{"fn": "spend_memo", "args": ["auyl-mektep", "invoice 118, 40 books"], "kwargs": {}, "memo": "AQ1|auyl-mektep|OUT|invoice 118, 40 books", "bytes": 41, "zip321_memo": "QVExfGF1eWwtbWVrdGVwfE9VVHxpbnZvaWNlIDExOCwgNDAgYm9va3M"}
{"fn": "spend_memo", "args": ["baspana-almaty", "receipt 12, dog food 10 kg"], "kwargs": {"proposal_id": 1}, "memo": "AQ1|baspana-almaty|OUT|P1|receipt 12, dog food 10 kg", "bytes": 52, "zip321_memo": "QVExfGJhc3BhbmEtYWxtYXR5fE9VVHxQMXxyZWNlaXB0IDEyLCBkb2cgZm9vZCAxMCBrZw"}
{"fn": "vote_memo", "args": ["baspana-almaty", 1, "05VA0QHP", "yes", 0, "7NS9NANXQWWV3HWA"], "kwargs": {}, "memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|yes|0.7NS9NANXQWWV3HWA", "bytes": 58, "zip321_memo": "QVExfGJhc3BhbmEtYWxtYXR5fFZPVEV8UDF8MDVWQTBRSFB8eWVzfDAuN05TOU5BTlhRV1dWM0hXQQ"}
{"fn": "vote_memo", "args": ["baspana-almaty", 1, "05VA0QHP", "no", 1, "N287TZHAERKN66K9"], "kwargs": {}, "memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|no|1.N287TZHAERKN66K9", "bytes": 57, "zip321_memo": "QVExfGJhc3BhbmEtYWxtYXR5fFZPVEV8UDF8MDVWQTBRSFB8bm98MS5OMjg3VFpIQUVSS042Nks5"}
{"fn": "anchor_memo", "args": ["baspana-almaty", 1, "fa5facd07f7b43058606b6460ff411d6412cd1f0e34f0164809960926e4dd419"], "kwargs": {}, "memo": "AQ1|baspana-almaty|PROP|P1|fa5facd07f7b43058606b6460ff411d6412cd1f0e34f0164809960926e4dd419", "bytes": 91, "zip321_memo": "QVExfGJhc3BhbmEtYWxtYXR5fFBST1B8UDF8ZmE1ZmFjZDA3ZjdiNDMwNTg2MDZiNjQ2MGZmNDExZDY0MTJjZDFmMGUzNGYwMTY0ODA5OTYwOTI2ZTRkZDQxOQ"}
```

```json aq1-parse
{"memo": "AQ1|baspana-almaty|7KQ2M9XD|", "kind": "donation", "slug": "baspana-almaty", "code": "7KQ2M9XD", "text": ""}
{"memo": "AQ1|baspana-almaty|7KQ2M9XD|for the shelter", "kind": "donation", "slug": "baspana-almaty", "code": "7KQ2M9XD", "text": "for the shelter"}
{"memo": "AQ1|auyl-mektep|05VA0QHP|Мысықтарға сәлем", "kind": "donation", "slug": "auyl-mektep", "code": "05VA0QHP", "text": "Мысықтарға сәлем"}
{"memo": "AQ1|auyl-mektep|OUT|invoice 118, 40 books", "kind": "spend", "slug": "auyl-mektep", "text": "invoice 118, 40 books"}
{"memo": "AQ1|baspana-almaty|OUT|P1|receipt 12, dog food 10 kg", "kind": "spend", "slug": "baspana-almaty", "text": "receipt 12, dog food 10 kg", "proposal": 1}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|yes|0.7NS9NANXQWWV3HWA", "kind": "vote", "slug": "baspana-almaty", "code": "05VA0QHP", "proposal": 1, "choice": "yes", "level": 0, "key": "7NS9NANXQWWV3HWA"}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|no|1.N287TZHAERKN66K9", "kind": "vote", "slug": "baspana-almaty", "code": "05VA0QHP", "proposal": 1, "choice": "no", "level": 1, "key": "N287TZHAERKN66K9"}
{"memo": "AQ1|baspana-almaty|PROP|P1|fa5facd07f7b43058606b6460ff411d6412cd1f0e34f0164809960926e4dd419", "kind": "anchor", "slug": "baspana-almaty", "text": "fa5facd07f7b43058606b6460ff411d6412cd1f0e34f0164809960926e4dd419", "proposal": 1}
{"memo": "aq1 | Baspana-Almaty | 7kq2-m9xd | hi", "kind": "donation", "slug": "baspana-almaty", "code": "7KQ2M9XD", "text": "hi"}
{"memo": "AQ1|baspana-almaty|7KQ2M9XD", "kind": "donation", "slug": "baspana-almaty", "code": "7KQ2M9XD", "text": ""}
{"memo": "AQ1|baspana-almaty|7KQ2M9XDZ|x", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "AQ1|baspana-almaty|7KQ2M9XDF|x", "kind": "donation", "slug": "baspana-almaty", "code": "7KQ2M9XD", "text": "x"}
{"memo": "AQ1|baspana-almaty|OUT|P1", "kind": "spend", "slug": "baspana-almaty", "text": "P1"}
{"memo": "AQ1|baspana-almaty|OUT|p7 | receipt", "kind": "spend", "slug": "baspana-almaty", "text": "receipt", "proposal": 7}
{"memo": "AQ1|baspana-almaty|OUT|", "kind": "spend", "slug": "baspana-almaty", "text": ""}
{"memo": "AQ1|baspana-almaty|VOTE|1|05VA0QHP|YES|0.7ns9nanxqwwv3hwa", "kind": "vote", "slug": "baspana-almaty", "code": "05VA0QHP", "proposal": 1, "choice": "yes", "level": 0, "key": "7NS9NANXQWWV3HWA"}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|maybe|0.7NS9NANXQWWV3HWA", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|yes|0.7NS9NANXQWWV3HWA|extra", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "AQ1|baspana-almaty|VOTE|P0|05VA0QHP|yes|0.7NS9NANXQWWV3HWA", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|yes|1000.7NS9NANXQWWV3HWA", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "AQ1|baspana-almaty|PROP|P1|FA5FACD07F7B43058606B6460FF411D6412CD1F0E34F0164809960926E4DD419", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "AQ1|baspana-almaty|PROP|P1|abc", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "\uff21Q1|baspana-almaty|7KQ2M9XD|", "kind": "foreign"}
{"memo": "AQ1|baspana-almaty|7KQ2M9X\u212a|", "kind": "foreign"}
{"memo": "AQ1|Baspana_Almaty|7KQ2M9XD|", "kind": "foreign"}
{"memo": "AQ2|baspana-almaty|7KQ2M9XD|", "kind": "foreign"}
{"memo": "Thanks for the coffee", "kind": "foreign"}
{"memo": "   ", "kind": "empty"}
{"memo": "AQ1|a|7KQ2M9XD|", "kind": "donation", "slug": "a", "code": "7KQ2M9XD", "text": "x*497", "repeat_x": 497}
{"memo": "AQ1|a|7KQ2M9XD|", "kind": "foreign", "repeat_x": 498}
{"memo_hex": "4151317c62617370616e612d616c6d6174797c374b51324d3958447c6869", "kind": "donation", "slug": "baspana-almaty", "code": "7KQ2M9XD", "text": "hi", "pad_to": 512}
{"memo_hex": "f6", "kind": "empty", "pad_to": 512}
{"memo_hex": "4151317c617c374b51324d3958447cc328", "kind": "donation", "slug": "a", "code": "7KQ2M9XD", "text": "\ufffd(", "pad_to": 512}
{"memo_hex": "c3287c617c374b51324d3958447c", "kind": "foreign", "pad_to": 512}
{"memo_hex": "ff4141414141414141", "kind": "empty", "pad_to": 512}
{"memo_hex": "f54141414141414141", "kind": "empty", "pad_to": 512}
```

```json aq1-votekey
{"seed": "0123456789ABCDEF", "chain_len": 64, "pbkdf2_iterations": 100000, "key_64": "0123456789ABCDEF", "key_2": "DHC64W3JGR7VMFZA", "key_1": "N287TZHAERKN66K9", "key_0": "7NS9NANXQWWV3HWA", "step_key_1": "7NS9NANXQWWV3HWA", "donor_code": "05VA0QHP", "seed_formatted": "0123-4567-89AB-CDEF"}
```

```json aq1-verify
{"key": "7NS9NANXQWWV3HWA", "level": 0, "code": "05VA0QHP", "ok": true}
{"key": "N287TZHAERKN66K9", "level": 1, "code": "05VA0QHP", "ok": true}
{"key": "N287TZHAERKN66K9", "level": 0, "code": "05VA0QHP", "ok": false}
{"key": "0123456789ABCDEF", "level": 64, "code": "05VA0QHP", "ok": true}
{"key": "7NS9NANXQWWV3HWA", "level": 0, "code": "7KQ2M9XD", "ok": false}
```

```json aq1-digest
{"proposal": {"id": 1, "campaign_slug": "baspana-almaty", "title_kk": "Мысықтарға жем", "title_ru": "Корм для кошек", "title_en": "Cat food", "amount_zat": 90000000, "recipient": "utest1example", "deadline_height": 4754400, "created_at": "2026-12-17T00:00:00+00:00", "quorum_bps": 2000}, "digest": "fa5facd07f7b43058606b6460ff411d6412cd1f0e34f0164809960926e4dd419", "anchor_memo": "AQ1|baspana-almaty|PROP|P1|fa5facd07f7b43058606b6460ff411d6412cd1f0e34f0164809960926e4dd419"}
```

```json aq1-check-symbol
{"code": "7KQ2M9XD", "check": "F"}
{"code": "05VA0QHP", "check": "Z"}
{"code": "00000000", "check": "0"}
```

```json memo-milestone
{"memo": "AQ1|grants-q1|OUT|P3|M1|invoice 7, first tranche", "kind": "spend", "slug": "grants-q1", "proposal": 3, "text": "M1|invoice 7, first tranche", "milestone": 1, "note": "invoice 7, first tranche"}
{"memo": "AQ1|grants-q1|OUT|P3|m2 | final report", "kind": "spend", "slug": "grants-q1", "proposal": 3, "text": "m2 | final report", "milestone": 2, "note": "final report"}
{"memo": "AQ1|grants-q1|OUT|P3|M0|x", "kind": "spend", "slug": "grants-q1", "proposal": 3, "text": "M0|x"}
{"memo": "AQ1|grants-q1|OUT|P3|M100|x", "kind": "spend", "slug": "grants-q1", "proposal": 3, "text": "M100|x"}
{"memo": "AQ1|grants-q1|OUT|M1|x", "kind": "spend", "slug": "grants-q1", "text": "M1|x"}
```

```json memo-vote-choice-encode
{"fn": "vote_memo", "args": ["baspana-almaty", 1, "05VA0QHP", "for", 0, "7NS9NANXQWWV3HWA"], "memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|yes|0.7NS9NANXQWWV3HWA"}
{"fn": "vote_memo", "args": ["baspana-almaty", 1, "05VA0QHP", "against", 1, "N287TZHAERKN66K9"], "memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|no|1.N287TZHAERKN66K9"}
{"fn": "vote_memo", "args": ["baspana-almaty", 1, "05VA0QHP", "abstain", 2, "DHC64W3JGR7VMFZA"], "memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|abstain|2.DHC64W3JGR7VMFZA"}
```

```json memo-vote-choice
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|abstain|2.DHC64W3JGR7VMFZA", "kind": "vote", "slug": "baspana-almaty", "code": "05VA0QHP", "proposal": 1, "choice": "abstain", "level": 2, "key": "DHC64W3JGR7VMFZA"}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|for|0.7NS9NANXQWWV3HWA", "kind": "vote", "slug": "baspana-almaty", "code": "05VA0QHP", "proposal": 1, "choice": "yes", "level": 0, "key": "7NS9NANXQWWV3HWA"}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|AGAINST|1.N287TZHAERKN66K9", "kind": "vote", "slug": "baspana-almaty", "code": "05VA0QHP", "proposal": 1, "choice": "no", "level": 1, "key": "N287TZHAERKN66K9"}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|Abstain|0.7NS9NANXQWWV3HWA", "kind": "vote", "slug": "baspana-almaty", "code": "05VA0QHP", "proposal": 1, "choice": "abstain", "level": 0, "key": "7NS9NANXQWWV3HWA"}
{"memo": "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|pass|0.7NS9NANXQWWV3HWA", "kind": "foreign", "slug": "baspana-almaty"}
```

```json memo-deleg-encode
{"fn": "deleg_memo", "args": ["baspana-almaty", "05VA0QHP", "7KQ2M9XD", 3, "FYR0W4W7TF23B8NG"], "memo": "AQ1|baspana-almaty|DELEG|05VA0QHP|7KQ2M9XD|3.FYR0W4W7TF23B8NG"}
{"fn": "deleg_memo", "args": ["baspana-almaty", "05VA0QHP", null, 4, "B176PB4F5M1AT07H"], "memo": "AQ1|baspana-almaty|DELEG|05VA0QHP|none|4.B176PB4F5M1AT07H"}
```

```json memo-deleg
{"memo": "AQ1|baspana-almaty|DELEG|05VA0QHP|7KQ2M9XD|3.FYR0W4W7TF23B8NG", "kind": "deleg", "slug": "baspana-almaty", "code": "05VA0QHP", "delegate": "7KQ2M9XD", "level": 3, "key": "FYR0W4W7TF23B8NG"}
{"memo": "AQ1|baspana-almaty|DELEG|05VA0QHP|none|4.B176PB4F5M1AT07H", "kind": "deleg", "slug": "baspana-almaty", "code": "05VA0QHP", "delegate": null, "level": 4, "key": "B176PB4F5M1AT07H"}
{"memo": "aq1|baspana-almaty|deleg|05va-0qhp|NONE|4.b176pb4f5m1at07h", "kind": "deleg", "slug": "baspana-almaty", "code": "05VA0QHP", "delegate": null, "level": 4, "key": "B176PB4F5M1AT07H"}
{"memo": "AQ1|baspana-almaty|DELEG|05VA0QHP|05VA0QHP|3.FYR0W4W7TF23B8NG", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "AQ1|baspana-almaty|DELEG|05VA0QHP|7KQ2M9XD", "kind": "foreign", "slug": "baspana-almaty"}
{"memo": "AQ1|baspana-almaty|DELEG|05VA0QHP|7KQ2M9XD|3.FYR0W4W7TF23B8NG|x", "kind": "foreign", "slug": "baspana-almaty"}
```

```json memo-review-encode
{"fn": "review_memo", "args": ["grants-q1", 3, "05VA0QHP", "approve", 1, "N287TZHAERKN66K9"], "memo": "AQ1|grants-q1|REVIEW|P3|05VA0QHP|approve|1.N287TZHAERKN66K9"}
{"fn": "commit_memo", "args": ["grants-q1", 3, "QKY61CPF", "<commitment>", 1, "D91FF1DD2MH3W75P"], "commit_of": ["grants-q1", 3, "QKY61CPF", "veto", "k3yS4ltForTheDocs"], "commitment": "d27e056e8b1e6f25ae3ca8e78e617723878e289b2b4efe4b9c8460ee7c64402a", "memo": "AQ1|grants-q1|RCOMMIT|P3|QKY61CPF|d27e056e8b1e6f25ae3ca8e78e617723878e289b2b4efe4b9c8460ee7c64402a|1.D91FF1DD2MH3W75P"}
{"fn": "reveal_memo", "args": ["grants-q1", 3, "QKY61CPF", "veto", "k3yS4ltForTheDocs", 2, "SBN1749S73574FG1"], "memo": "AQ1|grants-q1|RREVEAL|P3|QKY61CPF|veto|k3yS4ltForTheDocs|2.SBN1749S73574FG1"}
```

```json memo-review
{"memo": "AQ1|grants-q1|REVIEW|P3|05VA0QHP|approve|1.N287TZHAERKN66K9", "review_kind": "review", "proposal_id": 3, "code": "05VA0QHP", "level": 1, "opinion": "approve"}
{"memo": "AQ1|grants-q1|RCOMMIT|P3|QKY61CPF|d27e056e8b1e6f25ae3ca8e78e617723878e289b2b4efe4b9c8460ee7c64402a|1.D91FF1DD2MH3W75P", "review_kind": "commit", "proposal_id": 3, "code": "QKY61CPF", "level": 1, "digest": "d27e056e8b1e6f25ae3ca8e78e617723878e289b2b4efe4b9c8460ee7c64402a"}
{"memo": "AQ1|grants-q1|RREVEAL|P3|QKY61CPF|veto|k3yS4ltForTheDocs|2.SBN1749S73574FG1", "review_kind": "reveal", "proposal_id": 3, "code": "QKY61CPF", "level": 2, "opinion": "veto", "salt": "k3yS4ltForTheDocs"}
{"memo": " aq1 | GRANTS-Q1 | review | p3 | 05va0qhp | APPROVE | 1.n287tzhaerkn66k9 ", "review_kind": "review", "proposal_id": 3, "code": "05VA0QHP", "level": 1, "opinion": "approve"}
{"memo": "AQ1|grants-q1|REVIEW|P3|05VA0QHP|maybe|1.N287TZHAERKN66K9", "review_kind": null}
{"memo": "AQ1|grants-q1|RCOMMIT|P3|05VA0QHP|D27E056E8B1E6F25AE3CA8E78E617723878E289B2B4EFE4B9C8460EE7C64402A|1.N287TZHAERKN66K9", "review_kind": "commit", "proposal_id": 3, "code": "05VA0QHP", "level": 1, "digest": "d27e056e8b1e6f25ae3ca8e78e617723878e289b2b4efe4b9c8460ee7c64402a"}
{"memo": "AQ1|grants-q1|RCOMMIT|P3|05VA0QHP|d27e056e8b1e6f25ae3ca8e78e617723878e289b2b4efe4b9c8460ee7c64402|1.N287TZHAERKN66K9", "review_kind": null}
{"memo": "AQ1|grants-q1|RREVEAL|P3|QKY61CPF|veto|short|2.N287TZHAERKN66K9", "review_kind": null}
{"memo": "AQ1|grants-q1|RREVEAL|P3|QKY61CPF|veto|k3yS4ltForTheDocs", "review_kind": null}
{"memo": "AQ1|grants-q1|REVIEW|P0|05VA0QHP|veto|1.N287TZHAERKN66K9", "review_kind": null}
```

```json memo-review-draw
{"block_hash": "0000000001f5a3c2e8b7d6a4f1e2c3b4a59687706f5e4d3c2b1a0918273645ff", "slug": "grants-q1", "proposal_id": 3, "committee": ["05VA0QHP", "D2BXE6X9", "QKY61CPF", "RMKAVKJ9", "TNZTKPPY"], "k": 2, "drawn": ["TNZTKPPY", "05VA0QHP"], "scores": {"05VA0QHP": "0e6959a9510ad1816b3afce2ce7431fad68c971d1b762126fd400bfcf6ecc233", "D2BXE6X9": "e17da40a97f9aa0312e10dae21cea28acfc47ae696988ece229516afee3e0b49", "QKY61CPF": "d884eefe248742c587155bf2a04da249b52c4bbf3c55f6890a9fac09b3d2c5b1", "RMKAVKJ9": "522c3775081530de53895b706f1c815fe9a0be1520c735ad40acdb4eb5985f82", "TNZTKPPY": "056543359b57a5f2f3d8edb9d3aac697659dfbf3b73bc604cd7649c433f48ae7"}}
{"block_hash": "0000000001f5a3c2e8b7d6a4f1e2c3b4a59687706f5e4d3c2b1a0918273645ff", "slug": "grants-q1", "proposal_id": 3, "committee": ["05VA0QHP", "D2BXE6X9", "QKY61CPF", "RMKAVKJ9", "TNZTKPPY"], "k": 2, "excluded": ["TNZTKPPY"], "drawn": ["05VA0QHP", "RMKAVKJ9"]}
{"block_hash": "0000000000c0ffee111111111111111111111111111111111111111111111111", "slug": "grants-q1", "proposal_id": 3, "committee": ["05VA0QHP", "D2BXE6X9", "QKY61CPF", "RMKAVKJ9", "TNZTKPPY"], "k": 3, "drawn": ["QKY61CPF", "05VA0QHP", "TNZTKPPY"]}
```

```json memo-dispute-encode
{"fn": "dispute_memo", "args": ["grants-q1", 3, "05VA0QHP", "not_delivered", 2, "DHC64W3JGR7VMFZA"], "memo": "AQ1|grants-q1|DISPUTE|P3|05VA0QHP|not_delivered|2.DHC64W3JGR7VMFZA"}
{"fn": "resolve_memo", "args": ["grants-q1", 3, "QKY61CPF", "uphold", ["975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080", "0f8054421a9ce34a6b448a713244a10d17939680ea3ba6ebf698e42d4ac6c464"], 3, "FYR0W4W7TF23B8NG"], "memo": "AQ1|grants-q1|RESOLVE|P3|QKY61CPF|uphold|MOR1:975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080:0f8054421a9ce34a6b448a713244a10d17939680ea3ba6ebf698e42d4ac6c464|3.FYR0W4W7TF23B8NG"}
{"fn": "resolve_memo", "args": ["grants-q1", 3, "QKY61CPF", "reverse", null, 4, "B176PB4F5M1AT07H"], "memo": "AQ1|grants-q1|RESOLVE|P3|QKY61CPF|reverse|none|4.B176PB4F5M1AT07H"}
```

```json memo-dispute
{"memo": "AQ1|grants-q1|DISPUTE|P3|05VA0QHP|not_delivered|2.DHC64W3JGR7VMFZA", "dispute_kind": "dispute", "slug": "grants-q1", "proposal": 3, "code": "05VA0QHP", "word": "not_delivered", "level": 2, "key": "DHC64W3JGR7VMFZA"}
{"memo": "AQ1|grants-q1|RESOLVE|P3|QKY61CPF|uphold|MOR1:975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080:0f8054421a9ce34a6b448a713244a10d17939680ea3ba6ebf698e42d4ac6c464|3.FYR0W4W7TF23B8NG", "dispute_kind": "resolve", "slug": "grants-q1", "proposal": 3, "code": "QKY61CPF", "word": "uphold", "level": 3, "key": "FYR0W4W7TF23B8NG", "seal": "MOR1:975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080:0f8054421a9ce34a6b448a713244a10d17939680ea3ba6ebf698e42d4ac6c464"}
{"memo": "AQ1|grants-q1|RESOLVE|P3|QKY61CPF|reverse|none|4.B176PB4F5M1AT07H", "dispute_kind": "resolve", "slug": "grants-q1", "proposal": 3, "code": "QKY61CPF", "word": "reverse", "level": 4, "key": "B176PB4F5M1AT07H", "seal": "none"}
{"memo": " aq1 | Grants-Q1 | dispute | p3 | 05va-0qhp | Over_Paid | 2.dhc64w3jgr7vmfza ", "dispute_kind": "dispute", "slug": "grants-q1", "proposal": 3, "code": "05VA0QHP", "word": "over_paid", "level": 2, "key": "DHC64W3JGR7VMFZA"}
{"memo": "AQ1|grants-q1|RESOLVE|P3|QKY61CPF|UPHOLD|mor1:975CD7E78CEBE229555C619BD58EAD0FC3C041286228846AEE5B51A67562C080:0F8054421A9CE34A6B448A713244A10D17939680EA3BA6EBF698E42D4AC6C464|3.FYR0W4W7TF23B8NG", "dispute_kind": "resolve", "slug": "grants-q1", "proposal": 3, "code": "QKY61CPF", "word": "uphold", "level": 3, "key": "FYR0W4W7TF23B8NG", "seal": "MOR1:975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080:0f8054421a9ce34a6b448a713244a10d17939680ea3ba6ebf698e42d4ac6c464"}
{"memo": "AQ1|grants-q1|DISPUTE|P3|05VA0QHP|dislike|2.DHC64W3JGR7VMFZA", "dispute_kind": null}
{"memo": "AQ1|grants-q1|DISPUTE|P3|05VA0QHP|not_delivered", "dispute_kind": null}
{"memo": "AQ1|grants-q1|DISPUTE|P0|05VA0QHP|not_delivered|2.DHC64W3JGR7VMFZA", "dispute_kind": null}
{"memo": "AQ1|grants-q1|RESOLVE|P3|QKY61CPF|uphold|4.B176PB4F5M1AT07H", "dispute_kind": null}
{"memo": "AQ1|grants-q1|RESOLVE|P3|QKY61CPF|uphold|MOR1:975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080|3.FYR0W4W7TF23B8NG", "dispute_kind": null}
{"memo": "AQ1|grants-q1|RESOLVE|P3|QKY61CPF|overturn|none|4.B176PB4F5M1AT07H", "dispute_kind": null}
```

```json memo-service-encode
{"fn": "report_memo", "args": ["auyl-mektep", "ru", "7kq2m9xdab"], "memo": "AQ1 RPT auyl-mektep ru 7KQ2M9XDAB"}
{"fn": "brief_memo", "args": ["auyl-mektep", 2, "kk", "7KQ2M9XDAB"], "memo": "AQ1 BRF auyl-mektep:P2 kk 7KQ2M9XDAB"}
```

```json memo-service
{"memo": "AQ1 RPT auyl-mektep ru 7KQ2M9XDAB", "result": {"kind": "report", "campaign": "auyl-mektep", "proposal": null, "lang": "ru", "nonce": "7KQ2M9XDAB"}, "aq1_kind": "foreign"}
{"memo": "aq1  rpt  Auyl-Mektep  RU  7kq2m9xdab", "result": {"kind": "report", "campaign": "auyl-mektep", "proposal": null, "lang": "ru", "nonce": "7KQ2M9XDAB"}, "aq1_kind": "foreign"}
{"memo": "AQ1 RPT auyl-mektep ru OKQ2M9XDAB", "result": {"kind": "report", "campaign": "auyl-mektep", "proposal": null, "lang": "ru", "nonce": "0KQ2M9XDAB"}, "aq1_kind": "foreign"}
{"memo": "AQ1 BRF auyl-mektep:P2 kk 7KQ2M9XDAB", "result": {"kind": "brief", "campaign": "auyl-mektep", "proposal": 2, "lang": "kk", "nonce": "7KQ2M9XDAB"}, "aq1_kind": "foreign"}
{"memo": "AQ1 BRF auyl-mektep:2 en 7KQ2M9XDAB", "result": {"kind": "brief", "campaign": "auyl-mektep", "proposal": 2, "lang": "en", "nonce": "7KQ2M9XDAB"}, "aq1_kind": "foreign"}
{"memo": "AQ1 RPT auyl-mektep de 7KQ2M9XDAB", "result": null, "aq1_kind": "foreign"}
{"memo": "AQ1 RPT auyl-mektep ru 7KQ2M9XDA", "result": null, "aq1_kind": "foreign"}
{"memo": "AQ1 RPT auyl-mektep ru 7KQ2M9XDAU", "result": null, "aq1_kind": "foreign"}
{"memo": "AQ1 BRF auyl-mektep:P0 kk 7KQ2M9XDAB", "result": null, "aq1_kind": "foreign"}
{"memo": "AQ1 BRF auyl-mektep ru 7KQ2M9XDAB", "result": null, "aq1_kind": "foreign"}
{"memo": "AQ1 RPT auyl-mektep:P2 ru 7KQ2M9XDAB", "result": null, "aq1_kind": "foreign"}
{"memo": "AQ1|auyl-mektep|7KQ2M9XD|", "result": null, "aq1_kind": "donation"}
```

```json memo-period-seal-encode
{"args": ["grants-q1", "invoice 7, first tranche"], "kwargs": {"proposal_id": 3, "milestone": 1, "period_seal": ["85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d", "48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662"]}, "memo": "AQ1|grants-q1|OUT|P3|M1|invoice 7, first tranche SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662", "bytes": 183}
{"args": ["grants-q1", "rent, December"], "kwargs": {"period_seal": ["85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d", "48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662"]}, "memo": "AQ1|grants-q1|OUT|rent, December SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662", "bytes": 167}
```

```json memo-period-seal
{"memo": "AQ1|grants-q1|OUT|P3|M1|invoice 7 SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662", "kind": "spend", "seal": "SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662"}
{"memo": "AQ1|grants-q1|OUT|rent SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662  ", "kind": "spend", "seal": "SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662"}
{"memo": "AQ1|grants-q1|OUT|P3|M2|SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662", "kind": "spend", "seal": "SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662"}
{"memo": "AQ1|grants-q1|OUT|P3|SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662 invoice 7", "kind": "spend", "seal": null}
{"memo": "AQ1|grants-q1|OUT|P3|invoice 7 SEAL:85BAACF915970DB92A149750A0FEB67757F2C200747417D6B3A4A8F0B369F89D:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662", "kind": "spend", "seal": null}
{"memo": "AQ1|grants-q1|OUT|P3|invoice 7 seal:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662", "kind": "spend", "seal": null}
{"memo": "AQ1|grants-q1|OUT|P3|invoice 7 SEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d", "kind": "spend", "seal": null}
{"memo": "AQ1|grants-q1|OUT|P3|invoice 7 xSEAL:85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d:48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662", "kind": "spend", "seal": null}
```

## Open questions

1. **Prefix.** `AQ1` is this project's name. If other funds adopt the format, a neutral prefix
   could be chosen; readers would then accept both during a transition.
2. **Invalid UTF-8.** ZIP 302 says a reader reports an error when text decoding fails. The
   reference implementation replaces invalid sequences, so a donation with a damaged note is
   still counted (its structural fields must be ASCII, so damage there makes it `foreign`).
   Should the format require rejection instead?
3. **Receipts that look like proposal references.** The reference `spend_memo` does not refuse a
   receipt starting with `P<digits>|` when no proposal is given. Should the generator refuse it,
   or should the grammar require an explicit marker for plain spends?
4. **Proposal fields.** The digest covers three fixed title languages. A general format would
   use a list of titles or a single document hash.
5. **Code length.** 40-bit codes with PBKDF2 are fine for small testnet funds. Mainnet funds may
   want 50- or 60-bit codes and a memory-hard function; both change the grammar and the vectors.
6. **Finality depth.** 10 blocks matches the reference implementation's reorg margin; the right
   value depends on the network's current finality guarantees.
7. **Vote cost.** Each vote is a separate transaction with a fee. Batching or a cheaper signal
   would need a different design.
8. **Review period and veto.** ZIP 1016 has a review period before voting and a key-holder veto.
   Neither is a field of a proposal here yet; a fund can only lengthen the voting time. Planned: add
   both as optional proposal fields (entering the digest only when set) once the reference
   implementation reads them, with vectors.
9. **Ordering inside a block.** Txid order lets a mempool copier win once (Security
   considerations). An order based on the transaction's position in the block would remove
   that, but light-client APIs do not always expose it.

## References

- ZIP 1014 (the 2020 Dev Fund, recipient reports and disclosure), https://zips.z.cash/zip-1014
- ZIP 1015 (NU6 allocation to the lockbox and to community grants), https://zips.z.cash/zip-1015
- ZIP 1016 (coinholder-controlled fund: votes, quorum, veto, milestones), https://zips.z.cash/zip-1016
- ZIP 2001 (the lockbox value pool), https://zips.z.cash/zip-2001
- ZIP 271 (lockbox balance to a 2-of-3 multisig), https://zips.z.cash/zip-0271
- ZIP 302: Standardized Memo Field Format, https://zips.z.cash/zip-0302
- ZIP 316: Unified Addresses and Unified Viewing Keys, https://zips.z.cash/zip-0316
- ZIP 317: Proportional Transfer Fee Mechanism, https://zips.z.cash/zip-0317
- ZIP 321: Payment Request URIs, https://zips.z.cash/zip-0321
- RFC 5234 (ABNF), RFC 7405 (case-sensitive strings in ABNF), RFC 8018 (PBKDF2)
- Crockford's Base32, https://www.crockford.com/base32.html
- zecd watch-only guide, https://zecd.org/guide/watch-only.html
- What we found while building this: [ECOSYSTEM_FINDINGS.md](ECOSYSTEM_FINDINGS.md)
