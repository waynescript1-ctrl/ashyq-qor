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

API: `GET /api/ask?q=...&lang=kk|ru|en` (rate-limited, the question is not stored or echoed). Bot: `/ask <question>`.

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

**Kazakh needs the owner's review.** The Kazakh text was written for simplicity and has not been read by a native speaker. `"review": true` marks the entries where the wording is most likely to need a fix (technical terms, long explanations); the other entries need the same check, just with less urgency. Terms least certain: "нот" (note), "анкер" (anchor), "дауыс кілті" (vote key), "көру кілті" (viewing key), "nullifier", "turnstile", "халвинг", "бірыңғай адрес" (unified address).

## How retrieval works

1. **Language**: Cyrillic with Kazakh letters or Kazakh function words is `kk`, other Cyrillic `ru`, everything else `en`. `--lang` overrides it and also selects the answer language.
2. **Features**: lower-cased words without question stopwords; character 4-grams; a 5-letter stem of every word; and "concept tokens" from a hand-made glossary that maps the same Zcash notion across the three languages (so "закрытый", "жабық" and "shielded" meet). Rarer features weigh more (IDF).
3. **Score** of an entry = 0.5 x (best stored paraphrase) + 0.5 x (the whole entry: all its questions and the answer), each as cosine similarity scaled by how much of the question's weight the stored text also contains. A stored question in another language counts 0.9 as much.
4. **Refusal examples** (`knowledge/refuse.jsonl`) take part in the ranking. If the nearest thing is one of them, the helper declines.
5. **Abstain** when the best score is under `THRESHOLD` (0.25), or the entry has no source. Between 0.12 and 0.25 it still declines but lists the closest stored questions ("similar questions"), so the person can pick one.

Add an entry: append a line to `knowledge/qa.jsonl` with all three languages, at least one source and two or three natural paraphrases per language; then `python -m pytest tests/test_ask.py`, `python -m tools ask --eval` and `python -m tools ask --export-train`. More paraphrases help far more than clever scoring.

## Evaluation: the numbers, and how far to trust them

`knowledge/eval.jsonl`: 165 in-scope questions that are not in the knowledge base (each names the entry that should answer) and 40 out-of-scope questions that must be declined, in four groups:

| group | how it was made | what it is good for |
|---|---|---|
| `dev` | first written paraphrases; used to choose weights, the glossary and the threshold | tuning, so its numbers are too good |
| `test` | written together with `dev`, not used for the first tuning | its misses were seen afterwards and more stored paraphrases were written for them: also too good |
| `blind` | written after the first version | used for one more round of glossary and refusal-example fixes: partly tuned |
| `blind2` | written last, after the code was frozen, never used for tuning | the most honest number; still written by the same person, so optimistic for real users |

`python -m tools ask --eval` prints (threshold 0.25):

| split | in-scope + out-of-scope | top-1 | top-3 | answered and right | declined out-of-scope |
|---|---|---|---|---|---|
| dev | 49 + 11 | 79.6 % | 93.9 % | 55.1 % | 100 % |
| test | 49 + 11 | 73.5 % | 95.9 % | 59.2 % | 100 % |
| blind | 36 + 8 | 66.7 % | 88.9 % | 44.4 % | 75.0 % |
| blind2 | 31 + 10 | 61.3 % | 80.6 % | 29.0 % | 100 % |
| all | 165 + 40 | 71.5 % | 90.9 % | 49.1 % | 95.0 % |

- *top-1 / top-3*: the expected entry is the first / among the first three results, whether or not the helper chose to answer. *answered and right*: top-1 is correct and the score is over the threshold. *declined out-of-scope*: share of the out-of-scope questions that got "I do not know".
- By language over all questions, top-3 is 94 % (kk), 88 % (ru) and 91 % (en).

**The target was top-3 >= 90 % and refusal >= 90 %. Over everything it is 90.9 % and 95 %, but on the one set that was not tuned (`blind2`) top-3 is 80.6 %.** A never-tuned set did not get over 90 % with this approach, and the evaluation was not tuned further to fix that. Expect something like 80 % for a new question phrased the way people really write: the right answer is among the three nearest about four times in five, the first is right about three times in five.

Two things the table does not hide:

- **At the threshold that keeps out-of-scope refusals above 90 %, the helper answers only about half of the in-scope questions** (29 % on `blind2`). Most of the rest are "I do not know" with the closest stored questions listed, not wrong answers. A lower threshold answers more and also answers more out-of-scope questions wrongly; 0.25 is the chosen trade, in favour of declining.
- **The refusal numbers are optimistic.** Refusal examples were added after seeing false answers (for example prices of coins and of everyday goods), so out-of-scope questions in those families are declined by design while other kinds of off-topic questions are only declined if they are far from every stored question.

The honest ways to get higher numbers: more stored paraphrases written by people who did not see the knowledge base (a short form on the page that records "the helper did not know" could feed them), then possibly a small multilingual embedding model on top of this retrieval. Neither is done.

## Export for later fine-tuning

`knowledge/train_chat.jsonl` is made by `python -m tools ask --export-train`: one `{"messages": [system, user, assistant]}` line per stored question (kk, ru and en), the assistant turn being the stored answer plus its sources, and one refusal turn per refusal example. Questions that also occur in `knowledge/eval.jsonl` are left out, so the evaluation stays held out (`tests/test_ask.py` checks it and that the file is current).

A model trained on it must be checked the way the helper is: on `knowledge/eval.jsonl`, with the same rule that an answer without a source, or with a number not in the stored answer, is a failure.
