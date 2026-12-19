# The AI helper: what it does, what it costs, who pays

## What the AI does and does not do

The code computes every number and verdict: `core/explain.py` fills fixed sentences from the audit
(`python -m core.audit verify`). A model may only **reword** that text for a donor. It never counts,
never decides, never sees the chain, the database or a wallet. Its answer is used only if
`core/inference.py` finds in it exactly the same numbers, amounts, txids, donor codes and verdict
words (approved, rejected, no quorum, the result is final, the failed-checks warning) as the
template, and nothing new. Otherwise the template text is shown with the reason.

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
