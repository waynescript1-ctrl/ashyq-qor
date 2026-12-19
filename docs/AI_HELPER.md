# The AI helper: what it does, what it costs, who pays

## What the AI does and does not do

The code computes every number and verdict: `core/explain.py` fills fixed sentences from the audit
(`python -m core.audit verify`). A model may only **reword** that text for a donor. It never counts,
never decides, never sees the chain, the database or a wallet. Its answer is used only if
`core/inference.py` finds in it exactly the same numbers, amounts, txids, donor codes and verdict
words (approved, rejected, no quorum, the result is final, the failed-checks warning) as the
template, and nothing new, with each key number still next to its own label (below). Otherwise the
template text is shown with the reason.

## How strict the guard is

`core/inference.py` `guard` compares the sets of numbers, txids, donor codes and verdict words.
`core/fact_guard.py` adds, for kk / ru / en, with fixed word lists and regular expressions (no model):

- numbers written as words ("eight", "восемь", "сегіз", up to 20, the tens, hundreds, thousands, and
  "трое", "үшеу") are read as digits, so a new number in words is a new number;
- labels: in each clause, the amount nearest to raised / spent / balance / yes / no and the bare number
  nearest to donations / block must be one the template puts next to the same label;
- units: a number with ZEC, zat, tenge or dollars must have that unit in the template, and a currency
  the template never names is refused;
- hedges ("about", "примерно", "шамамен"), fractions ("half", "половина", "жартысы"), percentages and
  claims ("audited", "mainnet", "certified", "гарантируем", "кепілдік") are refused unless the
  template has them; so are short hex strings that look like a hash and are not part of a template txid.

Measured on `tests/test_fact_guard_adversarial.py`: 55 broken rewordings of a report (kk 16, ru 18,
en 21: swapped labels, numbers in words, wrong units, hedged or rounded amounts, invented block heights,
txids, percentages, claims) and 15 honest rewordings that must pass.

| | Broken answers rejected | Honest answers accepted |
|---|---|---|
| Before (token sets only) | 13 of 55 | 12 of 15 (the 3 that spell a number as a word were rejected) |
| After (`core/fact_guard.py` added) | 55 of 55 | 15 of 15 |

Also accepted after the change: both live model answers of 19 Dec 2026
([record](runs/paid-report-live.reports.txt)) and every template against itself.

The set was written together with the checks, so 55 of 55 is the score on cases the rules were built
for, not a rate on unseen answers. What still slips (each kept as a passing test, so this list stays true):

- two numbers swapped where neither has a label of its own: voter counts, two spend items, two proposals;
- a negation ("has not yet spent 0.9 ZEC"), or a verdict moved to another proposal;
- vague quantity words ("a few", "several", "бірнеше"), and kk "бір", which is also the article "a";
- a swap written with words the label lists do not know ("saw 3.27 ZEC arrive", "holds 4.17 ZEC now").

The other way round, an honest answer is still rejected when it spells a decimal amount in words or
rounds a number: the guard keeps the template then, which is safe but loses the rewording.

## Backends (`INFERENCE_BACKEND` or `--backend`)

| Backend | Where the text goes | Settings (environment only) |
|---|---|---|
| `none` (default) | nowhere: the template text as is | none |
| `local` | a small model on this machine (same as `--llm`) | `EXPLAIN_LLM_URL` or `EXPLAIN_LLM_MODEL` |
| `http` | any OpenAI-compatible `POST <base>/chat/completions` | `INFERENCE_BASE_URL`, `INFERENCE_MODEL`, `INFERENCE_API_KEY` |
| `overpay` | Overpay's AI Inference listing: an order paid from credits, polled until delivered | `OVERPAY_API_KEY`; optional `OVERPAY_LISTING_ID`, `OVERPAY_MODEL`, `OVERPAY_MAX_CENTS` (cap per call, default 5, unused part refunded) |

Example: `python -m tools explain auyl-mektep --lang ru --backend overpay`. A key goes into the
Authorization header and nowhere else: not into logs, errors, the usage counter or the repository.
Plain `http://` is refused except for localhost; redirects are not followed; `INFERENCE_TIMEOUT`
(default 30 s, max 120 s) bounds the whole call; at most 6000 characters out and 256 KB back.

## What leaves the machine (`http` and `overpay` only)

One fixed instruction ("reword for a donor, keep every number") plus the public template text:
campaign title, totals, block height, proposal numbers and titles, receipt notes, verdicts, the verify
command, all already on the campaign page. Text with a donor code, vote key or viewing key is never sent.

## The fund pays for its own AI only if donors vote yes

No new chain logic: the usual proposal, vote and spend flow (`docs/ARCHITECTURE.md`).

1. `data/inference_usage.json` counts every model call: tokens, cents authorized vs charged; no text, not in git.
   Overpay charges are fractions of a cent (`captured_cents` 0.4761 of an authorized 5 on a live call): they
   are read as decimals to 4 places, never rounded to whole cents.
2. `python -m tools explain --cost` shows the month's calls, the cost in ZEC (`INFERENCE_USD_PER_ZEC`
   for reported charges, `INFERENCE_ZEC_PER_1K_TOKENS` for other paid endpoints) and its share of
   the fund's balance. `--from-overpay` adds the account's own orders and credits (GET only).
3. `knowledge/inference_proposal.json` is a ready draft: campaign `ai-helper`, proposal P90 "Pay for the
   helper's AI inference this month". Overpay credits are loaded in ZEC at overpay.com/credits/load
   (or the address from `GET /api/v1/merchant_credits/allowance_address`);
   the recipient is the ZEC address that page shows (now a marked PLACEHOLDER). Set it and the amount
   from step 2, copy both into the fund file, publish with `python infra/live.py propose --draft 90`.
   Donors vote; the fund pays only an approved proposal, and the payment shows in the audit.

## Honest status

`overpay` follows Overpay's public docs (orders API, AI Inference listing) and is tested against a local
stub (`tests/test_inference.py`). On 2026-12-19 it was called against the live service: 4 orders, all
delivered and accepted by the guard, 0.35 to 0.48 US cents each. The helper itself earns nothing: donors
decide each month whether its cost is worth paying. The paid AI report ([OVERPAY.md](OVERPAY.md)) is the
part that earns: a buyer pays in ZEC for one report, and its books show whether that covers the inference.
