# Demo script (screen recording, max 3:00)

Screen + voice only. One continuous scenario on **testnet**: donate → vote → spend under the proposal → independent audit from the viewing key alone → one failure case → limits. Waiting for blocks (about 25 s each) is cut; every cut gets an on-screen caption ("≈ 1 block later").

Labels in quotes are the page's own English labels (switch the page to "Eng" before recording). The proposal is called P1 below; on screen it has whatever number `propose` gave it.

## Preparation (before recording)

1. `docker compose up --build` is running and synced: `curl.exe -s http://127.0.0.1:8000/api/health` shows `"status":"ok"` and the tip.
2. Publish the proposal with a short vote: `python infra/live.py propose --draft 1 --blocks 15` (deadline about 6 min ahead; the anchor memo `AQ1|baspana-almaty|PROP|P1|<sha256>` is sent from the fund wallet and waited for).
3. The donor wallet (Zingo or Zodl, testnet) holds at least 0.3 TAZ; the fund wallet (`zecd-fund`) holds enough for the spend. `python infra/live.py status` shows both balances.
4. Browser at 1440 px, zoom 110 %, page in "Eng", one tab: `http://127.0.0.1:8000/#/c/baspana-almaty`.
5. Terminal with large font, two commands ready (not run): the `verify --ufvk` audit and the tally recompute (rows 6 below).
6. Fallbacks, decided before recording: no TAZ → the same flow on the regtest stack (`python infra/regtest/run_live_regtest.py`, say "private regtest chain"); no Docker → the offline demo (`python -m tools demo`): the yellow "DEMO DATA" banner stays in frame, P2 is the open proposal, and the spend in step 4 is shown on P1, already paid.

## Shots

| Time | What to click, in this order | Narration (EN) | Озвучка (RU) |
|---|---|---|---|
| 0:00–0:15 | Campaign page "Food for an animal shelter in Almaty": "raised / spent / left in the fund", the striped strip, scroll to "Donors decide" with P1 "Voting open" | "Charity collections lose trust because nobody sees the spending, and a bank transfer shows the donor's name. Ashyq Qor makes the fund's books public, keeps donors private, and lets donors decide the spending, on Zcash testnet." | «Сборам не доверяют: расходов не видно, а перевод на карту показывает имя. Ашық қор открывает книги фонда, скрывает донора и даёт донорам решать, на что тратить. Всё на testnet Zcash.» |
| 0:15–0:35 | "Donate to this fundraiser" → "0.25 ZEC" → "Get payment link". Step 1 "Save your code and key": "Donor code", "Vote key (secret)", "Copy both". Step 2 "Pay from your wallet": the QR; open "QR not working? Enter it by hand" for a second (address, amount, memo `AQ1\|baspana-almaty\|<code>\|`) | "One press gives a ZIP-321 payment link: the fund's address, the amount and a memo with a donor code. The code comes from a vote key made in this browser; the server never sees the key." | «Одна кнопка даёт ссылку ZIP-321: адрес фонда, сумма и memo с кодом донора. Код выведен из ключа голоса, созданного в браузере; сервер ключа не видит.» |
| 0:35–0:55 | Wallet (testnet label visible): scan the QR, fields prefilled, send, show the txid. Caption "≈ 1 block later". Page: "Donation received, thank you!", own stripe yellow. Type the code into "Find my donation" → "Find" → "Found it." | "In the wallet everything is prefilled: a shielded payment from the donor's own wallet. One block later the watch-only wallet decrypts it with the viewing key. The page shows the donation, but not the donor." | «В кошельке всё подставлено: закрытый платёж из своего кошелька. Через блок кошелёк «только просмотр» расшифровывает его ключом просмотра. Страница показывает платёж, но не донора.» |
| 0:55–1:25 | "Go to voting →" → on P1 "Vote" → paste the key into "Your vote key" → "Continue" → "Key accepted. Your vote weighs 0.25 ZEC" → "Yes, approve" → "Send your vote: “yes”" with QR and memo `…\|VOTE\|P1\|<code>\|yes\|0.<key>` → pay from the wallet → "Done". Caption "≈ 1 block later". The "Yes" bar grows | "Now the donor votes on the fund's proposal. A vote is a 0.0001 ZEC shielded payment; it weighs what this code gave before the deadline. Each vote reveals a one-time key, so a copied vote is ignored." | «Теперь донор голосует за предложение фонда. Голос — закрытый платёж 0.0001 ZEC, его вес — сколько этот код дал до дедлайна. Каждый голос раскрывает одноразовый ключ, копию голоса не засчитают.» |
| 1:25–1:50 | Caption "≈ 6 min later". P1 shows "Approved". Terminal: `python infra/live.py spend --proposal 1 --receipt "invoice 12, dog food"` → txid. Caption "≈ 1 block later". Page: "Spending" row with the P1 tag; on the P1 card "Payments" | "Voting closed and P1 is approved. The fund pays the supplier from its own wallet; the spending key is not on our server. The memo names P1, so the page links the spend to the decision, and would flag it if it was not approved or too large." | «Голосование закрыто, P1 одобрено. Фонд платит поставщику из своего кошелька, ключа траты на нашем сервере нет. Memo называет P1, страница связывает расход с решением и пометила бы его, если он не одобрен или больше суммы.» |
| 1:50–2:25 | Scroll to "Check the fund yourself, without trusting us": "Audit key" and "Start block". Terminal: `python -m core.audit verify --ufvk infra/fund.ufvk.txt --birthday 4752783 --api http://127.0.0.1:8000` → a fresh watch-only wallet syncs from the key alone (cut, caption "sync cut") → PASS lines incl. "each campaign address belongs to the viewing key". Then `curl.exe -s http://127.0.0.1:8000/api/proposals -o proposals.json` and `python -m core.governance proposals.json` → `P1 baspana-almaty [approved]` with the page's weights | "You don't have to trust our page. The viewing key is public. A separate, throwaway wallet built from that key alone finds the same donation, vote and spend, and every number on the page passes. The vote is recounted from those rows and matches." | «Нашей странице верить не нужно. Ключ просмотра публичный. Отдельный одноразовый кошелёк только из этого ключа находит тот же платёж, голос и расход, и каждое число на странице сходится. Голоса пересчитываются из этих строк и совпадают.» |
| 2:25–2:40 | Failure case: in the wallet, send the same vote memo again (copied with "Copy" next to "Note (memo)"). Caption "≈ 1 block later". P1 → "Votes" → the new row says "reused key, ignored". Then "Find my donation" with `ZZZZZZZZ` → "No donation with this code." | "A copied vote is ignored, and a wrong code finds nothing. Underpayment, foreign memos, reorgs and thirty-seven attacks in all are covered by tests that run offline." | «Скопированный голос не засчитывается, неверный код ничего не находит. Недоплата, чужие memo, откаты цепочки — всего тридцать семь атак — покрыты тестами, которые идут без сети.» |
| 2:40–3:00 | README, section "What the network enforces and what you trust the operator for", then "7. Project Limitations" | "Limits: testnet only; a published viewing key is permanent, so the fund uses a dedicated account; receipts are the fund's own words, and the vote is a public mandate, not a multisig. Donors stay private, the books stay open." | «Ограничения: только testnet; опубликованный ключ просмотра вечен, поэтому у фонда отдельный счёт; чеки — слова фонда, а голосование — публичный мандат, не мультиподпись. Доноры скрыты, книги открыты.» |

## Mock moment: a spend the rules do not count (offline demo only)

In the offline demo (`python -m tools demo`) the scripted run includes one clearly labelled **MOCK** moment: two mock spends that the rules do not count. On testnet this is not shown, because the live script refuses to send such a spend.

1. Say on camera: "These two rows are mock data, not real payments." The yellow "DEMO DATA" banner stays in frame.
2. P1 "Payments": a spend paid before the result was final, shown with the flag `before_finality`. P3 "Payments": a spend naming a rejected proposal, shown with `not_approved`. Neither adds to "spent" on its proposal (P1 stays at 0.9 ZEC, P3 at 0).
3. Terminal: `MOCK_FLAGGED_SPENDS=1 python -m core.audit verify --mock`. The audit prints two FAIL lines under "spends backed by the vote", one per flagged spend, and the totals still match the app. The FAIL is the audit doing its job.
4. Narration: "A spend that nobody approved, or that was paid before the result was final, is flagged in the books and left out of the counted spend. An auditor sees it without trusting us."

`python -m tools demo --plain` starts the same demo without these two rows.

The English narration is about 310 words, about 2:15 at a calm 140 words a minute, which leaves room for the cuts; if a line overruns its slot, drop its last sentence rather than speeding up.

## Shot checklist

Before recording:
- [ ] Close every window with `.env`, tokens, seed phrases, private keys, wallet backup screens.
- [ ] Wallet "show seed" / "export spending key" screens never opened during recording.
- [ ] The donor's vote key shown on screen belongs to a throwaway testnet donation only.
- [ ] No personal phone numbers, e-mails, Telegram usernames or chat lists visible.
- [ ] Browser: no bookmarks bar, no other tabs, no notifications (Do Not Disturb on).
- [ ] Terminal: no environment dumps, no `cat .env`; font size large enough to read.
- [ ] Only the **viewing key** (public by design) and testnet addresses may appear.
- [ ] Testnet label visible in the wallet at least once.

During recording:
- [ ] Show a real txid of the donation, the vote and the spend.
- [ ] Show the memo in both directions (incoming donor code and vote, outgoing receipt with `P1`).
- [ ] The independent check is visibly a separate wallet built from the key alone (`verify --ufvk` prints its own sync).
- [ ] Every cut has its caption.
- [ ] Total length ≤ 3:00.

After recording:
- [ ] Watch the whole video once only for leaked secrets or personal data.
- [ ] `python infra/live.py record --note "demo video"` writes the txids to `docs/LIVE_RUN.md`; put the video link and the txids into README (Status and section 8).
