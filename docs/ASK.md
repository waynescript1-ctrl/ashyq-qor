# The offline helper: questions about Zcash and the fund

A small reference you can ask in Kazakh, Russian or English, with no network and no language model.
Question in, one stored and reviewed answer out, with its sources, or an honest "I do not know".

```bash
python -m tools ask "what is a viewing key?"
python -m tools ask "көру кілті ақшаны жұмсай ала ма" --lang ru   # answer language can differ from the question's
python -m tools ask --json "memo size"                              # top-3 with scores
python -m tools ask --eval                                          # accuracy on knowledge/eval.jsonl
python -m tools ask --export-train                                  # knowledge/train_chat.jsonl
```

API: `GET /api/ask?q=...&lang=kk|ru|en` (rate-limited, the question is not stored or echoed). Bot: `/ask <question>`. Web: the **Ask** page (`#/ask`, linked in the header and the footer): three example questions per language, the answer in an `aria-live` region with its sources as links, and an "I do not know, look here" state with similar questions to press. It is keyboard-operable, follows the theme and the kk / ru / en switch, and added about 1.8 KB gzip to the page (the home page itself loads the same files; 50.6 KB before, 52.4 KB after, JS + CSS + HTML).

## Principles

1. **Every answer carries a source**: a ZIP, official Zcash documentation (zips.z.cash, zcash.readthedocs.io, ZecHub, the ZcashNames docs, a project's own announcement) or one of our own files (`CONTRACT.md`, `docs/THREAT_MODEL.md`, `PRIVACY.md`, ...). `tests/test_ask.py` fails for an entry with no source, an unknown host, or a file path that does not exist.
2. **No source or low confidence means "I do not know"** and a pointer to where to look (the ZIPs, the documentation, this repository's README and `docs/`). The helper would rather decline than guess.
3. **It never invents a number.** It does not write text: the answer shown is the stored text of the matched entry, character for character. Numbers in it were checked when the entry was written.
4. **No language model in this step.** Retrieval is character n-gram TF-IDF in pure Python (`core/ask.py`). A later, optional step may only rephrase a stored answer, and it must use the same number guard as `python -m tools explain --llm` (the reworded text is dropped unless every number survives).
5. **Honest about what it is not.** It does not know prices, exchange rates, taxes, legal advice, other coins or who runs the project. Those are declined on purpose (`knowledge/refuse.jsonl` holds example questions of that kind).

## What is in the knowledge base

`knowledge/qa.jsonl`: 252 entries, one JSON object per line:

```json
{"id": "viewing-key-what", "topic": "keys",
 "questions": {"kk": ["..."], "ru": ["..."], "en": ["..."]},
 "answer": {"kk": "...", "ru": "...", "en": "..."},
 "sources": ["https://zechub.wiki/zcash-tech/viewing-keys", "docs/THREAT_MODEL.md"],
 "review": true, "confidence_note": "optional: what to remember about this answer"}
```

Topics: Zcash basics, pools (Sprout, Sapling, Orchard, Ironwood), zero-knowledge proofs in plain words, addresses (ZIP-316, ZIP-32), viewing keys, memos (ZIP-302), payment links (ZIP-321), fees (ZIP-317), testnet and faucets, wallets, lightwalletd / Zebra / zecd, ZNS, FROST, privacy mistakes and myths, and the fund: donor codes, what stays private, how to audit with the viewing key, voting, finality, receipts, limits.

How the facts were checked. Zcash facts were read from the ZIP texts and the official or community documentation and paraphrased, not pasted. Where two sources were cheap to compare they were (for example Ironwood: ZIP 258 and the Zodl announcement; the fee: ZIP 317 and its revision table). Facts about the fund come from our own `CONTRACT.md`, `README.md`, `PRIVACY.md` and the threat model. A claim that one source stated and nothing else confirmed is marked in `confidence_note` or phrased as "according to ...". Some facts are moving: the ZIP-317 fee reduction is only "Proposed", ZIP-318 is a Draft, several projects share the name ZNS, and wallet lists change. The answers say so; re-read the sources before relying on them.

**Kazakh needs a native speaker's review.** The Kazakh text was written for simplicity and has not been read by a native speaker. `"review": true` marks the entries where the wording is most likely to need a fix (technical terms, long explanations); the other entries need the same check, just with less urgency. Terms least certain: "нот" (note), "анкер" (anchor), "дауыс кілті" (vote key), "көру кілті" (viewing key), "nullifier", "turnstile", "халвинг", "бірыңғай адрес" (unified address).

## How retrieval works

1. **Language**: Cyrillic with Kazakh letters or Kazakh function words is `kk`, other Cyrillic `ru`, everything else `en`. `--lang` overrides it and also selects the answer language.
2. **Normalisation**: lower-cased words without question stopwords; a transliteration table that rewrites the usual Cyrillic spellings of English terms ("зкеш", "вьюинг кей", "койн", "халвинг", "нуллифаер") to the Latin term; a Latin word glued to a Cyrillic ending ("key-мен") is split.
3. **Features**: character 3- and 4-grams; a 5-letter stem of every word; and "concept tokens" from a hand-made glossary that maps the same Zcash notion across the three languages (so "закрытый", "жабық" and "shielded" meet). Rarer features weigh more (IDF). A second, word-level channel uses light-stemmed whole words (one common Russian or Kazakh ending removed) plus the concept tokens.
4. **Score** of an entry = 0.35 x (best stored paraphrase) + 0.35 x (the whole entry: all its questions and the answer) + 0.3 x (the word channel over the same whole entry), each as cosine similarity scaled by how much of the question's weight the stored text also contains. A stored question in another language counts 0.9 as much.
5. **Refusal examples** (`knowledge/refuse.jsonl`) take part in the ranking. If the nearest thing is one of them, the helper declines.
6. **Abstain** when the best score is under `THRESHOLD` (0.2), or the entry has no source. Between 0.1 and 0.2 it still declines but lists the closest stored questions ("similar questions"), so the person can pick one.

Add an entry: append a line to `knowledge/qa.jsonl` with all three languages, at least one source and two or three natural paraphrases per language; then `python -m pytest tests/test_ask.py`, `python -m tools ask --eval` and `python -m tools ask --export-train`. More paraphrases help far more than clever scoring.

## Evaluation: the numbers, and how far to trust them

`knowledge/eval.jsonl`: 206 in-scope questions that are not in the knowledge base (each names the entry that should answer) and 52 out-of-scope questions that must be declined, in five groups:

| group | how it was made | what it is good for |
|---|---|---|
| `dev` | first written paraphrases; used to choose weights, the glossary and the threshold | tuning, so its numbers are too good |
| `test` | written together with `dev`, not used for the first tuning | its misses were seen afterwards and more stored paraphrases were written for them: also too good |
| `blind` | written after the first version | used for one more round of glossary and refusal-example fixes: partly tuned |
| `blind2` | written after the code was frozen, never used for tuning | held out |
| `blind3` | 41 + 12 questions written the way people type (short, typos, mixed Latin and Cyrillic terms), committed before the second round of retrieval changes | held out; the retrieval changes below were tuned on `dev`, `test` and a cross-validation of the stored paraphrases only |

The second round of changes (transliteration table, light stemmer, word channel, 3- and 4-grams, threshold 0.25 to 0.2) was chosen on `dev`, `test` and a 3-fold cross-validation over the stored paraphrases (hold out every third paraphrase of each entry and language, rebuild the index, ask it: 3024 questions, top-1 64.9 % to about 66 %, top-3 81.0 % to about 82 %). The cross-validation moved only a little, so most of the gain on the blind sets is not explained by it. One honest caveat: while checking the threshold sweep the blind sets were printed too; the threshold was nevertheless picked from `dev` and `test` alone (the lowest value without a false answer there, plus a margin).

`python -m tools ask --eval` prints (threshold 0.2), with the numbers before the second round in brackets (threshold 0.25):

| split | in-scope + out-of-scope | top-1 | top-3 | answered and right | declined out-of-scope |
|---|---|---|---|---|---|
| dev | 49 + 11 | 83.7 % (79.6) | 95.9 % (93.9) | 65.3 % (55.1) | 100 % |
| test | 49 + 11 | 73.5 % (73.5) | 95.9 % (95.9) | 63.3 % (59.2) | 100 % |
| blind | 36 + 8 | 75.0 % (66.7) | 88.9 % (88.9) | 52.8 % (44.4) | 75.0 % |
| blind2 | 31 + 10 | 61.3 % (61.3) | 83.9 % (80.6) | 41.9 % (29.0) | 100 % |
| blind3 | 41 + 12 | 80.5 % (73.2) | 90.2 % (85.4) | 75.6 % (56.1) | 100 % |
| all | 206 + 52 | 75.7 % | 91.7 % | 61.2 % | 96.2 % |

- *top-1 / top-3*: the expected entry is the first / among the first three results, whether or not the helper chose to answer. *answered and right*: top-1 is correct and the score is over the threshold. *declined out-of-scope*: share of the out-of-scope questions that got "I do not know".

**The target was top-3 >= 90 % and refusal >= 90 % on a set that was not tuned. On `blind3` both are met (90.2 % and 100 %), but only just: 37 of 41, so one more miss would put it at 87.8 %. On `blind2` top-3 is still 83.9 %.** Expect about 84 to 90 % for a new question written the way people really type: the right answer is among the three nearest roughly nine times in ten, the first is right about three or four times in five. Refusal over the three blind sets together is 28 of 30 (93 %); the two false answers are both in `blind`, the older, partly tuned set.

Two things the table does not hide:

- **At this threshold the helper answers about two thirds of the in-scope questions it can place first** (76 % of `blind3`, 42 % of `blind2`). The rest is "I do not know" with the closest stored questions listed, not a wrong answer. A lower threshold answers more and also answers more out-of-scope questions wrongly.
- **The refusal numbers are optimistic.** Refusal examples were added after seeing false answers (for example prices of coins and of everyday goods), so out-of-scope questions in those families are declined by design while other kinds of off-topic questions are only declined if they are far from every stored question. Only 52 out-of-scope questions exist, so one miss is two points.

The honest ways to get higher numbers: more stored paraphrases written by people who did not see the knowledge base (a short form on the page that records "the helper did not know" could feed them), then possibly a small multilingual embedding model on top of this retrieval. Neither is done.

## Export for later fine-tuning

`knowledge/train_chat.jsonl` is made by `python -m tools ask --export-train`: one `{"messages": [system, user, assistant]}` line per stored question (kk, ru and en), the assistant turn being the stored answer plus its sources, and one refusal turn per refusal example. Questions that also occur in `knowledge/eval.jsonl` are left out, so the evaluation stays held out (`tests/test_ask.py` checks it and that the file is current).

A model trained on it must be checked the way the helper is: on `knowledge/eval.jsonl`, with the same rule that an answer without a source, or with a number not in the stored answer, is a failure.
